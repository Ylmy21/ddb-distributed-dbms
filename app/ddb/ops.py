"""O-c 摘除节点 / O-b 扩容 共用的运维操作：按分配目录搬数据 + 改目录。

原则（对应"一切路由决策走元数据"）：
  - 数据搬哪、目录改成什么，全部由 catalog 推导
  - 多副本片段无需搬数据（副本已在其他节点）
  - rebalance：让物理数据严格对齐目录（清理错位文档）
"""

from __future__ import annotations

import time

from pymongo import MongoClient
from pymongo.errors import BulkWriteError

from .router import Router

BATCH = 2000


def _region_variants(value: str) -> list[str]:
    """region 的拼写兼容：目录用 HongKong，生成器数据是 'Hong Kong'。"""
    v = [value]
    if "Kong" in value:
        v.append(value.replace("HongKong", "Hong Kong") if "HongKong" in value
                 else value.replace("Hong Kong", "HongKong"))
    return v


def fragment_filter(r: Router, table: str, frag: dict) -> dict | None:
    """把片段规则翻译成 mongo 查询（read/beread 的分片键不在本表，需借助关联表）。"""
    cond = frag.get("filter")
    if cond:
        f = dict(cond)
        if "region" in f:                      # HongKong / "Hong Kong" 双拼写
            f["region"] = {"$in": _region_variants(f["region"])}
        return f
    region = frag.get("by_user_region")
    if region is not None:
        uids = _uids_of_region(r, region)
        return {"uid": {"$in": uids}}
    return None


def _uids_of_region(r: Router, region: str) -> list[str]:
    uids: list[str] = []
    for f in r.fragments:
        if f["table"] == "user" and f.get("filter", {}).get("region", "").replace(" ", "") == region.replace(" ", ""):
            for n in f["nodes"]:
                uids += [d["uid"] for d in r.db(n)["user"].find(
                    {"region": {"$in": _region_variants(f["filter"]["region"])}}, {"uid": 1})]
    return uids


def _aids_of_category(r: Router, category: str) -> list[str]:
    aids: list[str] = []
    for f in r.fragments:
        if f["table"] == "article" and f.get("filter", {}).get("category") == category:
            for n in f["nodes"]:
                aids += [d["aid"] for d in r.db(n)["article"].find({"category": category}, {"aid": 1})]
    return aids


def _copy(r: Router, table: str, src: str, dst: str, flt: dict | None) -> int:
    """按过滤条件把 src 的文档拷到 dst（忽略 _id 冲突）。返回拷贝数。"""
    n = 0
    buf: list[dict] = []
    for doc in r.db(src)[table].find(flt or {}):
        buf.append(doc)
        if len(buf) >= BATCH:
            n += _insert_quiet(r, dst, table, buf)
            buf = []
    if buf:
        n += _insert_quiet(r, dst, table, buf)
    return n


def _insert_quiet(r: Router, node: str, table: str, docs: list[dict]) -> int:
    try:
        r.db(node)[table].insert_many(docs, ordered=False)
        return len(docs)
    except BulkWriteError as e:
        return e.details.get("nInserted", 0)


def drop_node(r: Router, node: str, target: str | None = None) -> dict:
    """摘除节点：数据迁移 + 目录更新。摘除后该节点不再被任何路由引用。"""
    t0 = time.time()
    nodes_meta = {n["_id"]: n for n in r.meta["nodes"].find()}
    if node not in nodes_meta or nodes_meta[node].get("role") != "active":
        raise ValueError(f"节点不存在或非活跃: {node}")
    others = [k for k, v in nodes_meta.items() if v.get("role") == "active" and k != node]
    if not others:
        raise ValueError("只剩一个活跃节点，不能摘")
    dst = target or others[0]

    moved: dict = {}
    updated_frags: list[dict] = []
    for frag in r.fragments:
        f = dict(frag)
        if node not in f["nodes"]:
            updated_frags.append(f)
            continue
        rest = [n for n in f["nodes"] if n != node]
        if not rest:                      # 独占片段 -> 搬数据到 dst
            flt = fragment_filter(r, f["table"], f)
            # beread 的分片键是文章类别，不在表内 -> 翻译成 aid 集合
            if f["table"] == "beread" and f.get("filter", {}).get("category"):
                flt = {"aid": {"$in": _aids_of_category(r, f["filter"]["category"])}}
            moved[f"{f['table']}:{f.get('filter') or f.get('by_user_region')}"] = \
                _copy(r, f["table"], node, dst, flt)
            f["nodes"] = [dst]
        else:                             # 多副本片段 -> 副本已在 rest，直接改目录
            f["nodes"] = rest
        updated_frags.append(f)

    # 目录原子更新：整表重写 fragments，节点标记 dropped
    coll = r.meta["fragments"]
    coll.delete_many({})
    coll.insert_many([{k: v for k, v in f.items() if k != "_id"} for f in updated_frags])
    r.meta["nodes"].update_one({"_id": node}, {"$set": {"role": "dropped"}})
    r.invalidate_all()                    # 立刻生效，不等 10s 缓存

    return {"dropped": node, "data_moved_to": dst, "moved": moved,
            "secs": round(time.time() - t0, 1)}


def restore_catalog(r: Router) -> dict:
    """恢复默认分片目录（演示后复位），随后应调 rebalance 清理错位数据。"""
    from .catalog_defaults import DEFAULT_NODES, DEFAULT_FRAGMENTS
    r.meta["nodes"].delete_many({})
    r.meta["nodes"].insert_many([{"_id": k, **v} for k, v in DEFAULT_NODES.items()])
    r.meta["fragments"].delete_many({})
    r.meta["fragments"].insert_many(
        [{"_id": f"{t}:{i}", "table": t, **f}
         for t, frags in DEFAULT_FRAGMENTS.items() for i, f in enumerate(frags)])
    r.invalidate_all()
    return {"restored": True}


def rebalance(r: Router) -> dict:
    """按目录清理错位数据：删掉各节点上不属于它的片段文档。"""
    t0 = time.time()
    removed: dict = {}
    tables = {f["table"] for f in r.fragments}
    for table in tables:
        for frag in [f for f in r.fragments if f["table"] == table]:
            flt = fragment_filter(r, table, frag)
            if table == "beread" and frag.get("filter", {}).get("category"):
                flt = {"aid": {"$in": _aids_of_category(r, frag["filter"]["category"])}}
            if flt is None:
                continue
            for node in {n for f in r.fragments if f["table"] == table for n in f["nodes"]} - set(frag["nodes"]):
                n = r.db(node)[table].delete_many(flt).deleted_count
                if n:
                    removed[f"{table}@{node}"] = removed.get(f"{table}@{node}", 0) + n
    return {"removed": removed, "secs": round(time.time() - t0, 1)}
