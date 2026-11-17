# DDB — 分布式数据库课程大作业

用 Docker 编排的"数据中心"：应用层自实现分片路由，MongoDB×2（各带热备副本集）存结构化数据，HDFS 存文章正文/图片/视频，Redis 做热点缓存，FastAPI 提供 REST API 与监控面板。

## 目录结构

```
deploy/    docker-compose 与各组件配置（Mongo 副本集、HDFS、Redis）
app/       FastAPI 应用（路由器 / 查询 API / 监控面板）
loader/    批量加载器（M2）
monitor/   监控采集（M5）
scripts/   辅助脚本（数据生成、环境自检）
docs/      报告与手册
```

数据与生成器在仓库外：`D:\dbms\generator\`（10G 数据由其产出）。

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

## 分片规则（路由器依据）

| 表 | 分片键 | DBMS1 (mongo1, rs0) | DBMS2 (mongo2, rs1) |
|---|---|---|---|
| User | region | Beijing | Hong Kong |
| Article | category | science(副本) | science + technology |
| Read | uid→region | Beijing 用户 | HK 用户 |
| BeRead | aid→category | science(副本) | science + technology |
| PopularRank | temporalGranularity | daily | weekly + monthly |
