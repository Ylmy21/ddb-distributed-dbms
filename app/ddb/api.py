"""REST API：分片查询 / 分布式 join / 路由写入 / Redis 缓存。

对应作业要求：
  3) 查询 users/articles/users' read tables（带/不带条件，含 User⋈Read⋈Article join）
  2) 高效执行 insert/update/queries

路由原则：带分片键的查询只打目标节点；不带键 fan-out 全部节点再合并去重
（science 文章在两节点都有副本，fan-out 结果必须按 _id 去重）。
"""

from __future__ import annotations

import json
import uuid

import requests
from pymongo.errors import DuplicateKeyError
from fastapi import APIRouter, HTTPException, Query
from redis import Redis

from . import config
from .router import failover_retry, get_router

router = APIRouter()
r = get_router()
cache = Redis.from_url(config.REDIS_URL, socket_timeout=1.5, decode_responses=True)


# ---------- 工具 ----------

def cached_call(key: str, ttl: int, fn):
    """cache-aside：命中返回 {data, cache:hit}；未命中执行 fn 并回填。
    fn 抛异常（如 404）则直接向上抛、不缓存。Redis 故障不影响正确性。"""
    try:
        hit = cache.get(key)
        if hit is not None:
            return {"data": json.loads(hit), "cache": "hit"}
    except Exception:  # noqa: BLE001
        pass
    data = fn()
    try:
        cache.setex(key, ttl, json.dumps(data, ensure_ascii=False, default=str))
    except Exception:  # noqa: BLE001
        pass
    return {"data": data, "cache": "miss"}


def _fanout(table: str, flt: dict, limit: int, sort_by_ts: bool = True) -> list[dict]:
    """多节点并行查询 + 按 _id 去重合并（副本场景）。"""
    out: dict = {}
    for node in r.scan_nodes(table):
        cur = r.db(node)[table].find(flt).limit(limit)
        for doc in cur:
            doc.pop("_id", None)
            out.setdefault(doc["id"], doc)  # 先到先得，副本内容一致
    docs = list(out.values())
    if sort_by_ts:
        docs.sort(key=lambda d: int(d.get("timestamp", 0)), reverse=True)
    return docs[:limit]


def _nodes_for_value(table: str, value: str) -> list[str]:
    """按分片键的值找目标节点（含别名归一化）。
    fragment 的条件可能是 dict（filter）或 str（by_user_region），统一处理。"""
    from .router import _norm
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


# ---------- users ----------

@router.get("/users")
@failover_retry
def query_users(region: str | None = None, dept: str | None = None,
                limit: int = Query(20, le=1000)):
    flt: dict = {}
    if region:
        flt["region"] = region
    if dept:
        flt["dept"] = dept
    if region:  # 带分片键：只打目标节点
        nodes = _nodes_for_value("user", region)
        docs = []
        for n in nodes:
            for doc in r.db(n)["user"].find(flt).limit(limit):
                doc.pop("_id", None)
                docs.append(doc)
    else:       # 不带分片键：fan-out
        docs = _fanout("user", flt, limit)
    return {"count": len(docs), "nodes": r.scan_nodes("user"), "data": docs}


@router.get("/users/{uid}")
def get_user(uid: str):
    for n in r.scan_nodes("user"):
        doc = r.db(n)["user"].find_one({"uid": uid}, {"_id": 0})
        if doc:
            return {"node": n, "data": doc}
    raise HTTPException(404, f"user {uid} not found")


@router.post("/users", status_code=201)
@failover_retry
def insert_user(body: dict):
    if body.get("region") not in ("Beijing", "Hong Kong"):
        raise HTTPException(400, "region 必须是 Beijing 或 Hong Kong")
    uid = body.get("uid") or str(uuid.uuid4())[:8]
    doc = {**body, "id": body.get("id", f"u{uid}"), "uid": uid}
    doc["_id"] = doc["id"]
    nodes = r.route_insert("user", doc)      # User 无副本，单节点
    for n in nodes:
        try:
            r.db(n)["user"].insert_one(doc)
        except DuplicateKeyError:
            raise HTTPException(409, f"id/uid 已存在: {doc['id']}")
    return {"inserted": 1, "uid": uid, "nodes": nodes}


USER_UPDATABLE = {"name", "gender", "email", "phone", "dept", "grade",
                  "language", "role", "preferTags", "obtainedCredits"}


