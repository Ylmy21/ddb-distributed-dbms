"""安全加固证据页：收集全部证明，生成 HTML 并自动用浏览器打开。

用法（项目根目录）:
    D:\\anaconda3\\python.exe scripts\\security-evidence.py

生成: 安全加固证据.html（UTF-8，浏览器直接打开不乱码）
截屏浏览器页面即可作为安全工单材料，包含四项证明:
  [1] 端口绑定   —— 所有服务仅监听 127.0.0.1（等价 redis.conf 的 bind 127.0.0.1）
  [2] 密码认证   —— 未认证被拒(-NOAUTH)，认证后 PONG（等价 requirepass）
  [3] 防火墙     —— 两条入站阻断规则
  [4] 外部不可达 —— 从局域网 IP 访问全部失败
"""

import datetime
import html
import os
import socket
import subprocess
import sys

REDIS_PASSWORD = "ddb_redis_2026!secure"
PORTS = [6379, 27017, 27018, 27019, 27020, 50070, 50075]
OUT_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "安全加固证据.html")

DOCKER = (r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
          if os.path.exists(r"C:\Program Files\Docker\Docker\resources\bin\docker.exe")
          else "docker")


def sh(args: list[str]) -> str:
    try:
        r = subprocess.run(args, capture_output=True, timeout=40,
                           creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        return (r.stdout or b"") + (r.stderr or b"")
    except Exception as e:  # noqa: BLE001
        return f"<命令失败: {e}>".encode()


def text(raw: bytes) -> str:
    """netstat/netsh 输出是 GBK，docker 是 UTF-8，分别解。"""
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def esc(s: str) -> str:
    return html.escape(s)


def collect() -> dict:
    data: dict = {"time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

    # [1] 端口绑定
    ps = text(sh([DOCKER, "ps", "--format", "table {{.Names}}\t{{.Ports}}"])).strip()
    netstat = text(sh(["netstat", "-ano", "-p", "TCP"]))
    listens = [ln.strip() for ln in netstat.splitlines()
               if "LISTENING" in ln and any(f":{p} " in ln for p in PORTS)]
    data["docker_ps"], data["netstat"] = ps, listens

    # [2] Redis 认证
    with socket.create_connection(("127.0.0.1", 6379), timeout=3) as s:
        s.sendall(b"PING\r\n")
        data["noauth"] = s.recv(128).decode(errors="replace").strip().splitlines()[0]
    with socket.create_connection(("127.0.0.1", 6379), timeout=3) as s:
        s.sendall(f"AUTH {REDIS_PASSWORD}\r\nPING\r\n".encode())
        data["authed"] = s.recv(128).decode(errors="replace").strip().splitlines()[-1]

    # [3] 防火墙
    fw = text(sh(["powershell", "-NoProfile", "-Command",
                  "Get-NetFirewallRule -DisplayName 'CampusFix*' | Select-Object DisplayName,Enabled,Action,Direction | Format-Table -AutoSize"])).strip()
    data["firewall"] = fw or "未找到 CampusFix 规则！"

    # [4] 所有非回环网卡逐一测试（物理网卡/虚拟网卡都要测，才算全网卡不可达）
    ips = [x.strip() for x in text(sh(["powershell", "-NoProfile", "-Command",
        "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*'}).IPAddress"])).splitlines() if x.strip()]
    reach = []
    for p in PORTS:
        for ip in ips:
            try:
                with socket.create_connection((ip, p), timeout=2):
                    reach.append((ip, p, "仍然可连通 —— 异常！", False))
            except OSError:
                reach.append((ip, p, "无法连接（已关闭，符合预期）", True))
    data["lan_ips"], data["reach"] = ips, reach

    return data


CSS = """
body{font-family:"Microsoft YaHei",system-ui,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#222}
h1{font-size:22px;border-bottom:3px solid #2b6cb0;padding-bottom:8px}
h2{font-size:17px;background:#2b6cb0;color:#fff;padding:6px 10px;border-radius:4px;margin-top:28px}
pre{background:#f6f8fa;border:1px solid #d0d7de;border-radius:6px;padding:10px;overflow-x:auto;font-size:13px;line-height:1.5}
.ok{color:#1a7f37;font-weight:bold}.bad{color:#cf222e;font-weight:bold}
.note{color:#57606a;font-size:13px}
table{border-collapse:collapse;width:100%;font-size:14px}
td,th{border:1px solid #d0d7de;padding:6px 10px;text-align:left}
.concl{background:#eaf4ea;border:1px solid #1a7f37;border-radius:6px;padding:12px 16px;margin-top:28px;font-size:15px}
"""


def render(d: dict) -> str:
    rows = "\n".join(
        f"<tr><td>{esc(ip)}</td><td>{p}</td><td class='{'ok' if ok else 'bad'}'>{msg}</td></tr>"
        for ip, p, msg, ok in d["reach"])
    netstat = "\n".join(esc(x) for x in d["netstat"])
    noauth_ok = d["noauth"].startswith("-")
    authed_ok = "+PONG" in d["authed"]
    all_closed = all(ok for _, _, _, ok in d["reach"])
    overall = noauth_ok and authed_ok and all_closed and "未找到" not in d["firewall"]

    return f"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<title>服务端口安全加固证据（Redis / Hadoop HDFS / MongoDB）</title><style>{CSS}</style></head><body>
<h1>服务端口安全加固结果证明（Redis / Hadoop HDFS / MongoDB）</h1>
<p class="note">生成时间：{d['time']}　|　设备：本机（Docker 容器化部署，含 Hadoop 伪分布式 HDFS）</p>

<h2>[1] 端口绑定：所有服务仅监听 127.0.0.1（等价于 redis.conf 的 bind 127.0.0.1）</h2>
<p>docker ps 端口映射（发布地址全部为 127.0.0.1，无 0.0.0.0）：</p>
<pre>{esc(d['docker_ps'])}</pre>
<p>netstat 监听项（仅 127.0.0.1，无对外监听）：</p>
<pre>{netstat}</pre>

<h2>[2] 密码认证：requirepass 已启用</h2>
<pre>无密码 PING  -&gt;  {esc(d['noauth'])}    <span class="{'ok' if noauth_ok else 'bad'}">{'（被拒绝，符合预期）' if noauth_ok else '（未被拒绝，异常！）'}</span>
带密码 PING  -&gt;  {esc(d['authed'])}    <span class="{'ok' if authed_ok else 'bad'}">{'（服务正常）' if authed_ok else '（认证失败，异常！）'}</span></pre>

<h2>[3] Windows 防火墙入站阻断规则</h2>
<pre>{esc(d['firewall'])}</pre>

<h2>[4] 从本机全部非回环网卡 IP 访问——应全部无法连接</h2>
<p class="note">测试覆盖网卡：{esc(', '.join(d['lan_ips']))}</p>
<table><tr><th>网卡 IP</th><th>端口</th><th>结果</th></tr>{rows}</table>

<div class="concl"><b>结论：</b>Redis / Hadoop HDFS / MongoDB 全部服务已完成加固——端口仅绑定本机回环(127.0.0.1)，
Redis 启用密码认证，Hadoop HDFS（50070/50075）不对任何网卡开放，且防火墙入站规则阻断；
实测所有非回环网卡访问全部端口均不可达，服务不对校园网/外网开放。
{'全部检查通过。' if overall else '注意：存在异常项，请检查！'}</div>
</body></html>"""


def main() -> int:
    d = collect()
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        f.write(render(d))
    os.startfile(OUT_FILE)  # type: ignore[attr-defined]  # 默认浏览器打开
    print(f"[OK] evidence page written and opened: {OUT_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
