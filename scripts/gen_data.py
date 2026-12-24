#!/usr/bin/env python3
"""合成数据生成器 —— 按 CourseProjectDescription 的三张源表格式造数据。

课程提供的数据生成器不在仓库内（见 README），本脚本用于在任何机器上
可复现地重建同规模数据集，供批量加载器（loader/）和评估脚本使用。

用法:
    python scripts/gen_data.py --out /data
    python scripts/gen_data.py --out /data --smoke      # 小样本，秒级
    python scripts/gen_data.py --out /data --seed 42

输出（--out 目录下）:
    user.dat     每行一个 JSON（User 表源记录）
    article.dat  每行一个 JSON（Article 表源记录）
    read.dat     每行一个 JSON（Read 表源记录）
    articles/article<aid>/  text.txt + img*.jpg + video.mp4(5%)

字段与 CourseProjectDescription.pdf 第 2 节一致；timestamp 为 epoch 毫秒字符串。
"""
from __future__ import annotations

import argparse
import bisect
import json
import os
import random
import time

try:
    import orjson

    def dumps(o) -> bytes:
        return orjson.dumps(o)
except Exception:  # pragma: no cover - 没有 orjson 时退回标准库
    def dumps(o) -> bytes:
        return json.dumps(o, ensure_ascii=False).encode()

END_MS = 1796083200000          # 2026-12-01T00:00:00Z，数据时间窗的右端点
DAY_MS = 86_400_000

# 课程样例的分布（与 docs/report.md 中报告的数据集一致）
N_USERS = 10_000
N_ARTICLES = 10_000
N_READS = 1_000_000
N_BEIJING = 6_024
N_SCIENCE = 4_526
READ_SPLIT = (573_869, 426_131)  # Beijing, Hong Kong

FIRST = ["Wei", "Fang", "Lei", "Jing", "Hao", "Yu", "Ming", "Xin", "Tao", "Yan",
         "Chen", "Lin", "Qiang", "Na", "Bo", "Hui", "Jun", "Mei", "Peng", "Rui"]
LAST = ["Wang", "Li", "Zhang", "Liu", "Chen", "Yang", "Huang", "Zhao", "Wu",
        "Zhou", "Xu", "Sun", "Ma", "Zhu", "Hu", "Guo", "He", "Lin", "Gao", "Luo"]
DEPTS = ["CS", "EE", "ME", "Math", "Physics", "Biology", "Finance", "Art"]
GRADES = ["1", "2", "3", "4", "master", "phd"]
ROLES = ["student", "student", "student", "teacher", "engineer"]
LANGS = ["English", "Chinese"]
TAGS = ["distributed", "database", "systems", "storage", "network", "cache",
        "cloud", "mongo", "hdfs", "redis", "consistency", "sharding"]
SCIENCE_TITLES = ["On {0} and {1} in {2} Systems", "Measuring {0} under {1} Workloads",
                  "A Study of {0} for {1}", "{0}: Lessons from {1} Experiments",
                  "{1} Aware {0} Scheduling"]
TECH_TITLES = ["Building {0} with {1}", "Practical {0} Pipelines at Scale",
               "Optimizing {0} for {1}", "A Survey of {0} and {1}",
               "{0} in Production: the {1} Story"]
WORDS = ("system data query node shard replica cache index latency throughput "
         "storage cluster table record stream batch partition monitor failover "
         "migration region category rank digest metric profile").split()

TS_USER = None


def _ts(rng: random.Random, lo_days_ago: int, hi_days_ago: int) -> str:
    return str(END_MS - rng.randint(hi_days_ago, lo_days_ago) * DAY_MS)


def _sentence(rng: random.Random) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(8, 16))).capitalize() + "."


def _paragraph(rng: random.Random, n: int) -> str:
    return " ".join(_sentence(rng) for _ in range(n))


def gen_users(rng: random.Random, n_users: int, out: str) -> list[dict]:
    regions = ["Beijing"] * N_BEIJING + ["Hong Kong"] * (N_USERS - N_BEIJING)
    regions = regions[:n_users]
    if n_users > N_USERS:
        regions += ["Beijing"] * (n_users - N_USERS)
    rng.shuffle(regions)
    rows = []
    with open(os.path.join(out, "user.dat"), "wb") as f:
        for i, region in enumerate(regions, 1):
            uid = str(i)
            u = {
                "id": f"user-{uid}", "timestamp": _ts(rng, 365, 120), "uid": uid,
                "name": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                "gender": rng.choice(["M", "F"]),
                "email": f"user{uid}@example.com",
                "phone": f"1{rng.randint(300000000, 899999999)}",
                "dept": rng.choice(DEPTS), "grade": rng.choice(GRADES),
                "language": rng.choice(LANGS), "region": region,
                "role": rng.choice(ROLES),
                "preferTags": ",".join(rng.sample(TAGS, rng.randint(1, 3))),
                "obtainedCredits": rng.randint(0, 500),
            }
            rows.append(u)
            f.write(dumps(u) + b"\n")
    return rows


