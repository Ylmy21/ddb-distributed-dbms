"""批量加载器：.dat 文件 -> 按分片规则路由写入各 DBMS 节点；文章文件入 HDFS。

用法（loader 容器内，数据已暂存到 /data）:
    python load.py --smoke      # 冒烟：各表只加载前 200/200/5000 条，HDFS 传前 20 篇文章
    python load.py              # 全量
    python load.py --users-only # 只加载用户表

顺序：user -> article(+HDFS 文件) -> read（read 依赖 uid->region 映射）。
幂等：--drop 先清空目标集合；_id 用业务 id，重复加载会因主键冲突跳过并报数。
"""

from __future__ import annotations

import argparse
import glob
import os
import time
from concurrent.futures import ThreadPoolExecutor

import orjson
from pymongo import MongoClient

import catalog
import hdfs_client as hdfs

DATA = os.environ.get("DATA_DIR", "/data")
DB = "ddb"
BATCH = 2000
HDFS_ROOT = hdfs.HDFS_ROOT


def read_jsonl(path: str, limit: int | None = None):
    n = 0
    with open(path, "rb") as f:
        for line in f:
            if not line.strip():
                continue
            yield orjson.loads(line)
            n += 1
            if limit and n >= limit:
                return


class Buffers:
    """按节点分桶的批量写缓冲。"""

    def __init__(self, nodes: list[str]):
        self.clients = {n: MongoClient(catalog.NODES[n]["uri"]) for n in nodes}
        self.bufs: dict[str, dict[str, list]] = {n: {} for n in nodes}
        self.counts: dict[str, dict[str, int]] = {n: {} for n in nodes}

    def add(self, node: str, coll: str, doc: dict) -> None:
        self.bufs[node].setdefault(coll, []).append(doc)

    def flush(self, coll: str) -> None:
        for node, bufs in self.bufs.items():
            docs = bufs.pop(coll, None)
            if not docs:
                continue
            self.clients[node][DB][coll].insert_many(docs, ordered=False)
            self.counts[node][coll] = self.counts[node].get(coll, 0) + len(docs)

    def drain(self, coll: str) -> None:
        """清空 coll 缓冲中不足一批的尾巴。"""
        self.flush(coll)


def _put_one(local_path: str, remote_path: str) -> bool:
    if not os.path.exists(local_path):
        return False
    try:
        with open(local_path, "rb") as fh:
            return hdfs.put(remote_path, fh.read())
    except Exception as e:  # noqa: BLE001
        print(f"[hdfs] put {remote_path} err: {e}")
        return False


def upload_article_files(a: dict, executor: ThreadPoolExecutor) -> list:
    """把一篇文章的全部文件上传任务提交到线程池，返回 Future 列表。

    不在文章内部等待上传完成——任务跨文章并发（上传延迟远大于 CPU），
    整批结束后再统一收集结果。
    """
    aid = a["aid"]
    local_dir = os.path.join(DATA, "articles", f"article{aid}")
    hdir = f"{HDFS_ROOT}/article{aid}"
    files: list[str] = []
    if a.get("text"):
        files.append(a["text"])
    if a.get("image"):
        files += [x for x in a["image"].rstrip(",").split(",") if x]
    if a.get("video"):
        files.append(a["video"])

    hdfs.mkdirs(hdir)
    return [executor.submit(_put_one, os.path.join(local_dir, fname), f"{hdir}/{fname}")
            for fname in files]


def load_users(limit: int | None, drop: bool) -> dict:
    t0 = time.time()
    b = Buffers(["mongo1a", "mongo2a"])
    if drop:
        for c in b.clients.values():
            c[DB]["user"].drop()
    n = 0
    for u in read_jsonl(os.path.join(DATA, "user.dat"), limit):
        u["_id"] = u["id"]
        b.add(catalog.nodes_for_user(u["region"])[0], "user", u)
        n += 1
        if n % BATCH == 0:
            b.flush("user")
    b.drain("user")
    dt = time.time() - t0
    print(f"[users ] {n} rows in {dt:.1f}s -> {b.counts}")
    return {"rows": n, "secs": dt, "dist": dict(b.counts)}


