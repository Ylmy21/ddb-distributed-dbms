"""FastAPI 入口。

/health 健康检查；/api/* 查询与计算管道；/monitor/* 监控；/ 控制台静态页。
"""

import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pymongo import MongoClient
from redis import Redis

from . import config
from .api import router as api_router
from .monitor import monitor, router as monitor_router


@asynccontextmanager
async def _lifespan(app: FastAPI):
    monitor.start()
    yield
    monitor.stop()


app = FastAPI(title="DDB Data Center", version="0.4.0", lifespan=_lifespan)
app.include_router(api_router)
app.include_router(monitor_router)


@app.middleware("http")
async def count_requests(request: Request, call_next):
    t0 = time.time()
    resp = await call_next(request)
    monitor.note_request(request.url.path)
    resp.headers["X-Response-Ms"] = f"{(time.time() - t0) * 1000:.1f}"
    return resp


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


_static = os.path.join(os.path.dirname(__file__), "static")
app.mount("/static", StaticFiles(directory=_static), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(os.path.join(_static, "index.html"))
