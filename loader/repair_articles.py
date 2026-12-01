"""一次性修复：从 article.dat 重载指定 category 的文章元数据（不重传 HDFS 文件）。

用途：restore 复位若发生在数据未回迁时（如 DBMS3 直接被删），用源数据补齐。
用法（loader 容器内）: python repair_articles.py [category ...]，默认全部重载。
"""
import os
import sys

import orjson

import catalog

DATA = os.environ.get("DATA_DIR", "/data")
HDFS_ROOT = "/ddb/articles"

cats = set(sys.argv[1:]) or None
buf: dict = {}
n = 0
with open(os.path.join(DATA, "article.dat"), "rb") as f:
    for line in f:
        a = orjson.loads(line)
        if cats and a["category"] not in cats:
            continue
        a["_id"] = a["id"]
        a["hdfsDir"] = f"{HDFS_ROOT}/article{a['aid']}"
        for node in catalog.nodes_for_article(a["category"]):
            buf.setdefault(node, []).append(dict(a))
        n += 1

from pymongo import errors  # noqa: E402

for node, docs in buf.items():
    uri = catalog.NODES[node]["uri"]
    from pymongo import MongoClient
    coll = MongoClient(uri)["ddb"]["article"]
    try:
        coll.insert_many(docs, ordered=False)
    except errors.BulkWriteError as e:
        print(f"{node}: inserted {e.details.get('nInserted', 0)} (dups skipped), total {len(docs)}")
    else:
        print(f"{node}: inserted {len(docs)}")

print(f"repair done: {n} articles from source")