def gen_articles(rng: random.Random, n_articles: int, out: str) -> list[dict]:
    cats = ["science"] * N_SCIENCE + ["technology"] * (N_ARTICLES - N_SCIENCE)
    cats = cats[:n_articles]
    if n_articles > N_ARTICLES:
        cats += ["technology"] * (n_articles - N_ARTICLES)
    rng.shuffle(cats)
    files = 0
    with open(os.path.join(out, "article.dat"), "wb") as f:
        for i, cat in enumerate(cats, 1):
            aid = str(i)
            a = {
                "id": f"article-{aid}",
                "timestamp": _ts(rng, 365, 90),
                "aid": aid,
                "title": rng.choice(SCIENCE_TITLES if cat == "science" else TECH_TITLES)
                         .format(rng.choice(TAGS).title(), rng.choice(TAGS), "Large-Scale"),
                "category": cat,
                "abstract": _paragraph(rng, 2),
                "articleTags": ",".join(rng.sample(TAGS, rng.randint(2, 4))),
                "authors": ", ".join(f"{rng.choice(FIRST)} {rng.choice(LAST)}"
                                     for _ in range(rng.randint(1, 3))),
                "language": "English" if rng.random() < 0.8 else "Chinese",
                "text": "text.txt",
                "image": "",
                "video": "",
            }
            # 非结构化文件：正文 1 份、图片 1~5 张、5% 视频
            adir = os.path.join(out, "articles", f"article{aid}")
            os.makedirs(adir, exist_ok=True)
            with open(os.path.join(adir, "text.txt"), "w") as tf:
                tf.write(_paragraph(rng, rng.randint(2, 4)))
            files += 1
            n_img = rng.randint(1, 5)
            imgs = []
            for j in range(1, n_img + 1):
                name = f"img{j}.jpg"
                imgs.append(name)
                with open(os.path.join(adir, name), "wb") as im:
                    im.write(b"\xff\xd8\xff\xe0" + rng.randbytes(rng.randint(8_000, 24_000)))
                files += 1
            a["image"] = ",".join(imgs)
            if rng.random() < 0.05:
                a["video"] = "video.mp4"
                with open(os.path.join(adir, "video.mp4"), "wb") as vf:
                    vf.write(b"\x00\x00\x00\x18ftypmp42" + rng.randbytes(rng.randint(300_000, 700_000)))
                files += 1
            f.write(dumps(a) + b"\n")
    return files


def gen_reads(rng: random.Random, n_reads: int, users: list[dict], n_articles: int, out: str) -> None:
    beijing = [u["uid"] for u in users if u["region"] == "Beijing"]
    hk = [u["uid"] for u in users if u["region"] == "Hong Kong"]
    n_b, n_h = READ_SPLIT
    if n_reads != N_READS:
        n_b = max(1, round(n_reads * n_b / N_READS))
        n_h = n_reads - n_b
    uid_pool = [rng.choice(beijing) for _ in range(n_b)] + [rng.choice(hk) for _ in range(n_h)]
    rng.shuffle(uid_pool)
    # 文章热度：长尾分布（部分文章被反复阅读，便于热门榜有稳定 Top-5）
    weights = [1.0 / ((i + 10) ** 0.8) for i in range(n_articles)]
    cum = []
    acc = 0.0
    for w in weights:
        acc += w
        cum.append(acc)
    comments = ["", "", "", "interesting", "nice work", "not clear", "helpful"]
    with open(os.path.join(out, "read.dat"), "wb") as f:
        for i in range(n_reads):
            aid = str(bisect.bisect(cum, rng.random() * acc) + 1)
            r = {
                "id": f"read-{i + 1}",
                "timestamp": str(END_MS - rng.randint(0, 116) * DAY_MS - rng.randint(0, DAY_MS - 1)),
                "uid": uid_pool[i],
                "aid": aid,
                "readTimeLength": str(rng.randint(5, 180)),
                "agreeOrNot": "1" if rng.random() < 0.3 else "0",
                "commentOrNot": "1" if rng.random() < 0.1 else "0",
                "commentDetail": rng.choice(comments),
                "shareOrNot": "1" if rng.random() < 0.1 else "0",
            }
            f.write(dumps(r) + b"\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/data", help="输出目录（默认 /data）")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--smoke", action="store_true", help="小样本（200 users / 200 articles / 5000 reads）")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    out = args.out
    os.makedirs(os.path.join(out, "articles"), exist_ok=True)

    n_users = 200 if args.smoke else N_USERS
    n_articles = 200 if args.smoke else N_ARTICLES
    n_reads = 5_000 if args.smoke else N_READS

    t0 = time.time()
    users = gen_users(rng, n_users, out)
    print(f"[users   ] {len(users)} rows in {time.time() - t0:.1f}s", flush=True)
    t1 = time.time()
    n_files = gen_articles(rng, n_articles, out)
    print(f"[articles] {n_articles} rows, {n_files} files in {time.time() - t1:.1f}s", flush=True)
    t2 = time.time()
    gen_reads(rng, n_reads, users, n_articles, out)
    print(f"[reads   ] {n_reads} rows in {time.time() - t2:.1f}s", flush=True)
    print(f"done in {time.time() - t0:.1f}s -> {out}", flush=True)


if __name__ == "__main__":
    main()
