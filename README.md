# DDB — 分布式数据库课程大作业

用 Docker 编排的"数据中心"：应用层自实现分片路由，MongoDB×2（各带热备副本集）存结构化数据，HDFS 存文章正文/图片/视频，Redis 做热点缓存，FastAPI 提供 REST API 与监控面板；另有一套完全隔离的**数据中心2（DC2）**栈用于 O-d 跨中心迁移演示。

**交付物**：代码（本仓库）· [研究报告](docs/report.md) · [操作手册](docs/manual.md) · [评估实验数据](docs/evaluation-results.md) · [验收 PPT](docs/final-acceptance.pptx) · [六步实机演示视频](docs/demo-live.mp4) · [本轮实测记录](docs/run-2026-12-23.md)

## 目录结构

```
deploy/    docker-compose 与各组件配置（DC1 主栈、DC2 迁移栈、Mongo 副本集、HDFS、Redis）
app/       FastAPI 应用（路由器 / 查询 API / 运维操作 / 监控面板）
loader/    批量加载器（M2）
scripts/   辅助脚本（环境自检、四个高级功能演示、评估基准、健壮性 fuzz）
tests/     本地单元测试（HDFS 跨栈复制 / migrate_dc 全流程，无需起栈即可跑）
docs/      报告与手册
```

课程给的 10G 生成器在仓库外；仓库里另带一个同表结构的合成生成器 `scripts/gen_data.py`（10K 用户 / 10K 文章 / 1M 阅读 / 40 507 个 HDFS 文件，seed 固定可复现），最终验收的数字就是用它跑的。

## 快速启动

```bash
# 1. 起基础设施（2×Mongo副本集 + Redis + HDFS）
cd deploy && docker compose up -d

# 2. 检查副本集状态（应看到 PRIMARY/SECONDARY/ARBITER）
docker exec mongo1a mongosh --quiet --eval "rs.status().members.map(m=>m.name+' '+m.stateStr)"

# 3. HDFS Web UI: http://localhost:50070

# 4. 起应用（开发模式，本机跑，热重载）
cd app && pip install -r requirements.txt && uvicorn ddb.main:app --reload
# Swagger: http://localhost:8000/docs
```

详细安装/加载/演示流程见 [操作手册](docs/manual.md)。

## 分片规则（路由器依据）

| 表 | 分片键 | DBMS1 (mongo1, rs0) | DBMS2 (mongo2, rs1) |
|---|---|---|---|
| User | region | Beijing | Hong Kong |
| Article | category | science(副本) | science + technology |
| Read | uid→region | Beijing 用户 | HK 用户 |
| BeRead | aid→category | science(副本) | science + technology |
| PopularRank | temporalGranularity | daily | weekly + monthly |

## 高级功能演示（可选功能 a/b/c/d 全部完成）

| 功能 | 脚本 | 说明 |
|---|---|---|
| O-a 热备容错 | `bash scripts/demo-failover.sh` | kill 主节点，副本集自动切主，中间件重选连接（实测恢复约 10s） |
| O-c 摘除节点 | `bash scripts/demo-drop-node.sh` | 独占片段迁移 + 目录更新，查询不中断（44 万文档 10.8s） |
| O-b 扩容 | `bash scripts/demo-expand.sh` | DBMS3 加入接管片段（0.9s），写读自动跟随 |
| O-d 跨中心迁移 | `bash scripts/demo-migrate-dc.sh` | DC2 独立栈上线 → 片段+HDFS 文件树迁移 → 对账 → 目录原子翻转；DC1 断连仍可查（KVM 环境用撤端口转发模拟，见手册 7.4），restore 秒级回切 |

快速演示 O-d（只搬一篇文章的 HDFS 文件）：`HDFS_PREFIX=/ddb/articles/article1 bash scripts/demo-migrate-dc.sh`

数据中心2 单独启停：

```bash
docker compose -f deploy/docker-compose.dc2.yml up -d    # 上线 DC2（mongo4a/5a + namenode2/datanode2）
docker compose -f deploy/docker-compose.dc2.yml down -v  # 下线并清数据
```

## 评估与测试

```bash
python3 scripts/bench.py                  # M6 评估实验（E1~E4）→ docs/evaluation-results.md
python3 scripts/bench.py --with-aggregate # 含 E5 聚合管道计时
python3 scripts/fuzz.py --ops 300 --seed 42   # 健壮性 fuzz（seed 42 跑 1600 ops 零 bug）
python3 tests/test_api.py                     # 接口/路由一致性 15 项检查（需栈在跑）
python3 scripts/gen_data.py --out /data --seed 42       # 合成数据集（约 0.9 GB，40 507 个文章文件）
python3 scripts/make_ppt.py                              # 重新生成验收 PPT 与图表
python3 tests/test_hdfs_migration.py                      # 跨栈 HDFS 复制单元测试（无需起栈）
python3 tests/test_migrate_dc.py                          # migrate_dc 全流程单元测试（内存目录）
```

## 安全

所有发布端口仅绑定 `127.0.0.1`；Redis 启用密码认证；队友经 SSH 隧道接入（见 [docs/teammate-access.md](docs/teammate-access.md)）。换机重部署后跑 `python scripts/check-env.py`，`[3.5]` 两行 OK 即为加固生效。
