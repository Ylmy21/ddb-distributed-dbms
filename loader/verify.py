"""对账脚本：验证分片正确性、副本一致性、HDFS 文件。

用法（loader 容器内）: python verify.py [--full-hdfs]
默认 HDFS 抽检 20 篇文章；--full-hdfs 全量列目录数（10000 个 LISTSTATUS 里只查父目录一次）。
"""

from __future__ import annotations

import argparse
import os
import random

import orjson
from pymongo import MongoClient

import catalog
import hdfs_client as hdfs

DATA = os.environ.get("DATA_DIR", "/data")
DB = "ddb"

PASS, FAIL = "[PASS]", "[FAIL]"
results: list[tuple[str, str, bool]] = []


def check(name: str, detail: str, ok: bool) -> None:
    results.append((name, detail, ok))
    print(f"  {PASS if ok else FAIL} {name}: {detail}")


def src_count(fname: str) -> int:
    n = 0
    with open(os.path.join(DATA, fname), "rb") as f:
        for _ in f:
            n += 1
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full-hdfs", action="store_true")
    args = ap.parse_args()

    c1 = MongoClient(catalog.NODES["mongo1a"]["uri"])[DB]
    c2 = MongoClient(catalog.NODES["mongo2a"]["uri"])[DB]

    print("[user]")
    n_src = src_count("user.dat")
    bj1 = c1["user"].count_documents({"region": "Beijing"})
    hk1 = c1["user"].count_documents({"region": {"$ne": "Beijing"}})
    hk2 = c2["user"].count_documents({})
    check("总数对账", f"源 {n_src} = node1 {bj1} + node2 {hk2}", n_src == bj1 + hk2)
    check("node1 无 HK 用户", f"node1 非BJ={hk1}（应为0）", hk1 == 0)
    check("node2 全是 HK", f"node2 HK={c2['user'].count_documents({'region': {'$ne': 'Beijing'}})}（应={hk2}）",
          c2["user"].count_documents({"region": {"$ne": "Beijing"}}) == hk2)

    print("[article]")
    n_src = src_count("article.dat")
    sci_src = sum(1 for a in map(orjson.loads, open(os.path.join(DATA, "article.dat"), "rb"))
                  if a["category"] == "science")
    a1 = c1["article"].count_documents({})
    a2 = c2["article"].count_documents({})
    sci1 = c1["article"].count_documents({"category": "science"})
    sci2 = c2["article"].count_documents({"category": "science"})
    check("副本一致性", f"science node1={sci1}, node2={sci2}（应相等）", sci1 == sci2)
    check("node1 只有 science", f"node1 总数{a1} == science{sci1}", a1 == sci1)
    check("node2 = science+technology", f"node2 总数{a2}（应=10000）", a2 == n_src)
    check("science 源数一致", f"源 science={sci_src}, 库={sci2}", sci_src == sci2)

    print("[read]")
    n_src = src_count("read.dat")
    r1 = c1["read"].count_documents({})
    r2 = c2["read"].count_documents({})
    check("总数对账", f"源 {n_src} = node1 {r1} + node2 {r2}", n_src == r1 + r2)

    print("[hdfs]")
    if args.full_hdfs:
        entries = hdfs.liststatus(hdfs.HDFS_ROOT) or []
        check("文章目录数", f"{len(entries)}（应=10000）", len(entries) == 10000)
    else:
        arts = list(map(orjson.loads, open(os.path.join(DATA, "article.dat"), "rb")))
        sample = random.sample(arts, 20)
        ok = 0
        for a in sample:
            files = [a["text"]] + [x for x in a["image"].rstrip(",").split(",") if x]
            if a.get("video"):
                files.append(a["video"])
            if all(hdfs.exists(f"{a['hdfsDir']}/{f}") for f in files):
                ok += 1
        check("抽检20篇文章文件", f"{ok}/20 全部存在", ok == 20)

    print("[catalog]")
    cli = MongoClient(catalog.META_URI)[catalog.META_DB]
    n_nodes = cli["nodes"].count_documents({})
    n_frags = cli["fragments"].count_documents({})
    check("meta 已初始化", f"nodes={n_nodes}(应2) fragments={n_frags}(应11)",
          n_nodes == 2 and n_frags == 11)

    n_fail = sum(1 for _, _, ok in results if not ok)
    print(f"\n对账结果: {len(results) - n_fail}/{len(results)} 项通过" + ("" if n_fail == 0 else f"，{n_fail} 项失败 ❌"))
    raise SystemExit(0 if n_fail == 0 else 2)


if __name__ == "__main__":
    main()
