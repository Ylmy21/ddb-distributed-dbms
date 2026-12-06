"""分片路由器：查询/写入的路径决策都走 ddb_meta 分配目录。

不写死任何节点 —— 扩容(O-b)/摘除(O-c)/迁移(O-d)时只改 catalog，
本模块代码零改动。这就是"一切路由决策走元数据"的落点。

O-a 热备：每个逻辑节点持有一组候选连接串（主+备副本集成员），
client() 探测 hello() 选当前 PRIMARY；主宕机后 invalidate 重选
（应用层 failover，配合端点上的 @failover_retry 单次重试）。
"""

from __future__ import annotations

import time
from functools import lru_cache, wraps

from pymongo import MongoClient
from pymongo.errors import AutoReconnect, ServerSelectionTimeoutError

from . import config


def failover_retry(fn):
    """端点装饰器：连接类失败时失效缓存并重试一次（O-a 演示的关键一跳）。"""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (AutoReconnect, ServerSelectionTimeoutError):
            get_router().invalidate_all()
            return fn(*args, **kwargs)
    return wrapper


class Router:
    def __init__(self) -> None:
        self._nodes: dict[str, MongoClient] = {}
        self._frags: list[dict] = []
        self._frags_ts: float = 0.0
        self._store: dict = {}
        self._store_ts: float = 0.0
        self._meta_client: MongoClient | None = None

    # ---- catalog（10s 缓存；读取失败沿用旧缓存，O-a 宕机期间不雪崩）----
    @property
    def meta(self):
        # ddb_meta 随 DBMS1 副本集复制：主宕后自动出现在备节点。
        # 注意这里绝不能调 self.client()（会经 node_info -> meta 无限递归）。
        if self._meta_client is None:
            self._meta_client = self._pick_primary(config.META_CANDIDATES) or MongoClient(
                config.META_CANDIDATES[0], serverSelectionTimeoutMS=3000)
        return self._meta_client[config.META_DB]

    @property
    def fragments(self) -> list[dict]:
        try:
            if time.time() - self._frags_ts > 10:
                self._frags = list(self.meta["fragments"].find({}, {"_id": 0}))
                self._frags_ts = time.time()
        except Exception:  # noqa: BLE001  catalog 暂不可达 -> 用上次缓存
            pass
        return self._frags

    @property
    def hdfs_store(self) -> dict:
        """当前活跃的 HDFS 存储位置（数据中心维度，10s 缓存）。

        O-d 迁移后 active 翻转到 dc2，正文读取/监控随之走 DC2 的
        NameNode/DataNode，应用代码零改动。首次访问时把默认 stores
        播种进 catalog；catalog 不可达时回退 DC1 默认值（行为与
        迁移前完全一致）。
        """
        try:
            if time.time() - self._store_ts > 10:
                coll = self.meta["stores"]
                if coll.estimated_document_count() == 0:
                    from .catalog_defaults import DEFAULT_STORES
                    coll.insert_many([dict(s) for s in DEFAULT_STORES])
                st = coll.find_one({"active": True}) or coll.find_one({})
                if st:
                    self._store = dict(st)
                    self._store_ts = time.time()
        except Exception:  # noqa: BLE001
            pass
        if not self._store:
            from .catalog_defaults import DEFAULT_STORES
            return dict(DEFAULT_STORES[0])
        return self._store

    def node_info(self, node_id: str) -> dict:
        try:
            return self.meta["nodes"].find_one({"_id": node_id})
        except Exception:  # noqa: BLE001
            self._meta_client = None   # 触发下轮重选候选
            return {}

    # ---- 连接与 failover ----
    def client(self, node_id: str) -> MongoClient:
        """当前主节点的连接；无缓存时按候选列表探测 hello() 选 PRIMARY。"""
        if node_id not in self._nodes:
            info = self.node_info(node_id)
            cands = info.get("uri_host_candidates") or [info.get("uri_host", config.MONGO1_URI)]
            self._nodes[node_id] = self._pick_primary(cands) or MongoClient(
                cands[0], serverSelectionTimeoutMS=3000)
        return self._nodes[node_id]

    @staticmethod
    def _pick_primary(cands: list[str]) -> MongoClient | None:
        for uri in cands:
            try:
                cli = MongoClient(uri, serverSelectionTimeoutMS=1500,
                                  connectTimeoutMS=2000, socketTimeoutMS=3000)
                hello = cli.admin.command("hello")
                if hello.get("isWritablePrimary"):
                    return cli
                cli.close()
            except Exception:  # noqa: BLE001
                continue
        return None

    def invalidate(self, node_id: str | None = None) -> None:
        if node_id:
            self._nodes.pop(node_id, None)
        else:
            self._nodes.clear()

    def invalidate_all(self) -> None:
        self._nodes.clear()
        self._meta_client = None
        self._frags_ts = 0.0
        self._store_ts = 0.0

    # ---- 路由决策 ----
    def route_insert(self, table: str, doc: dict) -> list[str]:
        """写入路由：返回应写入的节点列表（多节点=副本）。
        分片键比较用 _norm（兼容 'HongKong'/'Hong Kong' 拼写差异——fuzz 抓出的 B3）。"""
        frags = [f for f in self.fragments if f["table"] == table]
        for f in frags:
            cond = f.get("filter")
            if cond and all(_norm(str(doc.get(k, ""))) == _norm(str(v)) for k, v in cond.items()):
                return f["nodes"]
        raise ValueError(f"{table} 无法路由: {doc}")

    def scan_nodes(self, table: str) -> list[str]:
        """无条件查询：该表涉及的全部节点。"""
        return sorted({n for f in self.fragments if f["table"] == table for n in f["nodes"]})

    def db(self, node_id: str):
        return self.client(node_id)[config.DB_NAME]


def _norm(v: str) -> str:
    return str(v).replace(" ", "").lower()


@lru_cache(maxsize=1)
def get_router() -> Router:
    return Router()
