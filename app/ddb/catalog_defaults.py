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
    },
}