@router.put("/users/{uid}")
def update_user(uid: str, body: dict):
    # 分片键不可改（fuzz 抓出的 B2：改 region 而不搬数据 = 数据错位）
    if "region" in body or "uid" in body or "id" in body:
        raise HTTPException(400, "region/uid/id 是分片键，不允许修改（迁移请走 /admin 接口）")
    bad = set(body) - USER_UPDATABLE
    if bad:
        raise HTTPException(400, f"未知字段: {sorted(bad)}")
    for n in r.scan_nodes("user"):
        res = r.db(n)["user"].update_one({"uid": uid}, {"$set": body})
        if res.matched_count:
            return {"updated": res.modified_count, "node": n}
    raise HTTPException(404, f"user {uid} not found")


# ---------- articles ----------

@router.get("/articles")
@failover_retry
def query_articles(category: str | None = None, language: str | None = None,
                   limit: int = Query(20, le=1000)):
    flt: dict = {}
    if category:
        flt["category"] = category
    if language:
        flt["language"] = language
    docs = _fanout("article", flt, limit)    # 副本去重在 _fanout 内处理
    return {"count": len(docs), "nodes": r.scan_nodes("article"), "data": docs}


def _fetch_article(aid: str) -> dict:
    for n in r.scan_nodes("article"):
        doc = r.db(n)["article"].find_one({"aid": aid}, {"_id": 0})
        if doc:
            return doc
    raise HTTPException(404, f"article {aid} not found")


@router.get("/articles/{aid}")
@failover_retry
def get_article(aid: str):
    return cached_call(f"article:{aid}", 300, lambda: _fetch_article(aid))


@router.get("/articles/{aid}/text")
@failover_retry
def get_article_text(aid: str):
    for n in r.scan_nodes("article"):
        doc = r.db(n)["article"].find_one({"aid": aid}, {"_id": 0, "hdfsDir": 1, "text": 1})
        if doc:
            # 存储位置走 catalog（O-d 迁移后自动指向 DC2 的 NameNode/DataNode）
            store = r.hdfs_store
            url = f"{store['webhdfs']}{doc['hdfsDir']}/{doc['text']}?op=OPEN&user.name=root"
            # WebHDFS OPEN 会 307 到 datanode:50075（容器名，宿主机解析不了）
            # -> 手动跟随并把主机名改写为该数据中心的环回数据通道
            resp = requests.get(url, allow_redirects=False, timeout=30)
            if resp.status_code in (301, 302, 307):
                from urllib.parse import urlsplit, urlunsplit
                parts = urlsplit(resp.headers["Location"])
                resp = requests.get(urlunsplit((parts.scheme, store["datanode_host"],
                                                parts.path, parts.query, "")), timeout=60)
            if resp.status_code != 200:
                raise HTTPException(502, f"HDFS 读取失败: {resp.status_code}")
            return {"aid": aid, "filename": doc["text"], "text": resp.text}


@router.post("/articles", status_code=201)
def insert_article(body: dict):
    if body.get("category") not in ("science", "technology"):
        raise HTTPException(400, "category 必须是 science 或 technology")
    aid = body.get("aid") or str(uuid.uuid4())[:8]
    doc = {**body, "id": body.get("id", f"a{aid}"), "aid": aid,
           "timestamp": body.get("timestamp", "0")}
    doc["_id"] = doc["id"]
    nodes = r.route_insert("article", doc)   # science -> 双节点副本
    # 先在所有 article 节点查重（另一类别片段里可能已有同 aid/id），
    # 否则双写时第二个节点撞唯一键会留下"只写了一半"的副本（fuzz 抓出的 B4）
    clash = [n for n in r.scan_nodes("article")
             if r.db(n)["article"].find_one({"$or": [{"_id": doc["id"]}, {"aid": aid}]})]
    if clash:
        raise HTTPException(409, f"id/aid 已存在: {doc['id']}（节点 {','.join(clash)}）")
    written: list[str] = []
    for n in nodes:
        try:
            r.db(n)["article"].insert_one(doc)
            written.append(n)
        except DuplicateKeyError:
            for w in written:                     # 撤销已写入的副本，避免半写
                r.db(w)["article"].delete_one({"_id": doc["_id"]})
            raise HTTPException(409, f"id/aid 已存在: {doc['id']}")
    return {"inserted": 1, "aid": aid, "nodes": nodes,
            "replica": len(nodes) > 1}


# ---------- reads ----------

@router.get("/reads")
@failover_retry
def query_reads(uid: str | None = None, aid: str | None = None,
                limit: int = Query(50, le=2000)):
    if uid:
        # 分片键路由：uid -> user 所在 region -> read 所在节点（与 User 同置，免 fan-out）
        user = None
        for n in r.scan_nodes("user"):
            user = r.db(n)["user"].find_one({"uid": uid})
            if user:
                break
        if not user:
            raise HTTPException(404, f"user {uid} not found")
        nodes = _nodes_for_value("read", user["region"])
        flt = {"uid": uid}
    elif aid:
        nodes = r.scan_nodes("read")
        flt = {"aid": aid}
    else:
        nodes = r.scan_nodes("read")
        flt = {}
    docs = []
    for n in nodes:
        for doc in r.db(n)["read"].find(flt).sort("timestamp", -1).limit(limit):
            doc.pop("_id", None)
            docs.append(doc)
    docs.sort(key=lambda d: int(d.get("timestamp", 0)), reverse=True)
    return {"count": len(docs), "nodes": nodes, "data": docs[:limit]}


