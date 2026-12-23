"""O-c 摘除节点 / O-b 扩容 / O-d 跨数据中心迁移 共用的运维操作：按分配目录搬数据 + 改目录。

原则（对应"一切路由决策走元数据"）：
  - 数据搬哪、目录改成什么，全部由 catalog 推导
  - 多副本片段无需搬数据（副本已在其他节点）
  - rebalance：让物理数据严格对齐目录（清理错位文档）
  - O-d：数据中心 = DBMS 层 + HDFS 层；迁移是"拷贝 + 目录翻转"，
    DC1 数据保留（可秒级回切 restore）
"""

from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode, urlsplit, urlunsplit

import requests
from pymongo import MongoClient
from pymongo.errors import BulkWriteError

from .router import Router

BATCH = 2000
HDFS_WORKERS = int(os.environ.get("DDB_HDFS_WORKERS", "12"))   # 跨栈 HDFS 复制并发度（可调）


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
    """恢复默认分片目录 + 数据回迁（rehome）+ 清理错位（rebalance）。

    顺序至关重要：
      1) 先重写 fragments（目标成员就位）
      2) rehome 回迁数据 —— 此时扩容/DC2 节点仍在注册表里，可作为数据源
      3) 再重写 nodes 注册表（扩容/DC2 节点退出数据面）
      4) rebalance 清理错位
    （若第 2 步在第 3 步之后，扩容节点已不在注册表 -> 找不到持有者 -> 数据悬空丢失）
    O-d 迁移后调用此接口 = 秒级回切：片段指回 DC1（拷贝语义，数据本就保留），
    HDFS 存储位置翻回 dc1，DC2 节点退出注册表。"""
    from .catalog_defaults import DEFAULT_NODES, DEFAULT_FRAGMENTS, DEFAULT_STORES
    r.meta["fragments"].delete_many({})
    r.meta["fragments"].insert_many(
        [{"_id": f"{t}:{i}", "table": t, **f}
         for t, frags in DEFAULT_FRAGMENTS.items() for i, f in enumerate(frags)])
    # HDFS 存储位置复位到 DC1（O-d 迁移把 active 翻到了 dc2）
    r.meta["stores"].delete_many({})
    r.meta["stores"].insert_many([dict(s) for s in DEFAULT_STORES])
    r.invalidate_all()
    recovered = rehome(r)

    r.meta["nodes"].delete_many({})
    r.meta["nodes"].insert_many([{"_id": k, **v} for k, v in DEFAULT_NODES.items()])
    r.invalidate_all()
    cleaned = rebalance(r)
    # 回切后缓存里可能还是 DC2 侧构建的结果（如 join_node_local），清一次重建
    try:
        from redis import Redis
        from . import config as cfg
        Redis.from_url(cfg.REDIS_URL, socket_timeout=2).flushdb()
    except Exception:  # noqa: BLE001
        pass
    return {"restored": True, "recovered": recovered, "cleaned": cleaned.get("removed")}


def _active_nodes(r: Router) -> list[str]:
    return [d["_id"] for d in r.meta["nodes"].find({"role": "active"})]


def _frag_flt(r: Router, table: str, frag: dict) -> dict | None:
    flt = fragment_filter(r, table, frag)
    if table == "beread" and frag.get("filter", {}).get("category"):
        flt = {"aid": {"$in": _aids_of_category(r, frag["filter"]["category"])}}
    return flt


def rehome(r: Router) -> dict:
    """确保每个片段的每个成员节点都持有该片段数据：从任一持有者拷贝到缺失成员。

    在 restore 之后、rebalance 之前调用（rebalance 只删不补）。
    表按依赖顺序处理：read 的过滤靠 user、beread 的过滤靠 article，
    先回迁被依赖的表，aid/uid 集合才算得出来。"""
    TOPO = ["user", "article", "read", "beread", "popular_rank"]
    copied: dict = {}
    for table in [t for t in TOPO if t in {f["table"] for f in r.fragments}]:
        for frag in [f for f in r.fragments if f["table"] == table]:
            flt = _frag_flt(r, table, frag)
            if flt is None:
                continue
            # 持有者探测容错：DC2 栈/扩容节点已关机时跳过（不可作为数据源），
            # 交给其余持有者或留空 —— restore 因此可以在 DC2 下线后执行。
            holders: list[str] = []
            for n in _active_nodes(r):
                try:
                    if r.db(n)[table].count_documents(flt) > 0:
                        holders.append(n)
                except Exception:  # noqa: BLE001
                    continue
            if not holders:
                continue                      # 全网都没有该片段数据（本身为空）
            for member in frag["nodes"]:
                try:
                    if r.db(member)[table].count_documents(flt) > 0:
                        continue
                except Exception:  # noqa: BLE001
                    pass                       # 成员不可达 -> 视为缺失，尝试回迁
                c = _copy(r, table, holders[0], member, flt)
                if c:
                    value = (list(frag["filter"].values())[0] if frag.get("filter")
                             else frag.get("by_user_region"))
                    copied[f"{table}:{value}->{member}"] = c
    return copied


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


