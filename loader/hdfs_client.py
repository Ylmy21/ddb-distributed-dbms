"""极简 WebHDFS 客户端（基于 requests，零额外依赖）。

只实现加载器/查询需要的四个操作：
  mkdirs(path) / put(path, data) / liststatus(path) / exists(path)

WebHDFS 写文件是两段式：
  PUT namenode:50070/webhdfs/v1/<path>?op=CREATE  -> 307 重定向到 datanode
  PUT <Location> + 数据                                    -> 201
"""

from __future__ import annotations

import urllib.parse

import requests

NN = "http://namenode:50070"          # 容器网络内部地址
PREFIX = NN + "/webhdfs/v1"
USER = "root"                          # bde2020 镜像 staticuser；权限已关
HDFS_ROOT = "/ddb/articles"            # 非结构化文件根目录


def _url(path: str, **params: str) -> str:
    params.setdefault("user.name", USER)
    q = urllib.parse.urlencode(params)
    return f"{PREFIX}{path}?{q}"


def mkdirs(path: str) -> bool:
    r = requests.put(_url(path, op="MKDIRS"), allow_redirects=False, timeout=30)
    return r.status_code == 200


def put(path: str, data: bytes) -> bool:
    """上传文件（307 手动跟随，data 用 bytes 以便重发）。"""
    r1 = requests.put(_url(path, op="CREATE", overwrite="true"),
                      allow_redirects=False, timeout=60)
    if r1.status_code == 201:          # 已存在且被 NN 直接处理（少见）
        return True
    if r1.status_code != 307:
        print(f"[hdfs] create {path} -> {r1.status_code} {r1.text[:120]}")
        return False
    r2 = requests.put(r1.headers["Location"], data=data, timeout=300)
    if r2.status_code != 201:
        print(f"[hdfs] put {path} -> {r2.status_code} {r2.text[:120]}")
        return False
    return True


def liststatus(path: str) -> list[dict] | None:
    r = requests.get(_url(path, op="LISTSTATUS"), timeout=60)
    if r.status_code != 200:
        return None
    return r.json()["FileStatuses"]["FileStatus"]


def exists(path: str) -> bool:
    r = requests.get(_url(path, op="GETFILESTATUS"), timeout=30)
    return r.status_code == 200
