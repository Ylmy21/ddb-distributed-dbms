"""M5 监控：采样线程 + /monitor/* 端点。

每 2s 采一次（15 分钟环形缓冲）：
  - 各 DBMS 节点：serverStatus（连接数/内存/opcounters 增量->速率）、
    dbStats（对象数/数据量/索引量）、副本集角色与备节点延迟
  - Redis：命中率、key 数、ops/s
  - HDFS：容量/剩余/文件数（NameNode JMX）
  - 应用自身：QPS（请求中间件计数）、P95 延迟
单个数据源故障不影响其他源（O-c 摘节点演示时监控不崩）。
"""

from __future__ import annotations

import threading
import time
from collections import Counter, deque

import requests
from fastapi import APIRouter

from . import config
from .router import get_router

router = APIRouter(prefix="/monitor")

SAMPLE_INTERVAL = 2.0
MAX_SAMPLES = 450          # 2s * 450 = 15 分钟


class Monitor:
    def __init__(self) -> None:
        self.series: deque[dict] = deque(maxlen=MAX_SAMPLES)
        self.req_counts: Counter = Counter()
        self.req_recent: deque[float] = deque(maxlen=2000)
        self._req_lock = threading.Lock()
        self._last_ops: dict[str, tuple[float, dict]] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- 应用自身 ----
    # 内部流量不计入业务 QPS：监控页轮询/静态页/健康检查（否则曲线自引用，显示~0.6假QPS）
    EXCLUDE = ("/monitor", "/static", "/health", "/favicon")

    def note_request(self, path: str) -> None:
        with self._req_lock:
            self.req_counts[path] += 1
            if not path.startswith(self.EXCLUDE):
                self.req_recent.append(time.time())

    # ---- 各数据源采样 ----
    def _mongo_node(self, node: str) -> dict:
        r = get_router()
        cli = r.client(node)
        out: dict = {"node": node, "label": r.node_info(node)["label"], "ok": True}
        try:
            ss = cli.admin.command("serverStatus")
            hello = cli.admin.command("hello")
            now = time.time()
            ops = ss.get("opcounters", {})
            prev = self._last_ops.get(node)
            rate = {}
            if prev:
                el = max(now - prev[0], 1e-6)
                rate = {k: round((ops[k] - prev[1].get(k, 0)) / el, 1) for k in ops}
            self._last_ops[node] = (now, ops)
            out.update({
                "role": "PRIMARY" if hello.get("isWritablePrimary") else "SECONDARY",
                "setName": hello.get("setName"),
                "connections": ss.get("connections", {}).get("current"),
                "residentMB": round(ss.get("mem", {}).get("resident", 0)),
                "uptimeS": ss.get("uptime"),
                "opRate": rate,
            })
            # 备节点延迟（rs 里各成员状态）
            try:
                rs = cli.admin.command("replSetGetStatus")
                out["members"] = [{"name": m["name"].split(":")[0], "state": m["stateStr"],
                                   "lagS": max(0, round((rs["date"] - m.get("optimeDate", rs["date"])).total_seconds(), 1))}
                                  for m in rs["members"]]
            except Exception:  # noqa: BLE001
                pass
            db = cli[config.DB_NAME]
            st = db.command("dbStats", scale=1048576)
            out["db"] = {"objects": st.get("objects"), "dataMB": round(st.get("dataSize", 0), 1),
                         "storageMB": round(st.get("storageSize", 0), 1), "indexMB": round(st.get("indexSize", 0), 1)}
            out["collections"] = {c: db[c].estimated_document_count()
                                  for c in ("user", "article", "read", "beread", "popular_rank")
                                  if db[c].estimated_document_count() > 0}
        except Exception as e:  # noqa: BLE001
            out.update({"ok": False, "error": str(e).split("(")[0][:60]})
            r.invalidate(node)   # O-a：当前候选失效，下个采样周期重选新主
        return out

    def _redis_stats(self) -> dict:
        from redis import Redis
        try:
            c = Redis.from_url(config.REDIS_URL, socket_timeout=1.5)
            info = c.info("stats")
            ks = c.info("keyspace").get("db0", {})
            hits, misses = info.get("keyspace_hits", 0), info.get("keyspace_misses", 0)
            total = hits + misses
            return {"ok": True, "opsPerSec": info.get("instantaneous_ops_per_sec"),
                    "keys": ks.get("keys", 0), "hitRate": round(hits / total * 100, 1) if total else None}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e).split("(")[0][:60]}

    def _hdfs_stats(self) -> dict:
        try:
            import json as _json
            # 存储位置走 catalog（O-d 迁移后监控自动采样 DC2 的 NameNode）
            store = get_router().hdfs_store
            jmx = requests.get(
                f"{store['jmx']}?qry=Hadoop:service=NameNode,name=NameNodeInfo",
                timeout=3).json()
            b = jmx["beans"][0]
            total, used = b.get("CapacityTotal", 0), b.get("CapacityUsed", 0)
            live = 0
            if not total and b.get("LiveNodes"):      # Hadoop 2.7: 容量在 LiveNodes 串里
                for dn in _json.loads(b["LiveNodes"]).values():
                    total += dn.get("capacity", 0)
                    used += dn.get("usedSpace", 0)
                    live += 1
            elif b.get("LiveNodes"):
                live = len(_json.loads(b["LiveNodes"]))
            return {"ok": True, "dc": store.get("_id"),
                    "totalGB": round(total / 2**30, 1), "usedGB": round(used / 2**30, 1),
                    "usedPct": round(used / total * 100, 1) if total else 0,
                    "files": b.get("TotalFiles"), "blocks": b.get("TotalBlocks"),
                    "liveNodes": live}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e).split("(")[0][:60]}

    # ---- 主循环 ----
    def _sample(self) -> dict:
        r = get_router()
        node_ids = sorted({n for t in ("user", "article", "read", "beread", "popular_rank")
                           for n in r.scan_nodes(t)})
        snap: dict = {"ts": time.time(),
                      "nodes": [self._mongo_node(n) for n in node_ids],
                      "redis": self._redis_stats(),
                      "hdfs": self._hdfs_stats()}
        with self._req_lock:
            now = snap["ts"]
            snap["app"] = {"qps": round(sum(1 for t in self.req_recent if now - t < 10) / 10, 1),
                           "topPaths": [{"path": p, "count": c} for p, c in self.req_counts.most_common(6)]}
        return snap

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()

        def run():
            while not self._stop.wait(SAMPLE_INTERVAL):
                try:
                    self.series.append(self._sample())
                except Exception:  # noqa: BLE001
                    pass

        self._thread = threading.Thread(target=run, daemon=True, name="ddb-monitor")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()


