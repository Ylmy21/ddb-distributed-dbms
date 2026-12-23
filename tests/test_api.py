"""API 一致性 / 路由快速验收（需要已启动的栈：API 8000、mongo1a 27017、mongo2a 27018）。

每个检查打印一行 PASS/FAIL，末尾汇总；创建的测试数据以 `_fuzz` 标记并清理。
不会改动既有数据。

运行: python3 tests/test_api.py
"""

from __future__ import annotations

import json
import sys
import uuid

import requests
from pymongo import MongoClient

API = "http://127.0.0.1:8000"
N1 = MongoClient("mongodb://127.0.0.1:27017/?directConnection=true",
                 serverSelectionTimeoutMS=3000)["ddb"]
N2 = MongoClient("mongodb://127.0.0.1:27018/?directConnection=true",
                 serverSelectionTimeoutMS=3000)["ddb"]

results: list[tuple[bool, str, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((bool(cond), name, detail))
    print(f"{'PASS' if cond else 'FAIL'}: {name}" + (f" — {detail}" if detail else ""))


def get(path: str, **kw):
    return requests.get(API + path, timeout=30, **kw)


def post(path: str, body: dict):
    return requests.post(API + path, json=body, timeout=30)


def delete_data() -> None:
    for n in (N1, N2):
        n["user"].delete_many({"uid": {"$regex": "^test-"}})
        n["article"].delete_many({"aid": {"$regex": "^test-"}})
        n["read"].delete_many({"uid": {"$regex": "^test-"}})


def main() -> int:
    uid = f"test-{uuid.uuid4().hex[:8]}"
    aid = f"test-{uuid.uuid4().hex[:8]}"
    dup_aid = f"test-dup-{uuid.uuid4().hex[:8]}"

    # 1. 服务与依赖健康
    h = get("/health").json()
    check("health: mongo1/mongo2/redis 全部 ok",
          h["mongo1"]["ok"] and h["mongo2"]["ok"] and h["redis"])

    # 2. 带分片键的用户查询只打目标节点
    r = get("/users?region=Beijing&limit=20").json()
    check("GET /users?region=Beijing: 20 行且全部 Beijing",
          r["count"] == 20 and all(d["region"] == "Beijing" for d in r["data"]))

    # 3. 另一 region
    r = get("/users?region=Hong%20Kong&limit=20").json()
    check("GET /users?region=Hong Kong: 20 行且全部 Hong Kong",
          r["count"] == 20 and all(d["region"] == "Hong Kong" for d in r["data"]))

    # 4. fan-out 去重（science 双副本不能让文章重复）
    r = get("/articles?category=science&limit=100").json()
    aids = [d["aid"] for d in r["data"]]
    check("fan-out 去重: science 无重复 aid", len(aids) == len(set(aids)) == r["count"],
          f"count={r['count']}")

    # 5. 单用户读取定位到正确节点
    r = get("/users/1").json()
    check("GET /users/1: 命中 mongo1a", r["node"] == "mongo1a" and r["data"]["uid"] == "1")

    # 6. technology 只落在 mongo2a
    r = get("/articles?category=technology&limit=50").json()
    check("GET /articles?category=technology: 全部 technology",
          r["count"] == 50 and all(d["category"] == "technology" for d in r["data"]))

    # 7. 缓存 miss -> hit
    a = get("/articles/3").json()
    b = get("/articles/3").json()
    check("缓存 miss->hit: /articles/3", a.get("cache") == "miss" and b.get("cache") == "hit",
          f"{a.get('cache')} -> {b.get('cache')}")

    # 8. 正文走 HDFS 且与直接读 WebHDFS 一致
    doc = N1["article"].find_one({"aid": "1"}, {"_id": 0})
    store = get("/admin/stores").json()["active"]
    url = f"{store['webhdfs']}{doc['hdfsDir']}/{doc['text']}?op=OPEN&user.name=root"
    rr = requests.get(url, allow_redirects=False, timeout=30)
    if rr.status_code in (301, 302, 307):
        from urllib.parse import urlsplit, urlunsplit
        p = urlsplit(rr.headers["Location"])
        rr = requests.get(urlunsplit((p.scheme, store["datanode_host"], p.path, p.query, "")),
                          timeout=60)
    text = get("/articles/1/text").json()
    check("GET /articles/1/text: 与 HDFS 原文一致",
          rr.status_code == 200 and text["text"] == rr.text and len(rr.text) > 100,
          f"{len(rr.text)} chars")

    # 9. 分布式 join：用户与阅读同置（join_node_local）
    r = get("/userreads/5?limit=5").json()["data"]
    check("GET /userreads/5: join_node_local 与用户节点一致（mongo1a）",
          r["join_node_local"] == "mongo1a" and r["user"]["uid"] == "5"
          and len(r["reads"]) == 5 and all(x["uid"] == "5" for x in r["reads"]))

    # 10. 用户写入按 region 路由，且只在目标节点
    rr = post("/users", {"uid": uid, "region": "Beijing", "name": "api-test", "_fuzz": 1})
    in1 = N1["user"].count_documents({"uid": uid})
    in2 = N2["user"].count_documents({"uid": uid})
    check("POST /users (Beijing): 201 且只写 mongo1a",
          rr.status_code == 201 and rr.json()["nodes"] == ["mongo1a"]
          and in1 == 1 and in2 == 0, f"{rr.status_code}, ({in1},{in2})")

    # 11. science 文章双写
    rr = post("/articles", {"aid": aid, "category": "science", "title": "api-test", "_fuzz": 1})
    in1 = N1["article"].count_documents({"aid": aid})
    in2 = N2["article"].count_documents({"aid": aid})
    check("POST /articles (science): 201 且两节点各一份",
          rr.status_code == 201 and in1 == 1 and in2 == 1, f"{rr.status_code}, ({in1},{in2})")

    # 12. 阅读写入按用户 region 路由
    rr = post("/reads", {"uid": uid, "aid": aid, "readTimeLength": "5",
                         "agreeOrNot": "0", "commentOrNot": "0", "shareOrNot": "0",
                         "_fuzz": 1})
    in1 = N1["read"].count_documents({"uid": uid})
    in2 = N2["read"].count_documents({"uid": uid})
    check("POST /reads (Beijing 用户): 201 且只写 mongo1a",
          rr.status_code == 201 and rr.json()["nodes"] == ["mongo1a"]
          and in1 == 1 and in2 == 0, f"{rr.status_code}, ({in1},{in2})")

    # 13. 重复 aid 跨类别：409，且不能留下半份副本（回归 B4）
    rr = post("/articles", {"aid": dup_aid, "category": "technology", "title": "x", "_fuzz": 1})
    r2 = post("/articles", {"aid": dup_aid, "category": "science", "title": "x", "_fuzz": 1})
    s1 = N1["article"].count_documents({"aid": dup_aid, "category": "science"})
    t2 = N2["article"].count_documents({"aid": dup_aid, "category": "technology"})
    check("重复 aid 跨类别: 409 且无半写",
          rr.status_code == 201 and r2.status_code == 409 and s1 == 0 and t2 == 1,
          f"{r2.status_code}, science_on_n1={s1}")

    # 14. 非法类别被拒绝
    rr = post("/articles", {"category": "physics", "title": "x"})
    check("POST /articles (非法 category): 400", rr.status_code == 400, str(rr.status_code))

    # 15. 分片键不可改
    rr = requests.put(f"{API}/users/1", json={"region": "Hong Kong"}, timeout=30)
    check("PUT /users/1 region: 400（分片键不可改）", rr.status_code == 400, str(rr.status_code))

    delete_data()
    bad = [x for x in results if not x[0]]
    print(f"\n{'PASS' if not bad else 'FAIL'}: {len(results) - len(bad)}/{len(results)} checks")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
