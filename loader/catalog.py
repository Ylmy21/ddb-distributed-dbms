"""分配目录（Allocation Catalog）——整个系统的唯一事实源。

包含两部分：
  1. NODES  节点注册表：DBMS 节点的连接信息
  2. FRAGMENTS 片段规则：表 → (分片条件, 目标节点列表)；多节点 = 副本

设计约定（为可选功能 O-b/O-c/O-d 服务）：
  - 路由器/加载器不写死任何节点，只查 catalog
  - 扩容/摘除/迁移 = 搬数据 + 改 catalog，上层代码零改动
  - catalog 持久化在 mongo1a 的 ddb_meta 库（主副本；迁移时随之搬）

命令行：python catalog.py init   —— 将默认规则写入 ddb_meta
        python catalog.py show   —— 打印当前 catalog
"""

import sys

from pymongo import MongoClient

# ---- 节点注册表 ----
# 一个 node = 一个逻辑 DBMS（副本集）。candidates 按优先级列出成员连接串：
#   uri_candidates      容器网络内（loader 用）
#   uri_host_candidates 宿主机视角（app 用，端口为 compose 发布的 127.0.0.1 端口）
# 中间件在主节点故障时逐个探测 hello() 切到新主（应用层 failover，O-a）
NODES = {
    "mongo1a": {
        "label": "DBMS1",
        "uri": "mongodb://mongo1a:27017/?directConnection=true",
        "uri_host": "mongodb://127.0.0.1:27017/?directConnection=true",
        "uri_candidates": ["mongodb://mongo1a:27017/?directConnection=true",
                           "mongodb://mongo1b:27017/?directConnection=true"],
        "uri_host_candidates": ["mongodb://127.0.0.1:27017/?directConnection=true",
                                "mongodb://127.0.0.1:27019/?directConnection=true"],
        "replset": "rs0",
        "role": "active",
    },
    "mongo2a": {
        "label": "DBMS2",
        "uri": "mongodb://mongo2a:27017/?directConnection=true",
        "uri_host": "mongodb://127.0.0.1:27018/?directConnection=true",
        "uri_candidates": ["mongodb://mongo2a:27017/?directConnection=true",
                           "mongodb://mongo2b:27017/?directConnection=true"],
        "uri_host_candidates": ["mongodb://127.0.0.1:27018/?directConnection=true",
                                "mongodb://127.0.0.1:27020/?directConnection=true"],
        "replset": "rs1",
        "role": "active",
    },
}

# ---- 片段规则 ----
# filter   : 路由匹配条件（值先规范化再比较，见 normalize()）
# by_user_region: Read 表特殊——按 uid 对应用户的 region 路由
FRAGMENTS = {
    "user": [
        {"filter": {"region": "Beijing"}, "nodes": ["mongo1a"]},
        {"filter": {"region": "HongKong"}, "nodes": ["mongo2a"]},
    ],
    "article": [
        # science 双节点 = 副本（题目要求）；technology 仅 DBMS2
        {"filter": {"category": "science"}, "nodes": ["mongo1a", "mongo2a"]},
        {"filter": {"category": "technology"}, "nodes": ["mongo2a"]},
    ],
    "read": [
        {"by_user_region": "Beijing", "nodes": ["mongo1a"]},
        {"by_user_region": "HongKong", "nodes": ["mongo2a"]},
    ],
    "beread": [  # 跟随 article（M4 计算填充时使用）
        {"filter": {"category": "science"}, "nodes": ["mongo1a", "mongo2a"]},
        {"filter": {"category": "technology"}, "nodes": ["mongo2a"]},
    ],
    "popular_rank": [
        {"filter": {"temporalGranularity": "daily"}, "nodes": ["mongo1a"]},
        {"filter": {"temporalGranularity": "weekly"}, "nodes": ["mongo2a"]},
        {"filter": {"temporalGranularity": "monthly"}, "nodes": ["mongo2a"]},
    ],
}

META_DB = "ddb_meta"
META_URI = NODES["mongo1a"]["uri"]


def normalize(value: str) -> str:
    """region/category 等分片键规范化：去空格、转小写。
    兼容生成器 'Hong Kong' 与题目 'HongKong' 的差异。"""
    return str(value).replace(" ", "").lower()


def nodes_for_user(region: str) -> list[str]:
    key = normalize(region)
    for frag in FRAGMENTS["user"]:
        if normalize(list(frag["filter"].values())[0]) == key:
            return frag["nodes"]
    raise ValueError(f"user region 无法路由: {region!r}")


def nodes_for_article(category: str) -> list[str]:
    key = normalize(category)
    for frag in FRAGMENTS["article"]:
        if normalize(list(frag["filter"].values())[0]) == key:
            return frag["nodes"]
    raise ValueError(f"article category 无法路由: {category!r}")


def nodes_for_read(region: str) -> list[str]:
    key = normalize(region)
    for frag in FRAGMENTS["read"]:
        if normalize(frag["by_user_region"]) == key:
            return frag["nodes"]
    raise ValueError(f"read region 无法路由: {region!r}")


def init_catalog() -> None:
    """把默认规则写入 ddb_meta（整表替换，幂等）。"""
    client = MongoClient(META_URI, serverSelectionTimeoutMS=5000)
    db = client[META_DB]
    db["nodes"].delete_many({})
    db["nodes"].insert_many([{"_id": k, **v} for k, v in NODES.items()])
    db["fragments"].delete_many({})
    db["fragments"].insert_many(
        [{"_id": f"{table}:{i}", "table": table, **frag}
         for table, frags in FRAGMENTS.items() for i, frag in enumerate(frags)]
    )
    print(f"catalog initialized: {len(NODES)} nodes, "
          f"{sum(len(v) for v in FRAGMENTS.values())} fragments -> {META_DB}")


def show_catalog() -> None:
    client = MongoClient(META_URI, serverSelectionTimeoutMS=5000)
    db = client[META_DB]
    for doc in db["nodes"].find():
        print("NODE", doc)
    for doc in db["fragments"].find():
        print("FRAG", {k: v for k, v in doc.items() if k != "_id"})


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "init":
        init_catalog()
    else:
        show_catalog()
