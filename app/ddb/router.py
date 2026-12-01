"""分片路由器：查询/写入的路径决策都走 ddb_meta 分配目录。

不写死任何节点 —— 扩容(O-b)/摘除(O-c)/迁移(O-d)时只改 catalog，
本模块代码零改动。这就是"一切路由决策走元数据"的落点。
"""

from __future__ import annotations

from functools import lru_cache

from pymongo import MongoClient

from . import config


class Router:
    def __init__(self) -> None:
        self.meta = MongoClient(config.MONGO1_URI)[config.META_DB]
        self._nodes: dict[str, MongoClient] = {}

    # ---- catalog ----
    @property
    def fragments(self) -> list[dict]:
        return list(self.meta["fragments"].find({}, {"_id": 0}))

    def node_info(self, node_id: str) -> dict:
        return self.meta["nodes"].find_one({"_id": node_id})

    def client(self, node_id: str) -> MongoClient:
        """节点的 Mongo 连接（宿主机 URI，端口由 catalog 决定）。"""
        if node_id not in self._nodes:
            info = self.node_info(node_id)
            uri = info["uri_host"] if "uri_host" in info else config.MONGO1_URI
            self._nodes[node_id] = MongoClient(uri, serverSelectionTimeoutMS=3000)
        return self._nodes[node_id]

    # ---- 路由决策 ----
    def route_insert(self, table: str, doc: dict) -> list[str]:
        """写入路由：返回应写入的节点列表（多节点=副本）。"""
        frags = [f for f in self.fragments if f["table"] == table]
        for f in frags:
            cond = f.get("filter")
            if cond and all(doc.get(k) == v for k, v in cond.items()):
                return f["nodes"]
        raise ValueError(f"{table} 无法路由: {doc}")

    def route_read_by_user(self, region: str) -> list[str]:
        for f in self.fragments:
            if f["table"] == "read" and _norm(f.get("by_user_region")) == _norm(region):
                return f["nodes"]
        raise ValueError(f"read 无法路由: region={region}")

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
