"""集中配置：连接串、端口、路径。

开发模式下应用跑在宿主机，通过 compose 发布的端口访问各容器。
"""

import os

# ---- DBMS 节点（结构化数据）----
# directConnection=True：避免驱动在宿主机上做副本集拓扑发现时
# 解析容器内部主机名失败
MONGO1_URI = "mongodb://localhost:27017/?directConnection=true"
MONGO2_URI = "mongodb://localhost:27018/?directConnection=true"

# ---- Redis ----
# 安全整改（2026-11-18，校园网通报）：Redis 已启用密码认证，且所有服务端口
# 仅绑定 127.0.0.1（见 deploy/docker-compose.yml），不对局域网/公网开放
REDIS_PASSWORD = "ddb_redis_2026!secure"
REDIS_URL = f"redis://:{REDIS_PASSWORD}@127.0.0.1:6379/0"

# ---- HDFS（WebHDFS REST）----
# 开发模式从宿主机走 50070/50075；容器内/loader 容器改用 http://namenode:50070
WEBHDFS_URL = "http://localhost:50070/webhdfs/v1"
WEBHDFS_URL_INTERNAL = "http://namenode:50070/webhdfs/v1"
WEBHDFS_NN_JMX = ("http://localhost:50070/jmx"
                  "?qry=Hadoop:service=NameNode,name=NameNodeInfo")

# ---- 本地生成数据位置（加载器用）----
GENERATOR_DIR = r"D:\dbms\generator"

# ---- 表名 ----
DB_NAME = "ddb"
META_DB = "ddb_meta"   # 分配目录所在库（在 DBMS1 副本集里，主宕自动漂移到备）

# catalog 物理位置的锚点（部署参数；其余一切节点信息都从 catalog 读）
# O-d 全量下线 DC1 时，迁移已把 ddb_meta 镜像到 DC2（mongo4a），
# 此时用环境变量把锚点指过去再重启应用即可：
#   set DDB_META_CANDIDATES=mongodb://127.0.0.1:27022/?directConnection=true
META_CANDIDATES = [x for x in os.environ.get(
    "DDB_META_CANDIDATES",
    "mongodb://127.0.0.1:27017/?directConnection=true,"
    "mongodb://127.0.0.1:27019/?directConnection=true").split(",") if x]
COLL_USER = "user"
COLL_ARTICLE = "article"
COLL_READ = "read"
COLL_BEREAD = "beread"
COLL_RANK = "popular_rank"
