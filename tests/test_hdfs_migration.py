"""伪 WebHDFS 端到端测试：验证 ops._copy_hdfs_tree 的跨栈复制逻辑。

模拟两个"数据中心"（两个本地端口），各自带 NameNode(50070/50071) 与
DataNode(50075/50076) 语义：OPEN/CREATE 先 307 重定向到 DataNode 主机名
（故意用宿主机解析不了的名字 datanode/datanode2），测试 ops 的
主机名改写逻辑是否正确把请求送回环回端口。

运行: python3 tests/test_hdfs_migration.py
"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, "app")

from ddb.ops import _copy_hdfs_tree  # noqa: E402

# 两个数据中心各自独立的内存文件系统
FS = {
    "dc1": {},   # path -> bytes
    "dc2": {},
}


class FakeHDFS(BaseHTTPRequestHandler):
    dc: str = "dc1"           # 由工厂注入
    nn_port: int = 50070      # NameNode 端口
    dn_host: str = "datanode:50075"   # 307 跳转目标（故意不可解析）
    dn_port: int = 50075      # DataNode 端口（本测试同进程另一端口）
    loop_port: int = 50075    # 改写后的环回端口

    def log_message(self, *a):  # 静音
        pass

    # ---------- helpers ----------
    @property
    def fs(self):
        return FS[self.dc]

    def _hdfs_path(self, raw: str) -> str:
        """剥掉 /webhdfs/v1 前缀（真实 WebHDFS 的挂载路径）。"""
        return raw[len("/webhdfs/v1"):] if raw.startswith("/webhdfs/v1") else raw

    def _route(self) -> str:
        """nn 端口 -> 元数据操作；dn 端口 -> 数据通道。"""
        return "nn" if self.server.server_address[1] == self.nn_port else "dn"

    # ---------- 元数据操作（NameNode）----------
    def _do(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        op = q.get("op")
        path = self._hdfs_path(u.path)
        if self._route() != "nn":
            return None
        if op == "LISTSTATUS":
            # 列出 path 直接子项
            prefix = path.rstrip("/") + "/"
            names = set()
            for p in self.fs:
                if p.startswith(prefix) and len(p) > len(prefix):
                    rest = p[len(prefix):]
                    names.add(rest.split("/")[0])
            entries = []
            for n in sorted(names):
                full = prefix + n
                if any(p.startswith(full + "/") for p in self.fs):
                    entries.append({"pathSuffix": n, "type": "DIRECTORY"})
                else:
                    entries.append({"pathSuffix": n, "type": "FILE",
                                    "length": str(len(self.fs[full]))})
            body = json.dumps({"FileStatuses": {"FileStatus": entries}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return True
        if op == "MKDIRS":
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
            return True
        if op == "GETFILESTATUS":
            if path in self.fs:
                body = json.dumps({"FileStatus": {"type": "FILE"}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()
            return True
        if op == "OPEN":
            if path not in self.fs:
                self.send_response(404)
                self.end_headers()
                return True
            # 307 到 DataNode（容器名 -> 宿主机解析不了 -> 测试改写逻辑）
            loc = f"http://{self.dn_host}/webhdfs/v1{path}?op=OPEN&offset=0"
            self.send_response(307)
            self.send_header("Location", loc)
            self.end_headers()
            return True
        if op == "CREATE":
            # 307 到 DataNode 写通道
            loc = f"http://{self.dn_host}/webhdfs/v1{path}?op=CREATE"
            self.send_response(307)
            self.send_header("Location", loc)
            self.end_headers()
            return True
        return None

    def _data(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        path = self._hdfs_path(u.path)
        if q.get("op") == "OPEN":
            data = self.fs.get(path)
            if data is None:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif q.get("op") == "CREATE":
            length = int(self.headers.get("Content-Length", 0))
            data = self.rfile.read(length) if length else b""
            self.fs[path] = data
            self.send_response(201)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def do_GET(self):
        if self._do() is None:
            self._data()

    def do_PUT(self):
        if self._do() is None:
            self._data()


def make_server(dc, nn_port, dn_port):
    """同一 dc 起两个端口：nn_port = 元数据，dn_port = 数据通道。"""

    def handler_factory(nn, dn):
        class H(FakeHDFS):
            pass
        H.dc = dc
        H.nn_port = nn
        H.dn_host = f"datanode{'2' if dc == 'dc2' else ''}:{dn}"
        return H

    h_meta = handler_factory(nn_port, dn_port)
    h_data = handler_factory(nn_port, dn_port)
    # 数据通道 handler 的 _route 判定需要知道自己监听 dn 端口：
    # 简化：_route 检查 server 端口 vs nn_port，两个 handler 各自挂对的 server。
    s1 = ThreadingHTTPServer(("127.0.0.1", nn_port), h_meta)
    s2 = ThreadingHTTPServer(("127.0.0.1", dn_port), h_data)
    for s in (s1, s2):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    return s1, s2


def main():
    # dc1: 50070(nn)/50075(dn)，dc2: 50071(nn)/50076(dn)
    make_server("dc1", 50170, 50175)
    make_server("dc2", 50171, 50176)

    # 造一棵 dc1 的文件树
    files = {
        "/ddb/articles/article1/text1.txt": b"hello " * 100,
        "/ddb/articles/article1/img1.png": b"\x89PNG" + b"x" * 500,
        "/ddb/articles/article1/video1.mp4": b"\x00\x00" + b"v" * 2000,
        "/ddb/articles/article2/text2.txt": b"world" * 50,
        "/ddb/articles/article2/img2.png": b"y" * 300,
        "/ddb/other/keep.txt": b"keep me",
    }
    FS["dc1"].update(files)

    src = {"_id": "dc1", "webhdfs": "http://127.0.0.1:50170/webhdfs/v1",
           "datanode_host": "127.0.0.1:50175", "jmx": "http://127.0.0.1:50170/jmx",
           "active": True}
    dst = {"_id": "dc2", "webhdfs": "http://127.0.0.1:50171/webhdfs/v1",
           "datanode_host": "127.0.0.1:50176", "jmx": "http://127.0.0.1:50171/jmx",
           "active": False}

    # 1) 全树迁移
    rep = _copy_hdfs_tree(src, dst, "/ddb")
    assert rep.get("ok"), rep
    assert rep["files"] == len(files), rep
    assert rep["bytes"] == sum(len(v) for v in files.values()), rep
    assert FS["dc2"] == files, "dc2 文件内容应与 dc1 完全一致"

    # 2) 内容逐字节比对
    for p, v in files.items():
        assert FS["dc2"][p] == v, f"内容不一致: {p}"

    # 3) 子树迁移（hdfs_prefix）
    FS["dc2"].clear()
    rep2 = _copy_hdfs_tree(src, dst, "/ddb/articles/article1")
    assert rep2.get("ok"), rep2
    assert rep2["files"] == 3, rep2
    assert set(FS["dc2"]) == {p for p in files if p.startswith("/ddb/articles/article1")}

    # 4) 源不可达（错误的 nn 端口）
    bad = dict(src, webhdfs="http://127.0.0.1:59999/webhdfs/v1")
    rep3 = _copy_hdfs_tree(bad, dst, "/ddb")
    assert not rep3.get("ok"), "源不可达必须 fail-closed"

    # 5) 幂等重跑（覆盖写）
    rep4 = _copy_hdfs_tree(src, dst, "/ddb")
    assert rep4.get("ok") and rep4["files"] == len(files), rep4

    print("PASS: 5 scenarios (full tree, byte-identical, prefix, unreachable src, idempotent)")
    print(f"  copied {rep['files']} files / {rep['bytes']} bytes in {rep['secs']}s")


if __name__ == "__main__":
    main()