def add_node(r: Router, node: str, takes: list[tuple[str, str]]) -> dict:
    """O-b 扩容：新 DBMS 加入集群并接管指定片段。

    takes: [(table, 分片值), ...]，如 [("article","technology"), ("beread","technology")]
    流程：注册节点 -> 拷贝片段数据到新节点 -> 目录更新 -> rebalance 清旧副本。
    """
    from .catalog_defaults import NEW_NODE_PROFILES
    t0 = time.time()
    profile = NEW_NODE_PROFILES.get(node)
    if not profile:
        raise ValueError(f"未知节点档案: {node}（在 catalog_defaults.NEW_NODE_PROFILES 里登记）")

    # 1) 新节点可达性检查（不可达则不注册）
    cli = r._pick_primary(profile["uri_host_candidates"])
    if cli is None:
        raise ValueError(f"新节点 {node} 不可达：请先 docker compose up -d {node}")
    cli.close()

    # 2) 注册进 catalog
    r.meta["nodes"].update_one({"_id": node}, {"$set": dict(profile)}, upsert=True)
    r.invalidate_all()

    # 3) 拷贝片段数据 + 改目录
    moved: dict = {}
    updated: list[dict] = []
    for frag in r.fragments:
        f = dict(frag)
        value = (list(f["filter"].values())[0] if f.get("filter") else f.get("by_user_region"))
        if (f["table"], value) in takes:
            flt = fragment_filter(r, f["table"], f)
            if f["table"] == "beread" and f.get("filter", {}).get("category"):
                flt = {"aid": {"$in": _aids_of_category(r, f["filter"]["category"])}}
            n = 0
            for src in f["nodes"]:
                n += _copy(r, f["table"], src, node, flt)
            moved[f"{f['table']}:{value}"] = n
            f["nodes"] = [node]
        updated.append(f)

    r.meta["fragments"].delete_many({})
    r.meta["fragments"].insert_many([{k: v for k, v in f.items() if k != "_id"} for f in updated])
    r.invalidate_all()

    # 4) rebalance 清掉旧节点上的副本（目录已指向新节点）
    rb = rebalance(r)
    return {"added": node, "took": [f"{t}:{v}" for t, v in takes], "moved": moved,
            "cleaned": rb.get("removed"), "secs": round(time.time() - t0, 1)}


# =====================================================================
# O-d：跨数据中心迁移（Data migration from one data center to others）
# =====================================================================
# 一个"数据中心" = DBMS 层（2 个逻辑节点） + HDFS 层（NN+DN）。
# DC2 由 deploy/docker-compose.dc2.yml 独立成栈（独立网络/端口/卷），
# 迁移全程经宿主机环回跨栈搬运 —— 与真实跨机房迁移同构，只是链路换成了 loopback。
#
# 迁移 = 拷贝 + 目录翻转（transactional 语义）：
#   1. 校验节点映射（当前所有片段的节点都必须在 DC_NODE_MAP 里）
#   2. 探测 DC2 节点可达（不可达直接失败，DC1 继续服务，零影响）
#   3. 逐片段拷贝结构化数据（拓扑保持：science 双副本 -> DC2 仍双副本）
#   4. 拷贝 HDFS 文件树（WebHDFS 流式，LISTSTATUS 遍历 + 并发传输）
#   5. 对账（每个片段 src/dst 文档数一致；HDFS 文件数一致），不一致则中止
#   6. 原子翻转 catalog：fragments 指向 DC2，DC1 节点标记 migrated，
#      stores 翻转 active -> dc2；元数据本身也镜像到 DC2
#   7. 清空 Redis（cache-aside，缓存从 DC2 重建）
# DC1 数据保留（拷贝语义），/admin/restore 可秒级回切。


