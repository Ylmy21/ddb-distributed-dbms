"""M4 计算管道：从 Read 表填充 Be-Read，并计算日/周/月 Top-5 热门榜。

全部聚合用 MongoDB aggregation pipeline 下推到各节点执行（百万级 Read
在节点本地分组，应用层只合并少量分组结果）——这是"高效执行"的要点。

Be-Read: 按 aid 全表聚合 readNum / uidList / comment / agree / share
Popular-Rank: 按 (granularity, period, aid) 聚合，取每期 Top-5 写入
"""

from __future__ import annotations

import time

from .router import Router

# 时间分桶的 $dateToString 格式（字典序 = 时间序，便于取最新一期）
FMT = {
    "daily": "%Y-%m-%d",
    "weekly": "%G-W%V",
    "monthly": "%Y-%m",
}


def _fanout_aggregate(r: Router, pipeline: list[dict]) -> list[dict]:
    """在 read 表所在的所有节点上执行 pipeline，返回合并后的分组结果。"""
    merged: dict = {}
    for node in r.scan_nodes("read"):
        for doc in r.db(node)["read"].aggregate(pipeline, allowDiskUse=True):
            key = doc.pop("_key")
            if key not in merged:
                merged[key] = doc
                continue
            cur = merged[key]
            for k, v in doc.items():
                if k == "maxTs":                       # 时间戳跨节点取最大，不能求和
                    cur[k] = max(cur.get(k, 0), v)
                elif isinstance(v, int):
                    cur[k] = cur.get(k, 0) + v
                elif isinstance(v, list):
                    cur[k] = sorted(set(cur.get(k, [])) | set(v))
                elif isinstance(v, str) and v.isdigit() and cur.get(k, "0").isdigit():
                    cur[k] = str(max(int(cur.get(k, "0")), int(v)))
    return [{"_key": k, **v} for k, v in merged.items()]


def _aid_category(r: Router) -> dict:
    """aid -> category（article 在 node2 上是全集）。"""
    out: dict = {}
    for node in r.scan_nodes("article"):
        for doc in r.db(node)["article"].find({}, {"aid": 1, "category": 1}):
            out.setdefault(doc["aid"], doc["category"])
    return out


def populate_beread(r: Router) -> dict:
    """聚合 Read 填充 Be-Read 表（重跑前先清空，幂等）。"""
    t0 = time.time()
    for node in r.scan_nodes("beread"):
        r.db(node)["beread"].drop()

    pipeline = [
        {"$group": {
            "_id": "$aid",
            "readNum": {"$sum": 1},
            "readUidList": {"$addToSet": "$uid"},
            "commentNum": {"$sum": {"$cond": [{"$eq": ["$commentOrNot", "1"]}, 1, 0]}},
            "commentUidList": {"$addToSet": {"$cond": [{"$eq": ["$commentOrNot", "1"]}, "$uid", None]}},
            "agreeNum": {"$sum": {"$cond": [{"$eq": ["$agreeOrNot", "1"]}, 1, 0]}},
            "agreeUidList": {"$addToSet": {"$cond": [{"$eq": ["$agreeOrNot", "1"]}, "$uid", None]}},
            "shareNum": {"$sum": {"$cond": [{"$eq": ["$shareOrNot", "1"]}, 1, 0]}},
            "shareUidList": {"$addToSet": {"$cond": [{"$eq": ["$shareOrNot", "1"]}, "$uid", None]}},
            "maxTs": {"$max": {"$toLong": "$timestamp"}},
        }},
        {"$project": {   # 去掉 uidList 里混入的 None；_key 供 fan-out 合并
            "_key": {"$concat": ["beread:", "$_id"]},
            "aid": "$_id", "readNum": 1, "readUidList": 1,
            "commentNum": 1, "commentUidList": {"$setDifference": ["$commentUidList", [None]]},
            "agreeNum": 1, "agreeUidList": {"$setDifference": ["$agreeUidList", [None]]},
            "shareNum": 1, "shareUidList": {"$setDifference": ["$shareUidList", [None]]},
            "maxTs": 1,
        }},
    ]
    rows = _fanout_aggregate(r, pipeline)

    cat = _aid_category(r)
    per_node: dict = {}
    for row in rows:
        aid = row["aid"]
        doc = {
            "_id": f"br_{aid}",
            "id": f"br_{aid}",
            "timestamp": str(row["maxTs"]),
            "aid": aid,
            "readNum": row["readNum"],
            "readUidList": row["readUidList"],
            "commentNum": row["commentNum"],
            "commentUidList": row["commentUidList"],
            "agreeNum": row["agreeNum"],
            "agreeUidList": row["agreeUidList"],
            "shareNum": row["shareNum"],
            "shareUidList": row["shareUidList"],
        }
        category = cat.get(aid)
        if category is None:          # 引用了不存在文章（防御）
            continue
        for node in _nodes_for(r, "beread", category):
            r.db(node)["beread"].insert_one(doc)
            per_node[node] = per_node.get(node, 0) + 1

    return {"secs": round(time.time() - t0, 1), "articles": len(rows), "per_node": per_node}