def load_articles(limit: int | None, drop: bool, hdfs_files: bool = True) -> dict:
    t0 = time.time()
    b = Buffers(["mongo1a", "mongo2a"])
    if drop:
        for c in b.clients.values():
            c[DB]["article"].drop()
    if hdfs_files:
        hdfs.mkdirs(HDFS_ROOT)
    pool = ThreadPoolExecutor(max_workers=int(os.environ.get("HDFS_UPLOAD_WORKERS", "32")))
    n = uploaded = failed = 0
    futs: list = []
    try:
        for a in read_jsonl(os.path.join(DATA, "article.dat"), limit):
            a["_id"] = a["id"]
            a["hdfsDir"] = f"{HDFS_ROOT}/article{a['aid']}"   # 非结构化文件位置
            for node in catalog.nodes_for_article(a["category"]):
                b.add(node, "article", a)                     # science 双写=副本
            n += 1
            if hdfs_files:
                futs.extend(upload_article_files(a, pool))
            if n % BATCH == 0:
                b.flush("article")
            if n % 200 == 0:
                print(f"  ... {n} articles, hdfs submitted={len(futs)}", flush=True)
        if hdfs_files:
            results = [f.result() for f in futs]
            uploaded = sum(1 for r in results if r)
            failed = len(results) - uploaded
    finally:
        pool.shutdown(wait=True)
    b.drain("article")
    dt = time.time() - t0
    print(f"[arts  ] {n} rows, hdfs {uploaded}/{uploaded+failed} files, {dt:.1f}s -> {b.counts}")
    return {"rows": n, "hdfs_ok": uploaded, "hdfs_fail": failed, "secs": dt, "dist": dict(b.counts)}


def build_uid_region() -> dict:
    m = {}
    for u in read_jsonl(os.path.join(DATA, "user.dat")):
        m[u["uid"]] = catalog.normalize(u["region"])
    return m


def load_reads(limit: int | None, drop: bool, uid_region: dict) -> dict:
    t0 = time.time()
    b = Buffers(["mongo1a", "mongo2a"])
    if drop:
        for c in b.clients.values():
            c[DB]["read"].drop()
    n = 0
    for r in read_jsonl(os.path.join(DATA, "read.dat"), limit):
        r["_id"] = r["id"]
        region = uid_region.get(r["uid"])
        if region is None:
            raise ValueError(f"read 引用了不存在的 uid={r['uid']}（应先加载 user）")
        b.add(catalog.nodes_for_read(region)[0], "read", r)
        n += 1
        if n % BATCH == 0:
            b.flush("read")
        if n % 200000 == 0:
            print(f"  ... {n} reads", flush=True)
    b.drain("read")
    dt = time.time() - t0
    print(f"[reads ] {n} rows in {dt:.1f}s -> {b.counts}")
    return {"rows": n, "secs": dt, "dist": dict(b.counts)}


def create_indexes() -> None:
    for node in ("mongo1a", "mongo2a"):
        c = MongoClient(catalog.NODES[node]["uri"])[DB]
        c["user"].create_index("region")
        c["user"].create_index("uid")
        c["article"].create_index("category")
        c["article"].create_index("aid")
        c["read"].create_index([("uid", 1), ("aid", 1)])
        c["read"].create_index("timestamp")
    print("[index ] created on both nodes")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true", help="小样本冒烟测试")
    ap.add_argument("--users-only", action="store_true")
    ap.add_argument("--no-drop", dest="drop", action="store_false", default=True)
    args = ap.parse_args()

    ulim = alim = rlim = None
    hdfs_all = True
    if args.smoke:
        ulim, alim, rlim, hdfs_all = 200, 200, 5000, False

    catalog.init_catalog()
    t_all = time.time()

    stats: dict = {}
    load_users(ulim, args.drop)
    if not args.users_only:
        stats["article"] = load_articles(alim, args.drop,
                                         hdfs_files=not args.smoke)
        if args.smoke:
            # 冒烟时也传前 20 篇的文章文件，验证 HDFS 链路
            pool = ThreadPoolExecutor(max_workers=8)
            cnt = 0
            sm_futs: list = []
            for a in read_jsonl(os.path.join(DATA, "article.dat"), 20):
                sm_futs.extend(upload_article_files(a, pool))
                cnt += 1
            pool.shutdown(wait=True)
            ok = sum(1 for f in sm_futs if f.result())
            print(f"[smoke ] hdfs uploaded files for {cnt} articles: {ok}/{len(sm_futs)}")
        stats["read"] = load_reads(rlim, args.drop, build_uid_region())
    create_indexes()
    print(f"[total ] {time.time() - t_all:.1f}s")


if __name__ == "__main__":
    main()