def _frag_value(frag: dict):
    return list(frag["filter"].values())[0] if frag.get("filter") else frag.get("by_user_region")


def _ensure_dc_indexes(r: Router, node_ids: list[str]) -> None:
    """给 DC2 节点补齐与 DC1 相同的索引（迁移不止搬数据，还有访问路径）。"""
    for n in node_ids:
        db = r.db(n)
        db["user"].create_index("region")
        db["user"].create_index("uid")
        db["article"].create_index("category")
        db["article"].create_index("aid")
        db["read"].create_index([("uid", 1), ("aid", 1)])
        db["read"].create_index("timestamp")
        db["beread"].create_index("aid")
        db["popular_rank"].create_index("temporalGranularity")


# ---- WebHDFS 跨栈搬运（每个工作线程独立 Session，连接复用）----

_tls = threading.local()


def _sess() -> requests.Session:
    if not hasattr(_tls, "s"):
        _tls.s = requests.Session()
    return _tls.s


def _hdfs_url(store: dict, path: str, op: str, extra: dict | None = None) -> str:
    params: dict = {"op": op, "user.name": "root"}
    if extra:
        params.update(extra)
    return f"{store['webhdfs']}{path}?{urlencode(params)}"


def _rewrite_host(url: str, host: str) -> str:
    """WebHDFS 307 重定向的 Location 指向容器名（宿主机解析不了），
    改写为 store 里登记的宿主机环回数据通道。"""
    p = urlsplit(url)
    return urlunsplit((p.scheme, host, p.path, p.query, ""))


def _hdfs_list(store: dict, path: str) -> list[dict] | None:
    try:
        resp = _sess().get(_hdfs_url(store, path, "LISTSTATUS"), timeout=60)
        if resp.status_code != 200:
            return None
        return resp.json()["FileStatuses"]["FileStatus"]
    except Exception:  # noqa: BLE001
        return None


def _hdfs_read(store: dict, path: str, timeout: int = 300) -> bytes | None:
    """OPEN：先打 NameNode，307 后跟到 DataNode（主机名改写为环回端口）。"""
    try:
        s = _sess()
        resp = s.get(_hdfs_url(store, path, "OPEN"), allow_redirects=False, timeout=30)
        if resp.status_code == 200:
            return resp.content
        if resp.status_code != 307:
            return None
        resp = s.get(_rewrite_host(resp.headers["Location"], store["datanode_host"]),
                     timeout=timeout)
        return resp.content if resp.status_code == 200 else None
    except Exception:  # noqa: BLE001
        return None


def _hdfs_mkdirs(store: dict, path: str) -> bool:
    try:
        return _sess().put(_hdfs_url(store, path, "MKDIRS"), timeout=60).status_code == 200
    except Exception:  # noqa: BLE001
        return False


def _hdfs_write(store: dict, path: str, data: bytes) -> bool:
    """CREATE：两段式（NN 307 -> DN 直写，主机名改写为环回端口）。幂等 overwrite。"""
    try:
        s = _sess()
        r1 = s.put(_hdfs_url(store, path, "CREATE", {"overwrite": "true"}),
                   allow_redirects=False, timeout=60)
        if r1.status_code == 201:
            return True
        if r1.status_code != 307:
            return False
        r2 = s.put(_rewrite_host(r1.headers["Location"], store["datanode_host"]),
                   data=data, timeout=300)
        return r2.status_code == 201
    except Exception:  # noqa: BLE001
        return False


def _hdfs_list_retry(store: dict, path: str, attempts: int = 3) -> list[dict] | None:
    """LISTSTATUS 带退避重试：NameNode 偶发慢响应不应让一次长迁移直接失败。"""
    for i in range(attempts):
        r = _hdfs_list(store, path)
        if r is not None:
            return r
        if i + 1 < attempts:
            time.sleep(1.5 * (i + 1))
    return None