def compute_ranks(r: Router) -> dict:
    """按日/周/月聚合阅读数，取每期 Top-5 写入 popular_rank（重跑清空）。"""
    t0 = time.time()
    result = {}
    for gran, fmt in FMT.items():
        for node in r.scan_nodes("popular_rank"):
            if node in _nodes_for_gran(r, gran):
                # 注意：weekly/monthly 共用 mongo2a，只能删本粒度的文档，不能 drop 整表
                r.db(node)["popular_rank"].delete_many({"temporalGranularity": gran})

        pipeline = [
            {"$group": {
                "_id": {
                    "aid": "$aid",
                    "period": {"$dateToString": {"format": fmt, "date": {"$toDate": {"$toLong": "$timestamp"}}}},
                },
                "readNum": {"$sum": 1},
                "maxTs": {"$max": {"$toLong": "$timestamp"}},
            }},
            {"$project": {
                "_key": {"$concat": [fmt.split("%")[0], "$_id.period", ":", "$_id.aid"]},
                "aid": "$_id.aid", "period": "$_id.period",
                "readNum": 1, "maxTs": 1,
            }},
        ]
        rows = _fanout_aggregate(r, pipeline)

        by_period: dict = {}
        for row in rows:
            by_period.setdefault(row["period"], []).append(row)

        nodes = _nodes_for_gran(r, gran)
        n_docs = 0
        for period, arts in by_period.items():
            top5 = sorted(arts, key=lambda x: -x["readNum"])[:5]
            max_ts = max(int(x["maxTs"]) for x in top5)
            r.db(nodes[0])["popular_rank"].insert_one({
                "_id": f"rank:{gran}:{period}",
                "id": f"rank-{gran}-{period}",
                "timestamp": str(max_ts),
                "temporalGranularity": gran,
                "articleAidList": [x["aid"] for x in top5],
                "readNumList": [x["readNum"] for x in top5],
            })
            n_docs += 1
        result[gran] = n_docs

    return {"secs": round(time.time() - t0, 1), "periods": result}


# ---- catalog 辅助（与 api.py 保持同一套归一化逻辑）----

def _norm(v: str) -> str:
    return str(v).replace(" ", "").lower()


def _nodes_for(r: Router, table: str, value: str) -> list[str]:
    for f in r.fragments:
        if f["table"] != table:
            continue
        cond = f.get("filter") or f.get("by_user_region")
        if not cond:
            continue
        val = list(cond.values())[0] if isinstance(cond, dict) else cond
        if _norm(val) == _norm(value):
            return f["nodes"]
    return []


def _nodes_for_gran(r: Router, gran: str) -> list[str]:
    return _nodes_for(r, "popular_rank", gran)
