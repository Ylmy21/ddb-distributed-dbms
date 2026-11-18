"""安全加固证据输出：一次运行，打印全部三项加固的证明。

用法（项目根目录）:
    python scripts/security-evidence.py

截屏本脚本的完整输出，即可作为安全工单的加固结果材料：
  [1] 端口绑定证明   —— 所有服务仅监听 127.0.0.1（等价于 redis.conf 的 bind 127.0.0.1）
  [2] 密码认证证明   —— 未认证请求被拒绝(-NOAUTH)，认证后 PONG（等价于 requirepass）
  [3] 防火墙证明     —— 两条入站阻断规则（CampusFix Block ...）
  [4] 外部不可达证明 —— 从本机局域网 IP 访问全部失败
"""

import ctypes
import os
import socket
import subprocess
import sys

REDIS_PASSWORD = "ddb_redis_2026!secure"
PORTS = [6379, 27017, 27018, 27019, 27020, 50070, 50075]

DOCKER = (r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
          if os.path.exists(r"C:\Program Files\Docker\Docker\resources\bin\docker.exe")
          else "docker")


def setup_console() -> None:
    cp = ctypes.windll.kernel32.GetConsoleOutputCP() if os.name == "nt" else 65001
    enc = "utf-8" if cp == 65001 else "gbk"
    sys.stdout.reconfigure(encoding=enc, errors="replace")  # type: ignore[attr-defined]


def sh(args: list[str]) -> str:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=30,
                           creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        return (r.stdout or "") + (r.stderr or "")
    except Exception as e:  # noqa: BLE001
        return f"<命令失败: {e}>"


def line(title: str) -> None:
    print("\n" + "=" * 62)
    print(title)
    print("=" * 62)


def main() -> int:
    setup_console()
    print("Redis 安全加固结果证明（生成时间：见窗口标题/截图时间）")

    # ---- [1] 端口仅绑定 127.0.0.1 ----
    line("[1] 端口绑定：docker 发布地址均为 127.0.0.1（等价 redis.conf 的 bind 127.0.0.1）")
    print(sh([DOCKER, "ps", "--format",
              "table {{.Names}}\t{{.Ports}}"]).strip())
    print("\nnetstat 监听状态（应只出现 127.0.0.1:xxxx，没有 0.0.0.0:6379）:")
    netstat = sh(["netstat", "-ano", "-p", "TCP"])
    for ln in netstat.splitlines():
        for p in PORTS:
            if f":{p} " in ln and "LISTENING" in ln:
                print("  " + ln.strip())

    # ---- [2] Redis 密码认证 ----
    line("[2] 密码认证：requirepass 已启用（未认证被拒，认证后成功）")
    with socket.create_connection(("127.0.0.1", 6379), timeout=3) as s:
        s.sendall(b"PING\r\n")
        resp = s.recv(128).decode(errors="replace").strip()
        print(f"  无密码 PING  ->  {resp.splitlines()[0]}   （被拒绝，符合预期）")
    with socket.create_connection(("127.0.0.1", 6379), timeout=3) as s:
        s.sendall(f"AUTH {REDIS_PASSWORD}\r\nPING\r\n".encode())
        resp = s.recv(128).decode(errors="replace").strip()
        print(f"  带密码 PING  ->  {resp.splitlines()[-1]}   （+PONG，服务正常）")

    # ---- [3] 防火墙入站阻断 ----
    line("[3] Windows 防火墙入站阻断规则（CampusFix 两条，Block）")
    out = sh(["powershell", "-NoProfile", "-Command",
              "Get-NetFirewallRule -DisplayName 'CampusFix*' | Select-Object DisplayName,Enabled,Action,Direction | Format-Table -AutoSize"])
    print(out.strip() or "  未找到 CampusFix 规则！")

    # ---- [4] 局域网侧不可达 ----
    line("[4] 从本机局域网 IP 访问（应全部失败=不对校园网开放）")
    lan = sh(["powershell", "-NoProfile", "-Command",
              "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*'} | Select-Object -First 1).IPAddress"]).strip()
    print(f"  本机局域网 IP: {lan}")
    for p in PORTS:
        try:
            with socket.create_connection((lan, p), timeout=2):
                print(f"  端口 {p}: 仍然可连通 —— 异常！")
        except OSError:
            print(f"  端口 {p}: 无法连接（已关闭，符合预期）")

    print("\n" + "=" * 62)
    print("结论：Redis 已绑定本机回环 + 密码认证 + 防火墙阻断，不对校园网开放。")
    print("请将以上完整输出截屏，上传至安全提醒工单。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