def _copy_hdfs_tree(src: dict, dst: dict, root: str = "/ddb") -> dict:
    """把 root 子树从 src 数据中心流式复制到 dst 数据中心。

    遍历与拷贝流水线化：目录遍历串行推进（LISTSTATUS 很轻），
    文件一旦被发现就提交进线程池搬运，不等全树遍历完。任何目录列举
    在重试后仍失败都会让本次迁移失败（不静默漏文件）。"""
    t0 = time.time()
    root_listing = _hdfs_list_retry(src, root)
    if root_listing is None:
        return {"ok": False, "files": 0,
                "error": (f"源 HDFS 不可达或路径不存在: {root}（若 HDFS 本身为空，"
                          f"可用 skip_hdfs=true 跳过非结构化数据迁移）")}

    done = {"files": 0, "bytes": 0}
    fails: list[str] = []
    failed_dirs: list[str] = []
    lock = threading.Lock()

    def _cp_one(path: str, size: int) -> None:
        parent = path.rsplit("/", 1)[0]
        _hdfs_mkdirs(dst, parent)                  # 幂等；目录随文件并行补建
        data = _hdfs_read(src, path)
        if data is None or not _hdfs_write(dst, path, data):
            with lock:
                fails.append(path)
            return
        with lock:
            done["files"] += 1
            done["bytes"] += size

    total_files = 0
    with ThreadPoolExecutor(max_workers=HDFS_WORKERS) as pool:
        futures = []
        stack = [root]
        while stack:
            d = stack.pop()
            entries = _hdfs_list_retry(src, d)
            if entries is None:
                with lock:
                    failed_dirs.append(d)
                continue
            for e in entries:
                p = d.rstrip("/") + "/" + e["pathSuffix"]
                if e.get("type") == "DIRECTORY":
                    stack.append(p)
                else:
                    total_files += 1
                    futures.append(pool.submit(_cp_one, p, int(e.get("length", 0))))
        for f in futures:                          # 等全部搬运完成
            f.result()

    out = {"ok": not fails and not failed_dirs,
           "files": done["files"], "bytes": done["bytes"],
           "secs": round(time.time() - t0, 1), "src_files": total_files}
    if fails:
        out["failed"] = fails[:20]
        out["failed_total"] = len(fails)
    if failed_dirs:
        out["failed_dirs"] = failed_dirs[:20]
        out["failed_dirs_total"] = len(failed_dirs)
    return out


def _mirror_meta(r: Router, dst_node: str) -> dict:
    """元数据也是数据：把 ddb_meta 整库镜像到 DC2 节点（catalog 切换后调用，
    镜像的是 DC2 视角）。全量下线 DC1 时，用 DDB_META_CANDIDATES 环境变量
    把应用锚点指到 DC2 后重启即可继续服务。"""
    from . import config
    from .catalog_defaults import DC2_NODES
    uri = DC2_NODES[dst_node]["uri_host_candidates"][0]
    cli = MongoClient(uri, serverSelectionTimeoutMS=3000)
    try:
        copied: dict = {}
        for coll in ("nodes", "fragments", "stores"):
            docs = list(r.meta[coll].find())
            dst = cli[config.META_DB][coll]
            dst.delete_many({})
            if docs:
                dst.insert_many(docs)
            copied[coll] = len(docs)
        return copied
    finally:
        cli.close()


