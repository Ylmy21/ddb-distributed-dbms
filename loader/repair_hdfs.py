"""核对 HDFS 文件树与本地数据集，补传缺失/截断的文件。

加载器的 HDFS 上传是多线程并发的；如果在传文件期间 NameNode/DataNode 抖动，
一部分文件只建了元数据（长度 0 / 不完整）或根本没建出来。本脚本把 HDFS 树
与 article.dat 推出的期望文件集合逐一比对（路径 + 字节数），只补传不一致的
文件，而不是整棵树重传。

用法（loader 容器内，数据在 /data）:
    python repair_hdfs.py                  # 补传全部缺失/不一致文件
    python repair_hdfs.py --dry-run        # 只报告差异
    python repair_hdfs.py --workers 16
"""

from __future__ import annotations

import argparse
import os
import time
from concurrent.futures import ThreadPoolExecutor

import requests

import hdfs_client as hdfs
from load import DATA, HDFS_ROOT, read_jsonl


def expected_files() -> dict[str, int]:
    """从 article.dat 推出 (HDFS 路径 -> 本地字节数)。"""
    out: dict[str, int] = {}
    for a in read_jsonl(os.path.join(DATA, "article.dat")):
        aid = a["aid"]
        local_dir = os.path.join(DATA, "articles", f"article{aid}")
        hdir = f"{HDFS_ROOT}/article{aid}"
        names: list[str] = []
        if a.get("text"):
            names.append(a["text"])
        if a.get("image"):
            names += [x for x in a["image"].rstrip(",").split(",") if x]
        if a.get("video"):
            names.append(a["video"])
        for fn in names:
            p = os.path.join(local_dir, fn)
            if os.path.exists(p):
                out[f"{hdir}/{fn}"] = os.path.getsize(p)
    return out


def hdfs_listing(want: dict[str, int]) -> dict[str, int]:
    """逐目录 LISTSTATUS 收集现有文件（Hadoop 2.7 的 WebHDFS recursive 只回一层），
    返回 (HDFS 路径 -> 字节数)。"""
    dirs = sorted({p.rsplit("/", 1)[0] for p in want})

    def one(d: str) -> dict[str, int]:
        try:
            entries = hdfs.liststatus(d) or []
        except Exception:  # noqa: BLE001
            return {}
        return {f"{d}/{e['pathSuffix']}": int(e["length"])
                for e in entries if e.get("type") == "FILE"}

    out: dict[str, int] = {}
    with ThreadPoolExecutor(max_workers=16) as pool:
        for m in pool.map(one, dirs):
            out.update(m)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--all", action="store_true",
                    help="不比对，强制重传全部期望文件（用于块丢失/服务重启后的重建）")
    args = ap.parse_args()

    t0 = time.time()
    want = expected_files()
    have = hdfs_listing(want)
    missing = [p for p, size in want.items() if p not in have]
    wrong = [p for p, size in want.items() if p in have and have[p] != size]
    extra = [p for p in have if p not in want]
    print(f"[check ] expected {len(want)} files, hdfs {len(have)} files: "
          f"missing {len(missing)}, size-mismatch {len(wrong)}, extra {len(extra)}",
          flush=True)
    for p in (missing + wrong)[:10]:
        print(f"  fix {p} (hdfs={have.get(p)} want={want[p]})")
    if extra:
        print(f"  extra sample: {extra[:5]}")

    todo = list(want) if args.all else missing + wrong
    if args.all:
        print(f"[repair] --all: force re-upload of {len(todo)} files")
    if args.dry_run or not todo:
        print(f"[done  ] nothing to upload ({time.time() - t0:.1f}s)")
        return

    def put_one(path: str) -> bool:
        local = os.path.join(DATA, path.removeprefix("/ddb/"))
        try:
            with open(local, "rb") as fh:
                return hdfs.put(path, fh.read())
        except Exception as e:  # noqa: BLE001
            print(f"[hdfs] put {path} err: {e}")
            return False

    t1 = time.time()
    ok = fail = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for i, good in enumerate(pool.map(put_one, todo), 1):
            ok += int(good)
            fail += int(not good)
            if i % 500 == 0:
                print(f"  ... {i}/{len(todo)} uploaded, ok={ok} fail={fail}", flush=True)
    print(f"[repair] {ok}/{len(todo)} files uploaded, fail={fail}, "
          f"{time.time() - t1:.1f}s (total {time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
