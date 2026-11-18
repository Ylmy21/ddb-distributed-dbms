"""环境自检：M1 验收用。

用法: python scripts/check-env.py
检查 Docker 引擎、compose 服务状态、Mongo 副本集、Redis、HDFS、生成数据是否就绪。
"""

import os
import socket
import subprocess
import sys
import urllib.request

# Windows 控制台默认 GBK，避免中文/emoji 输出崩溃
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

GENERATOR_DIR = r"D:\dbms\generator"

REDIS_PASSWORD = "ddb_redis_2026!secure"


def redis_security_check() -> tuple[bool, bool]:
    """返回 (未认证被拒绝, 认证后可用)。用原始 RESP 协议，不依赖第三方库。"""
    # 1) 不带密码 PING：必须被拒绝（-NOAUTH），证明认证已开启
    noauth_rejected = False
    try:
        with socket.create_connection(("127.0.0.1", 6379), timeout=2) as s:
            s.sendall(b"PING\r\n")
            resp = s.recv(128)
            noauth_rejected = resp.startswith(b"-")
    except OSError:
        pass
    # 2) 带密码 AUTH+PING：必须 +PONG，证明密码正确、服务可用
    authed_ok = False
    try:
        with socket.create_connection(("127.0.0.1", 6379), timeout=2) as s:
            s.sendall(f"AUTH {REDIS_PASSWORD}\r\nPING\r\n".encode())
            resp = s.recv(128)
            authed_ok = b"+PONG" in resp
    except OSError:
        pass
    return noauth_rejected, authed_ok

# docker 不在 PATH 时（如安装后未重开终端），回退到默认安装路径
DOCKER_CANDIDATES = [
    "docker",
    r"C:\Program Files\Docker\Docker\resources\bin\docker.exe",
]


def find_docker() -> str | None:
    for cand in DOCKER_CANDIDATES:
        try:
            r = subprocess.run([cand, "version", "--format", "client"],
                               capture_output=True, text=True, timeout=15,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if r.returncode == 0:
                return cand
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue
    return None

EXPECTED_CONTAINERS = [
    "mongo1a", "mongo1b", "arb1", "mongo2a", "mongo2b", "arb2",
    "redis", "namenode", "datanode",
]


def ok(msg: str) -> None:
    print(f"  [OK]   {msg}")


def fail(msg: str) -> None:
    print(f"  [FAIL] {msg}")


def check_port(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def main() -> int:
    all_ok = True

    docker = find_docker()
    print("[1] Docker 引擎")
    if docker is None:
        fail("docker 不可用：PATH 里没有，默认安装路径也没有")
        return 1
    try:
        out = subprocess.run([docker, "version", "--format", "{{.Server.Version}}"],
                             capture_output=True, text=True, timeout=15)
        if out.returncode == 0:
            ok(f"docker server {out.stdout.strip()}")
        else:
            fail("docker 引擎未运行（Docker Desktop 启动了吗？）")
            all_ok = False
    except Exception as e:  # noqa: BLE001
        fail(f"docker 不可用: {e}")
        return 1

    print("[2] 容器状态")
    ps = subprocess.run([docker, "ps", "--format", "{{.Names}}\t{{.Status}}"],
                        capture_output=True, text=True, timeout=15)
    running = {}
    for line in ps.stdout.splitlines():
        name, _, status = line.partition("\t")
        running[name] = status
    for c in EXPECTED_CONTAINERS:
        if c in running:
            ok(f"{c}: {running[c]}")
        else:
            fail(f"{c} 未运行")
            all_ok = False

    print("[3] 副本集 / 缓存 / HDFS 端口")
    for name, port in [("mongo1a(主)", 27017), ("mongo2a(主)", 27018),
                       ("mongo1b(备)", 27019), ("mongo2b(备)", 27020),
                       ("redis", 6379), ("hdfs-nn-ui", 50070), ("hdfs-dn", 50075)]:
        if check_port("localhost", port):
            ok(f"{name} 端口 {port}")
        else:
            fail(f"{name} 端口 {port} 不通")
            all_ok = False

    print("[3.5] Redis 安全加固校验")
    noauth_rejected, authed_ok = redis_security_check()
    if noauth_rejected:
        ok("未认证请求被拒绝（-NOAUTH）——认证已开启")
    else:
        fail("未认证 PING 未被拒绝：requirepass 没生效？")
        all_ok = False
    if authed_ok:
        ok("密码认证后 PING 正常")
    else:
        fail("带密码 PING 失败：密码不对或服务异常")
        all_ok = False

    print("[4] 副本集状态")
    for container in ("mongo1a", "mongo2a"):
        r = subprocess.run(
            [docker, "exec", container, "mongosh", "--quiet", "--eval",
             "try{print(rs.status().members.map(m=>m.name+'='+m.stateStr).join(','))}catch(e){print('NOT_INIT')}"],
            capture_output=True, text=True, timeout=30)
        out = r.stdout.strip()
        if "PRIMARY" in out and "SECONDARY" in out and "ARBITER" in out:
            ok(f"{container}: {out}")
        else:
            fail(f"{container}: {out or r.stderr.strip()[:100]}")
            all_ok = False

    print("[5] HDFS Web UI")
    try:
        with urllib.request.urlopen("http://localhost:50070/webhdfs/v1/?op=GETFILESTATUS", timeout=5) as resp:
            ok(f"HDFS 响应 {resp.status}")
    except Exception as e:  # noqa: BLE001
        fail(f"HDFS WebUI 不可达: {e}")
        all_ok = False

    print("[6] 生成数据")
    for rel in ("user.dat", "article.dat", "read.dat"):
        p = os.path.join(GENERATOR_DIR, rel)
        if os.path.exists(p):
            size_mb = os.path.getsize(p) / 1048576
            ok(f"{rel} ({size_mb:.0f} MB)")
        else:
            fail(f"{rel} 不存在（数据生成还没跑完？）")
            all_ok = False
    arts = os.path.join(GENERATOR_DIR, "articles")
    if os.path.isdir(arts):
        ok(f"articles/ 目录存在")

    print()
    print("M1 环境自检: " + ("全部通过 [PASS]" if all_ok else "存在未就绪项 [FAIL]（见上）"))
    return 0 if all_ok else 2


if __name__ == "__main__":
    sys.exit(main())