monitor = Monitor()


@router.get("/snapshot")
def snapshot():
    """当前一帧（节点表/Redis/HDFS/分配目录）。"""
    r = get_router()
    s = monitor.series[-1] if monitor.series else monitor._sample()
    s = dict(s)
    s["fragments"] = r.fragments
    s["nodes_meta"] = [{"id": k, **{x: v for x, v in r.node_info(k).items() if x != "_id"}}
                       for k in sorted({n for t in ("user", "article", "read", "beread", "popular_rank")
                                        for n in r.scan_nodes(t)})]
    return s


@router.get("/history")
def history():
    """时间序列（前端画折线图）。"""
    keys = ["appQps", "q1", "q2", "i1", "i2", "c1", "c2"]
    out = {k: [] for k in keys}
    out["ts"] = []
    for s in monitor.series:
        out["ts"].append(round(s["ts"]))
        out["appQps"].append(s["app"]["qps"])
        n1 = next((n for n in s["nodes"] if n.get("label") == "DBMS1"), {})
        n2 = next((n for n in s["nodes"] if n.get("label") == "DBMS2"), {})
        out["q1"].append(n1.get("opRate", {}).get("query"))
        out["q2"].append(n2.get("opRate", {}).get("query"))
        out["i1"].append(n1.get("opRate", {}).get("insert"))
        out["i2"].append(n2.get("opRate", {}).get("insert"))
        out["c1"].append(n1.get("connections"))
        out["c2"].append(n2.get("connections"))
    return out
