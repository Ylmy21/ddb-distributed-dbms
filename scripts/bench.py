"""M6 评估实验：为报告的 evaluation 章节产出可复现的量化数据。

跑在【默认分片布局】（2 个 DC1 DBMS）上，全程只做安全操作：
  - 查询类实验：GET /users /articles /userreads /popular（只读）
  - 写入类实验：POST /users /reads，用 bench- 前缀标识，结束后直连 Mongo 清理
  - 聚合类实验（可选 --with-aggregate）：populate-beread / compute-ranks 重算计时

输出: docs/evaluation-results.md（Markdown 表格，直接贴进报告）

用法:
    D:/anaconda3/python.exe scripts/bench.py
    D:/anaconda3/python.exe scripts/bench.py --n 200 --with-aggregate
    D:/anaconda3/python.exe scripts/bench.py --out docs/evaluation-results.md
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import statistics
import sys
import time

import requests

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

API = "http://127.0.0.1:8000"
S = requests.Session()


def pct(xs: list[float], p: float) -> float:
    if not xs:
        return float("nan")
    xs = sorted(xs)
    k = max(0, min(len(xs) - 1, round(p / 100 * (len(xs) - 1))))
    return xs[k]


def stats_line(xs: list[float]) -> dict:
    return {"n": len(xs), "mean": round(statistics.fmean(xs), 1) if xs else None,
            "p50": round(pct(xs, 50), 1), "p95": round(pct(xs, 95), 1)}


def timed_get(path: str, n: int, **params) -> list[float]:
    xs = []
    for _ in range(n):
        t0 = time.perf_counter()
        r = S.get(f"{API}{path}", params=params, timeout=30)
        r.raise_for_status()
        xs.append((time.perf_counter() - t0) * 1000)
    return xs


def section(title: str) -> None:
    print(f"\n===== {title} =====")


# ---------------- E1: 分片键路由 vs fan-out ----------------

def e1_routed_vs_fanout(n: int) -> dict:
    section("E1 定向路由 vs fan-out（/users，limit=20）")
    routed = timed_get("/users", n, region="Beijing", limit=20)
    fanout = timed_get("/users", n, limit=20)
    out = {"routed": stats_line(routed), "fanout": stats_line(fanout)}
    print(f"  routed  (region=Beijing): {out['routed']}")
    print(f"  fan-out (无条件):          {out['fanout']}")
    return out


# ---------------- E2: Redis 缓存命中率与延迟 ----------------

def e2_cache(n_aid: int, n_uid: int) -> dict:
    section("E2 cache-aside 命中率与延迟（/articles/{aid} /userreads/{uid}）")

    def run(path_fmt: str, ids: list[str]) -> dict:
        lat_hit, lat_miss, hits, misses = [], [], 0, 0
        for x in ids:
            t0 = time.perf_counter()
            r = S.get(f"{API}{path_fmt.format(x=x)}", timeout=30)
            r.raise_for_status()
            dt = (time.perf_counter() - t0) * 1000
            if r.json().get("cache") == "hit":
                lat_hit.append(dt)
                hits += 1
            else:
                lat_miss.append(dt)
                misses += 1
        return {"hits": hits, "misses": misses,
                "hitRatePct": round(hits / (hits + misses) * 100, 1) if (hits + misses) else None,
                "latencyHit": stats_line(lat_hit), "latencyMiss": stats_line(lat_miss)}

    aids = [d["aid"] for d in S.get(f"{API}/articles", params={"limit": n_aid}, timeout=60)
            .json()["data"]]
    uids = [d["uid"] for d in S.get(f"{API}/users", params={"limit": n_uid}, timeout=60)
            .json()["data"]]
    # 打乱后先各访问一遍（填充缓存），再访问第二遍（应全部命中）
    arts1 = run("/articles/{x}", aids)
    arts2 = run("/articles/{x}", aids)
    joins1 = run("/userreads/{x}", uids)
    joins2 = run("/userreads/{x}", uids)
    print(f"  /articles 两轮: 第一轮 {arts1['hits']}hit/{arts1['misses']}miss, "
          f"第二轮 {arts2['hits']}hit/{arts2['misses']}miss")
    print(f"    miss 延迟 {arts1['latencyMiss']} -> hit 延迟 {arts2['latencyHit']}")
    print(f"  /userreads 两轮: {joins1['hits']}hit/{joins1['misses']}miss -> "
          f"{joins2['hits']}hit/{joins2['misses']}miss")
    print(f"    miss 延迟 {joins1['latencyMiss']} -> hit 延迟 {joins2['latencyHit']}")
    return {"articles": {"round1": arts1, "round2": arts2},
            "userreads": {"round1": joins1, "round2": joins2}}


# ---------------- E3: 分布式 join ----------------

def e3_join(n: int) -> dict:
    section("E3 User⋈Read⋈Article 分布式 join（/userreads/{uid}）")
    uids = [d["uid"] for d in S.get(f"{API}/users", params={"limit": n}, timeout=60).json()["data"]]
    # 先全部访问一遍填缓存，再计时（衡量稳态 join 延迟）
    for u in uids:
        S.get(f"{API}/userreads/{u}", params={"limit": 20}, timeout=60).raise_for_status()
    xs = []
    for u in uids:
        t0 = time.perf_counter()
        r = S.get(f"{API}/userreads/{u}", params={"limit": 20}, timeout=30)
        r.raise_for_status()
        xs.append((time.perf_counter() - t0) * 1000)
    out = stats_line(xs)
    print(f"  join 稳态延迟: {out}")
    return out


# ---------------- E4: 写入吞吐 ----------------

def e4_writes(n: int) -> dict:
    section("E4 写入吞吐（POST /users /reads，bench- 前缀）")
    created_uids: list[str] = []

    t0 = time.perf_counter()
    ok = 0
    for i in range(n):
        region = "Beijing" if i % 2 else "Hong Kong"
        r = S.post(f"{API}/users", json={
            "uid": f"bench-{i}", "region": region, "name": f"bench-{i}",
            "gender": "m", "dept": "deptB", "language": "en",
        }, timeout=30)
        if r.status_code == 201:
            ok += 1
            created_uids.append(f"bench-{i}")
    dt = time.perf_counter() - t0
    user_ops = round(ok / dt, 1) if dt else None
    print(f"  /users: {ok}/{n} 成功, {user_ops} ops/s")

    t0 = time.perf_counter()
    ok2 = 0
    for i in range(n):
        uid = created_uids[i % len(created_uids)] if created_uids else "1"
        r = S.post(f"{API}/reads", json={"uid": uid, "aid": str(i % 50 + 1),
                                         "readTimeLength": "30",
                                         "agreeOrNot": "1", "commentOrNot": "0",
                                         "shareOrNot": "0", "timestamp": "1770000000000"},
                   timeout=30)
        if r.status_code == 201:
            ok2 += 1
    dt2 = time.perf_counter() - t0
    read_ops = round(ok2 / dt2, 1) if dt2 else None
    print(f"  /reads: {ok2}/{n} 成功, {read_ops} ops/s")
    return {"usersOps": user_ops, "readsOps": read_ops, "cleanup": _cleanup(created_uids)}


def _cleanup(created_uids: list[str]) -> dict:
    """直连两个 DBMS 清掉 bench- 前缀的测试数据（与 fuzz.py 同款做法）。"""
    removed = {}
    try:
        from pymongo import MongoClient
        for port, label in ((27017, "mongo1a"), (27018, "mongo2a")):
            db = MongoClient(f"mongodb://127.0.0.1:{port}/?directConnection=true",
                             serverSelectionTimeoutMS=3000)["ddb"]
            a = db["user"].delete_many({"uid": {"$regex": "^bench-"}}).deleted_count
            b = db["read"].delete_many({"uid": {"$regex": "^bench-"}}).deleted_count
            removed[label] = {"user": a, "read": b}
    except Exception as e:  # noqa: BLE001
        removed = {"error": str(e).split("(")[0][:60]}
    print(f"  清理 bench- 测试数据: {removed}")
    return removed


# ---------------- E5: 聚合管道 ----------------

def e5_aggregate() -> dict:
    section("E5 聚合管道下推计时（populate-beread / compute-ranks）")
    t0 = time.perf_counter()
    r1 = S.post(f"{API}/admin/populate-beread", timeout=1800)
    r1.raise_for_status()
    d1 = r1.json()
    t1 = time.perf_counter() - t0
    t0 = time.perf_counter()
    r2 = S.post(f"{API}/admin/compute-ranks", timeout=1800)
    r2.raise_for_status()
    d2 = r2.json()
    t2 = time.perf_counter() - t0
    print(f"  populate-beread: {d1.get('articles')} 篇文章聚合, 应用侧计时 {t1:.1f}s"
          f"（管道下推执行 {d1.get('secs')}s）")
    print(f"  compute-ranks: {d2.get('periods')} 期榜单, 应用侧计时 {t2:.1f}s"
          f"（管道下推执行 {d2.get('secs')}s）")
    return {"populate_beread": {"articles": d1.get("articles"), "secs": d1.get("secs"),
                                "wall_secs": round(t1, 1)},
            "compute_ranks": {"periods": d2.get("periods"), "secs": d2.get("secs"),
                              "wall_secs": round(t2, 1)}}


# ---------------- 报告输出 ----------------

def md_report(results: dict) -> str:
    st = S.get(f"{API}/stats", timeout=60).json()
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "# Evaluation results (auto-generated by scripts/bench.py)",
        f"\n- Generated: {now}  ",
        f"- Dataset: users={st['totals'].get('user', 0)}, articles={st['totals'].get('article', 0)},"
        f" reads={st['totals'].get('read', 0)}, beread={st['totals'].get('beread', 0)}  ",
        "- Latency unit: ms (client-side, includes HTTP)",
        "",
        "## E1 Routed query vs fan-out (GET /users, limit=20)",
        "",
        "| mode | mean | p50 | p95 |",
        "|---|---|---|---|",
    ]
    for mode, key in (("routed (region=Beijing)", "routed"), ("fan-out (no condition)", "fanout")):
        s = results["e1"][key]
        lines.append(f"| {mode} | {s['mean']} | {s['p50']} | {s['p95']} |")
    lines += [
        "",
        "## E2 Cache-aside effect (two rounds; round 1 = cold/miss, round 2 = warm/hit)",
        "",
        "| endpoint | hit rate (round2) | miss latency p50 | hit latency p50 | speedup (p50) |",
        "|---|---|---|---|---|",
    ]
    for name, key in (("GET /articles/{aid}", "articles"), ("GET /userreads/{uid}", "userreads")):
        r1 = results["e2"][key]["round1"]
        r2 = results["e2"][key]["round2"]
        m50 = r1["latencyMiss"]["p50"]
        h50 = r2["latencyHit"]["p50"]
        sp = round(m50 / h50, 2) if h50 else "—"
        lines.append(f"| {name} | {r2['hitRatePct']}% | {m50} | {h50} | {sp}x |")
    lines += [
        "",
        "## E3 Distributed join User⋈Read⋈Article (steady state, warm cache)",
        "",
    ]
    s = results["e3"]
    lines.append(f"mean={s['mean']} ms, p50={s['p50']} ms, p95={s['p95']} ms (n={s['n']})")
    lines += [
        "",
        "## E4 Write throughput",
        "",
        "| endpoint | throughput |",
        "|---|---|",
        f"| POST /users | {results['e4']['usersOps']} ops/s |",
        f"| POST /reads | {results['e4']['readsOps']} ops/s |",
    ]
    if "e5" in results:
        lines += [
            "",
            "## E5 Aggregation pushdown (1M reads, fan-out to 2 nodes)",
            "",
            "| pipeline | app-side wall time | pipeline-reported secs | scale |",
            "|---|---|---|---|",
            f"| populate-beread | {results['e5']['populate_beread']['wall_secs']}s "
            f"| {results['e5']['populate_beread']['secs']}s "
            f"| {results['e5']['populate_beread']['articles']} articles |",
            f"| compute-ranks | {results['e5']['compute_ranks']['wall_secs']}s "
            f"| {results['e5']['compute_ranks']['secs']}s "
            f"| {results['e5']['compute_ranks']['periods']} periods |",
        ]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100, help="每个实验的请求次数（默认 100）")
    ap.add_argument("--with-aggregate", action="store_true",
                    help="包含 E5 聚合重算（会重建 beread/rank 表，约几十秒）")
    ap.add_argument("--out", default="docs/evaluation-results.md", help="输出 markdown 路径")
    args = ap.parse_args()

    health = S.get(f"{API}/health", timeout=10).json()
    if not (health.get("mongo1", {}).get("ok") and health.get("mongo2", {}).get("ok")):
        print("ABORT: /health 显示 DBMS 不可用，请在默认布局下运行 bench")
        sys.exit(1)

    results: dict = {}
    results["e1"] = e1_routed_vs_fanout(args.n)
    results["e2"] = e2_cache(n_aid=30, n_uid=30)
    results["e3"] = e3_join(n=min(args.n, 100))
    results["e4"] = e4_writes(n=args.n)
    if args.with_aggregate:
        results["e5"] = e5_aggregate()

    md = md_report(results)
    out = args.out
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"\n报告已写入 {out}")
    with open(out + ".json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(f"原始数据已写入 {out}.json")


if __name__ == "__main__":
    main()