@router.post("/reads", status_code=201)
def insert_read(body: dict):
    uid, aid = body.get("uid"), body.get("aid")
    if not uid or not aid:
        raise HTTPException(400, "uid/aid 必填")
    user = None
    for n in r.scan_nodes("user"):
        user = r.db(n)["user"].find_one({"uid": uid})
        if user:
            break
    if not user:
        raise HTTPException(404, f"user {uid} not found")
    doc = {"id": body.get("id", f"r{uuid.uuid4().hex[:10]}"),
           "timestamp": body.get("timestamp", "0"), **body}
    doc["_id"] = doc["id"]
    nodes = _nodes_for_value("read", user["region"])   # 与 User 同片
    for n in nodes:
        r.db(n)["read"].insert_one(doc)
    return {"inserted": 1, "nodes": nodes, "region": user["region"]}


# ---------- 分布式 join：User ⋈ Read ⋈ Article ----------

@router.get("/userreads/{uid}")
@failover_retry
def user_reads(uid: str, limit: int = Query(20, le=200)):
    return cached_call(f"userreads:{uid}:{limit}", 120,
                       lambda: _user_reads_join(uid, limit))


def _user_reads_join(uid: str, limit: int) -> dict:
    # Step1: 定位 User（也就定位了 Read：两者同片，join 前两步是节点本地操作）
    user, unode = None, None
    for n in r.scan_nodes("user"):
        user = r.db(n)["user"].find_one({"uid": uid}, {"_id": 0})
        if user:
            unode = n
            break
    if not user:
        raise HTTPException(404, f"user {uid} not found")

    # Step2: 该用户阅读记录（与 User 同节点，本地查询）
    reads = list(r.db(unode)["read"].find({"uid": uid}, {"_id": 0})
                 .sort("timestamp", -1).limit(limit))

    # Step3: 批量取 Article（文章按 category 分片，可能跨节点 -> fan-out $in 查询）
    aids = list({x["aid"] for x in reads})
    articles: dict = {}
    if aids:
        for n in r.scan_nodes("article"):
            for doc in r.db(n)["article"].find({"aid": {"$in": aids}},
                                               {"_id": 0, "aid": 1, "title": 1,
                                                "category": 1, "language": 1, "timestamp": 1}):
                articles.setdefault(doc["aid"], doc)

    # Step4: 拼装 join 结果
    joined = [{**x, "article": articles.get(x["aid"])} for x in reads]
    return {"user": user, "join_node_local": unode,
            "read_count": len(joined), "reads": joined}


# ---------- M4：Be-Read / Popular-Rank ----------

@router.post("/admin/populate-beread")
@failover_retry
def admin_populate_beread():
    """聚合 Read 填充 Be-Read（作业要求 4）。幂等，重跑清空重建。"""
    from .pipeline import populate_beread
    return populate_beread(r)


@router.post("/admin/compute-ranks")
@failover_retry
def admin_compute_ranks():
    """计算日/周/月 Top-5 热门榜。幂等，重跑清空重建。"""
    from .pipeline import compute_ranks
    return compute_ranks(r)


# ---------- O-c：摘除节点 / 恢复 / 重平衡 ----------

@router.post("/admin/drop-node")
@failover_retry
def admin_drop_node(node: str, target: str | None = None):
    """摘除一个 DBMS：独占片段数据迁走，多副本片段改目录；随后路由自动跟随。"""
    from .ops import drop_node
    try:
        return drop_node(r, node, target)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/admin/restore")
def admin_restore():
    """恢复默认分片目录（配合 /admin/rebalance 清理错位数据）。"""
    from .ops import restore_catalog
    return restore_catalog(r)


@router.post("/admin/rebalance")
@failover_retry
def admin_rebalance():
    """按目录清理各节点上不属于它的片段文档。"""
    from .ops import rebalance
    return rebalance(r)


# ---------- O-b：扩容 ----------

@router.post("/admin/add-node")
@failover_retry
def admin_add_node(node: str, take: list[str] = Query(...)):
    """新 DBMS 加入并接管指定片段。take 格式: table:value，可多个，
    如 /admin/add-node?node=mongo3a&take=article:technology&take=beread:technology"""
    from .ops import add_node
    takes = []
    for t in take:
        table, _, value = t.partition(":")
        if not value:
            raise HTTPException(400, f"take 格式应为 table:value，收到 {t}")
        takes.append((table, value))
    try:
        return add_node(r, node, takes)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------- O-d：跨数据中心迁移 ----------