def migrate_dc(r: Router, target: str = "dc2",
               hdfs_prefix: str | None = None, skip_hdfs: bool = False) -> dict:
    """O-d：跨数据中心迁移（详见模块头注释）。幂等性：重复调用会在
    节点映射校验处报错（片段已指向 DC2，不在 DC_NODE_MAP 里）。"""
    from .catalog_defaults import DC2_NODES, DC_NODE_MAP, DEFAULT_STORES
    from . import config as cfg
    t0 = time.time()

    if target != "dc2":
        raise ValueError(f"未知目标数据中心: {target}（当前支持 dc2）")
    node_map = dict(DC_NODE_MAP)

    # 1) 节点映射校验：所有片段引用的节点都必须有 DC2 去向
    cur_nodes = {n for f in r.fragments for n in f["nodes"]}
    unmapped = cur_nodes - set(node_map)
    if unmapped:
        raise ValueError(f"有片段仍指向未映射节点 {sorted(unmapped)}；"
                         f"请先 POST /admin/restore 复位默认分片再迁移")

    # 2) DC2 节点可达性（不可达则中止，DC1 继续服务）
    for dc2_id in sorted(set(node_map.values())):
        profile = DC2_NODES.get(dc2_id)
        if not profile:
            raise ValueError(f"DC2 节点未登记: {dc2_id}")
        cli = r._pick_primary(profile["uri_host_candidates"])
        if cli is None:
            raise ValueError(
                f"DC2 节点 {dc2_id} 不可达：请先 docker compose -f "
                f"deploy/docker-compose.dc2.yml up -d")
        cli.close()

    # 2b) 注册 DC2 节点档案：拷贝阶段按节点 id 取连接（r.db(dst)），翻转只改片段。
    #     失败时节点留在注册表但没有任何片段引用，不影响 DC1 服务。
    for k, v in DC2_NODES.items():
        r.meta["nodes"].update_one({"_id": k}, {"$set": dict(v)}, upsert=True)

    # 3) 逐片段拷贝（TOPO 顺序：read 的过滤依赖 user，beread 依赖 article）
    TOPO = ["user", "article", "read", "beread", "popular_rank"]
    tables = {f["table"] for f in r.fragments}
    moved: dict = {}
    for table in [t for t in TOPO if t in tables]:
        for frag in [f for f in r.fragments if f["table"] == table]:
            flt = _frag_flt(r, table, frag)
            value = _frag_value(frag)
            for src, dst in zip(frag["nodes"], [node_map[n] for n in frag["nodes"]]):
                n = _copy(r, table, src, dst, flt)
                if n:
                    moved[f"{table}:{value}->{dst}"] = n

    _ensure_dc_indexes(r, sorted(set(node_map.values())))

    # 4) 对账（片段文档数 src vs dst；不一致 -> 中止翻转，DC1 继续服务）
    mismatch: list[str] = []
    for table in [t for t in TOPO if t in tables]:
        for frag in [f for f in r.fragments if f["table"] == table]:
            flt = _frag_flt(r, table, frag)
            value = _frag_value(frag)
            for src, dst in zip(frag["nodes"], [node_map[n] for n in frag["nodes"]]):
                a = r.db(src)[table].count_documents(flt or {})
                b = r.db(dst)[table].count_documents(flt or {})
                if a != b:
                    mismatch.append(f"{table}:{value} {src}={a} {dst}={b}")
    if mismatch:
        raise ValueError(f"对账失败，已中止切换: {mismatch}")

    # 5) HDFS 文件树搬运 + 对账
    hdfs_report: dict = {"skipped": True}
    if not skip_hdfs:
        stores = r.meta["stores"]
        if stores.estimated_document_count() == 0:
            stores.insert_many([dict(s) for s in DEFAULT_STORES])
        src_store = dict(stores.find_one({"active": True}) or DEFAULT_STORES[0])
        dst_doc = stores.find_one({"_id": target}) \
            or next(s for s in DEFAULT_STORES if s["_id"] == target)
        dst_store = dict(dst_doc)
        hdfs_report = _copy_hdfs_tree(src_store, dst_store, hdfs_prefix or "/ddb")
        if not hdfs_report.get("ok"):
            raise ValueError(f"HDFS 迁移失败，已中止切换: {hdfs_report}")

    # 6) 原子翻转 catalog（数据已就位并对账通过，从这里开始 DC2 服务）
    updated: list[dict] = []
    for frag in r.fragments:
        f = dict(frag)
        f["nodes"] = [node_map[n] for n in f["nodes"]]
        updated.append(f)
    coll = r.meta["fragments"]
    coll.delete_many({})
    coll.insert_many([{k: v for k, v in f.items() if k != "_id"} for f in updated])
    for k, v in DC2_NODES.items():
        r.meta["nodes"].update_one({"_id": k}, {"$set": dict(v)}, upsert=True)
    for n in set(node_map):                       # DC1 节点降级为 migrated（数据保留）
        r.meta["nodes"].update_one({"_id": n}, {"$set": {"role": "migrated"}})
    r.meta["stores"].update_many({}, {"$set": {"active": False}})
    r.meta["stores"].update_one({"_id": target}, {"$set": {"active": True}})
    r.invalidate_all()                            # 查询/正文/监控立即跟随新目录

    # 7) 元数据镜像到 DC2 + 清空缓存（cache-aside，从 DC2 重建）
    meta_mirror = _mirror_meta(r, "mongo4a")
    redis_flushed = False
    try:
        from redis import Redis
        Redis.from_url(cfg.REDIS_URL, socket_timeout=2).flushdb()
        redis_flushed = True
    except Exception:  # noqa: BLE001
        pass

    return {"target": target, "node_map": node_map, "moved": moved,
            "verified_fragments": sum(
                len(f["nodes"]) for f in r.fragments),
            "hdfs": hdfs_report, "meta_mirror": meta_mirror,
            "redis_flushed": redis_flushed,
            "secs": round(time.time() - t0, 1)}
