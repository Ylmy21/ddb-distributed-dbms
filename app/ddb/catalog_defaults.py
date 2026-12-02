"""默认分配目录（与 loader/catalog.py 保持同步的宿主机侧副本）。

restore_catalog 用它把目录恢复到初始分片方案。若修改分片规则，
请同步修改 loader/catalog.py 与本文件。
"""

DEFAULT_NODES = {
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
        "dc": "dc1",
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
        "dc": "dc1",
    },
}

DEFAULT_FRAGMENTS = {
    "user": [
        {"filter": {"region": "Beijing"}, "nodes": ["mongo1a"]},
        {"filter": {"region": "HongKong"}, "nodes": ["mongo2a"]},
    ],
    "article": [
        {"filter": {"category": "science"}, "nodes": ["mongo1a", "mongo2a"]},
        {"filter": {"category": "technology"}, "nodes": ["mongo2a"]},
    ],
    "read": [
        {"by_user_region": "Beijing", "nodes": ["mongo1a"]},
        {"by_user_region": "HongKong", "nodes": ["mongo2a"]},
    ],
    "beread": [
        {"filter": {"category": "science"}, "nodes": ["mongo1a", "mongo2a"]},
        {"filter": {"category": "technology"}, "nodes": ["mongo2a"]},
    ],
    "popular_rank": [
        {"filter": {"temporalGranularity": "daily"}, "nodes": ["mongo1a"]},
        {"filter": {"temporalGranularity": "weekly"}, "nodes": ["mongo2a"]},
        {"filter": {"temporalGranularity": "monthly"}, "nodes": ["mongo2a"]},
    ],
}

# O-b 扩容：可加入的新节点档案（add_node 注册进 catalog 用）
NEW_NODE_PROFILES = {
    "mongo3a": {
        "label": "DBMS3",
        "uri": "mongodb://mongo3a:27017/?directConnection=true",
        "uri_host": "mongodb://127.0.0.1:27021/?directConnection=true",
        "uri_candidates": ["mongodb://mongo3a:27017/?directConnection=true"],
        "uri_host_candidates": ["mongodb://127.0.0.1:27021/?directConnection=true"],
        "replset": None,
        "role": "active",
        "dc": "dc1",
    },
}

# O-d 跨数据中心迁移：数据中心2（DC2）节点档案。
# 对应 deploy/docker-compose.dc2.yml；migrate_dc 注册进 catalog 用。
# 拓扑与 DC1 对等（DBMS1/DBMS2 各一个逻辑节点），但为独立单机 mongod
# （DC2 的容灾不是 O-d 的考察点，保持栈轻量）。
DC2_NODES = {
    "mongo4a": {
        "label": "DC2-DBMS1",
        "uri": "mongodb://mongo4a:27017/?directConnection=true",
        "uri_host": "mongodb://127.0.0.1:27022/?directConnection=true",
        "uri_candidates": ["mongodb://mongo4a:27017/?directConnection=true"],
        "uri_host_candidates": ["mongodb://127.0.0.1:27022/?directConnection=true"],
        "replset": None,
        "role": "active",
        "dc": "dc2",
    },
    "mongo5a": {
        "label": "DC2-DBMS2",
        "uri": "mongodb://mongo5a:27017/?directConnection=true",
        "uri_host": "mongodb://127.0.0.1:27023/?directConnection=true",
        "uri_candidates": ["mongodb://mongo5a:27017/?directConnection=true"],
        "uri_host_candidates": ["mongodb://127.0.0.1:27023/?directConnection=true"],
        "replset": None,
        "role": "active",
        "dc": "dc2",
    },
}

# O-d：节点迁移映射（migrate_dc 的默认 plan）——DC1 节点 -> 对应的 DC2 节点。
# 片段按此映射逐个搬数据并改目录，副本拓扑保持不变（science 双副本 -> DC2 仍是双副本）。
DC_NODE_MAP = {"mongo1a": "mongo4a", "mongo2a": "mongo5a"}

# O-d：HDFS 存储位置也属于"数据中心"，随迁移切换（非结构化数据跟数据中心走）。
# catalog 的 stores 集合持久化；active=true 的那个是当前读写目标。
# 路由器/监控/正文读取都从这里取位置 —— 迁移 = 搬文件 + 翻转 active。
# jmx        : NameNode JMX 采集地址（监控用）
# datanode_host: WebHDFS 307 重定向改写目标（宿主机视角的数据通道端口）
DEFAULT_STORES = [
    {"_id": "dc1",
     "webhdfs": "http://127.0.0.1:50070/webhdfs/v1",
     "datanode_host": "127.0.0.1:50075",
     "jmx": "http://127.0.0.1:50070/jmx",
     "active": True},
    {"_id": "dc2",
     "webhdfs": "http://127.0.0.1:50071/webhdfs/v1",
     "datanode_host": "127.0.0.1:50076",
     "jmx": "http://127.0.0.1:50071/jmx",
     "active": False},
]