@router.post("/admin/migrate-dc")
@failover_retry
def admin_migrate_dc(target: str = "dc2", hdfs_prefix: str | None = None,
                     skip_hdfs: bool = False):
    """O-d：把数据中心整体迁到 DC2（结构化片段 + HDFS 文件树 + 目录翻转）。

    前置：docker compose -f deploy/docker-compose.dc2.yml up -d
    拷贝语义：DC1 数据保留，POST /admin/restore 秒级回切。
    skip_hdfs=true：只迁结构化数据（HDFS 为空/演示快速路径时用）。
    hdfs_prefix：只搬指定子树（如 /ddb/articles/article1）。"""
    from .ops import migrate_dc
    try:
        return migrate_dc(r, target, hdfs_prefix=hdfs_prefix, skip_hdfs=skip_hdfs)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/admin/stores")
def admin_stores():
    """当前 HDFS 存储位置（数据中心视角；迁移后 active 翻转）。"""
    return {"stores": [dict(s) for s in r.meta["stores"].find()],
            "active": r.hdfs_store}


@router.get("/popular/{granularity}")
def popular(granularity: str, period: str | None = None):
    """Top-5 热门文章 + 详情（作业要求 5：Be-Read ⋈ Article，含正文/图/视频位置）。"""
    if granularity not in ("daily", "weekly", "monthly"):
        raise HTTPException(400, "granularity 必须是 daily/weekly/monthly")
    return cached_call(f"popular:{granularity}:{period}", 60,
                       lambda: _popular_impl(granularity, period))


@failover_retry
def _popular_impl(granularity: str, period: str | None) -> dict:
    from .pipeline import _nodes_for_gran
    nodes = _nodes_for_gran(r, granularity)
    coll = r.db(nodes[0])["popular_rank"]
    # 只看本粒度（mongo2a 上 weekly/monthly 共存，不过滤会串台）
    recent = list(coll.find({"temporalGranularity": granularity}, {"_id": 0})
                  .sort("_id", -1).limit(12))
    periods = [x["id"].replace(f"rank-{granularity}-", "") for x in recent]
    if not periods:
        raise HTTPException(404, "还没有榜单数据，先 POST /admin/compute-ranks")
    sel = period if period in periods else periods[0]
    rank = next(x for x in recent if x["id"] == f"rank-{granularity}-{sel}")

    aids = rank["articleAidList"]
    arts: dict = {}
    for n in r.scan_nodes("article"):
        for doc in r.db(n)["article"].find(
                {"aid": {"$in": aids}},
                {"_id": 0, "aid": 1, "title": 1, "category": 1, "language": 1,
                 "hdfsDir": 1, "image": 1, "video": 1}):
            arts.setdefault(doc["aid"], doc)

    readnums: dict = {}
    for n in r.scan_nodes("beread"):
        for doc in r.db(n)["beread"].find({"aid": {"$in": aids}}, {"aid": 1, "readNum": 1}):
            readnums.setdefault(doc["aid"], doc["readNum"])

    items = []
    for i, aid in enumerate(aids, 1):
        a = arts.get(aid, {})
        items.append({
            "rank": i, "aid": aid, "title": a.get("title"),
            "category": a.get("category"), "language": a.get("language"),
            "readNum": rank.get("readNumList", [None] * len(aids))[i - 1],  # 本期阅读数（排名依据）
            "totalReadNum": readnums.get(aid),                               # 全量阅读数（Be-Read）
            "hasVideo": bool(a.get("video")),
            "images": len([x for x in (a.get("image") or "").rstrip(",").split(",") if x]),
            "hdfsDir": a.get("hdfsDir"),
        })
    return {"granularity": granularity, "period": sel, "periods": periods,
            "items": items}


# ---------- 统计（KPI 瓦片 / 监控预览）----------

@router.get("/stats")
@failover_retry
def stats():
    """各节点各集合的文档量与数据位置（作业要求 6 的数据面）。"""
    out = {"nodes": [], "totals": {}}
    totals: dict = {}
    for node in sorted({n for t in ("user", "article", "read", "beread", "popular_rank")
                        for n in r.scan_nodes(t)}):
        info = r.node_info(node)
        entry = {"node": node, "label": info["label"], "collections": {}}
        for coll in ("user", "article", "read", "beread", "popular_rank"):
            cnt = r.db(node)[coll].estimated_document_count()
            if cnt:
                entry["collections"][coll] = cnt
                totals[coll] = totals.get(coll, 0) + cnt
        out["nodes"].append(entry)
    out["totals"] = totals
    return out
