"""FastAPI 入口（M1 骨架版）。

当前只有 /health：验证两个 DBMS 副本集与 Redis 是否可达。
M2/M3 在此基础上加路由器、查询 API、监控面板。
"""

from fastapi import FastAPI
from pymongo import MongoClient
from redis import Redis

from . import config
from .api import router as api_router

app = FastAPI(title="DDB Data Center", version="0.2.0")
app.include_router(api_router)

_mongo1 = MongoClient(config.MONGO1_URI, serverSelectionTimeoutMS=1500)
_mongo2 = MongoClient(config.MONGO2_URI, serverSelectionTimeoutMS=1500)
_redis = Redis.from_url(config.REDIS_URL, socket_timeout=1.5)


def _mongo_ok(client: MongoClient) -> dict:
    try:
        hello = client.admin.command("hello")
        return {"ok": True, "setName": hello.get("setName"), "isWritablePrimary": hello.get("isWritablePrimary")}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e).split("(")[0].strip()}


@app.get("/health")
def health() -> dict:
    try:
        redis_ok = bool(_redis.ping())
    except Exception:  # noqa: BLE001
        redis_ok = False
    return {
        "mongo1": _mongo_ok(_mongo1),
        "mongo2": _mongo_ok(_mongo2),
        "redis": redis_ok,
    }
