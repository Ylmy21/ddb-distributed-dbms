"""随机健壮性测试（fuzz）：对 API 层做随机操作，全程校验系统不变量。

设计原则：
  1. 期望路由规则独立实现，不 import 被测系统代码（共享 bug 会漏检）
  2. 任何 5xx / 连接错误 / 不变量违规都算 bug；4xx 是合法拒绝
  3. seed 可复现：失败时用相同 seed 重放

用法:
    D:/anaconda3/python.exe scripts/fuzz.py --ops 300 --seed 42
    D:/anaconda3/python.exe scripts/fuzz.py --ops 300 --seed 42 --replay 187  # 只重放到第187个操作
"""

from __future__ import annotations

import argparse
import json
import random
import string
import sys
import time

import requests
from pymongo import MongoClient

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

API = "http://127.0.0.1:8000"
N1 = MongoClient("mongodb://127.0.0.1:27017/?directConnection=true", serverSelectionTimeoutMS=3000)["ddb"]
N2 = MongoClient("mongodb://127.0.0.1:27018/?directConnection=true", serverSelectionTimeoutMS=3000)["ddb"]

# ---- 独立实现的期望路由（与 catalog 规则对照，故意分开写）----
USER_NODE = {"Beijing": N1, "Hong Kong": N2}          # 数据里的真实拼写
ART_NODES = {"science": (N1, N2), "technology": (N2,)}  # science 双副本
READ_NODE = {"Beijing": N1, "Hong Kong": N2}           # 按用户 region

REGIONS_OK = ["Beijing", "Hong Kong"]
REGIONS_BAD = ["HongKong", "hong kong", "BEIJING", "", "Shanghai", "北京", "Hong Kong ", " Hong Kong"]
CATS_OK = ["science", "technology"]
CATS_BAD = ["Science", "tech", "", "physics", "science ", 123, None]


class Fuzz:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.seed = seed
        self.s = requests.Session()
        self.ops: list[dict] = []
        self.fails: list[dict] = []
        self.n_2xx = self.n_4xx = 0
        # 期望计数基线（精确 count）
        self.base = self._counts()
        self.expect = {k: list(v) for k, v in self.base.items()}  # [node1数, node2数]
        self.created_uids: list[str] = []
        self.created_aids: list[str] = []

    # ---------- 计数与校验 ----------
    @staticmethod
    def _counts() -> dict:
        return {
            "user": (N1["user"].count_documents({}), N2["user"].count_documents({})),
            "article": (N1["article"].count_documents({}), N2["article"].count_documents({})),
            "read": (N1["read"].count_documents({}), N2["read"].count_documents({})),
        }

    def fail(self, op: dict, kind: str, detail: str) -> None:
        self.fails.append({"op": op["i"], "name": op["name"], "kind": kind, "detail": detail,
                           "seed": self.seed})
        print(f"  [BUG] op#{op['i']} {op['name']} {kind}: {detail}")

    def check_counts(self, op: dict) -> None:
        c = self._counts()
        if c != self.expect:
            for t in c:
                if c[t] != tuple(self.expect[t]):
                    self.fail(op, "总数不守恒",
                              f"{t}: 实际{tuple(c[t])} vs 期望{tuple(self.expect[t])}")
            self.expect = {k: list(v) for k, v in c.items()}   # 以实际重对齐，避免连环误报

    def check_placement(self, op: dict) -> None:
        """抽样 10 条近期新建文档，验证只落在正确节点（science 例外：双副本）。"""
        for uid in self.rng.sample(self.created_uids, min(5, len(self.created_uids))):
            u = {"$or": [{"uid": uid}]}
            in1, in2 = N1["user"].count_documents(u), N2["user"].count_documents(u)
            if in1 + in2 != 1:
                self.fail(op, "placement", f"user {uid} 出现 {in1 + in2} 次（应1）")
            else:
                doc = (N1["user"] if in1 else N2["user"]).find_one({"uid": uid})
                want = USER_NODE.get(doc["region"])
                got = N1 if in1 else N2
                if want is not got:
                    self.fail(op, "placement", f"user {uid} region={doc['region']} 在错误节点")
        for aid in self.rng.sample(self.created_aids, min(5, len(self.created_aids))):
            in1, in2 = N1["article"].count_documents({"aid": aid}), N2["article"].count_documents({"aid": aid})
            doc = (N1["article"] if in1 else N2["article"]).find_one({"aid": aid})
            if not doc:
                continue
            nodes_want = ART_NODES.get(doc["category"], ())
            if (N1 in nodes_want) != (in1 > 0) or (N2 in nodes_want) != (in2 > 0):
                self.fail(op, "placement",
                          f"article {aid} cat={doc['category']} 节点分布({in1},{in2})与规则不符")

    def check_replica_consistency(self, op: dict) -> None:
        c1 = N1["article"].count_documents({"category": "science"})
        c2 = N2["article"].count_documents({"category": "science"})
        if c1 != c2:
            self.fail(op, "副本不一致", f"science node1={c1} node2={c2}")
        # 抽 3 篇 science 文档逐字段比对
        for d in N1["article"].find({"category": "science"}, {"_id": 0}).limit(3):
            m = N2["article"].find_one({"id": d["id"]}, {"_id": 0})
            if m != d:
                self.fail(op, "副本内容不一致", f"article {d.get('id')}")
                break

    def full_check(self, op: dict) -> None:
        t0 = time.time()
        self.check_counts(op)
        self.check_placement(op)
        self.check_replica_consistency(op)
        # 孤儿 read：uid 不存在的阅读记录
        uids1 = {d["uid"] for d in N1["user"].find({}, {"uid": 1})}
        uids2 = {d["uid"] for d in N2["user"].find({}, {"uid": 1})}
        uids = uids1 | uids2
        orph = N1["read"].count_documents({"uid": {"$nin": list(uids)}}) + \
               N2["read"].count_documents({"uid": {"$nin": list(uids)}})
        if orph:
            self.fail(op, "孤儿read", f"{orph} 条 read 的 uid 不存在")
        print(f"  [全量校验 #{op['i']}] {time.time() - t0:.1f}s "
              f"累计 2xx={self.n_2xx} 4xx={self.n_4xx} BUG={len(self.fails)}")

    # ---------- 随机串生成 ----------
    def rand_str(self, n: int | None = None) -> str:
        n = n or self.rng.randint(1, 20)
        pool = string.ascii_letters + string.digits + " ._-京沪粤🎉'\"<>&"
        return "".join(self.rng.choice(pool) for _ in range(n))

    def rand_body_user(self) -> dict:
        region = self.rng.choice(REGIONS_OK + REGIONS_OK + REGIONS_BAD)  # 2/3 概率合法
        b = {"region": region, "name": self.rand_str(), "dept": f"dept{self.rng.randint(0, 21)}",
             "grade": f"grade{self.rng.randint(1, 5)}", "_fuzz": 1}
        if self.rng.random() < 0.1:
            b["uid"] = self.rand_str(6)
        if self.rng.random() < 0.05:
            del b["region"]                       # 缺必填
        if self.rng.random() < 0.05:
            b["extra_unknown_field"] = self.rand_str()
        return b

    def rand_body_article(self) -> dict:
        cat = self.rng.choice(CATS_OK + CATS_OK + CATS_BAD[:6])
        b = {"category": cat, "title": self.rand_str(self.rng.randint(1, 60)),
             "language": self.rng.choice(["en", "zh", "fr", "", None]), "_fuzz": 1}
        if self.rng.random() < 0.1:
            b["aid"] = self.rng.choice(self.created_aids) if self.created_aids and self.rng.random() < 0.5 else self.rand_str(8)
        return b

    def rand_body_read(self) -> dict:
        uid = self.rng.choice(
            ([str(self.rng.randint(0, 9999))] * 3) + (self.created_uids or ["0"]) + ["not-exist-uid"]
        )
        aid = self.rng.choice(([str(self.rng.randint(0, 9999))] * 3) + (self.created_aids or ["1"]) + ["99999"])
        b = {"uid": uid, "aid": aid, "readTimeLength": str(self.rng.randint(0, 999)),
             "agreeOrNot": self.rng.choice(["0", "1"]), "commentOrNot": "0", "shareOrNot": "0",
             "_fuzz": 1}
        if self.rng.random() < 0.05:
            b["readTimeLength"] = self.rng.randint(0, 99)          # 类型错误：int
        return b

    # ---------- 操作执行 ----------
    def call(self, i: int, name: str, method: str, url: str,
             expect_extra=None, **kw) -> tuple[int, dict | str]:
        op = {"i": i, "name": name, "method": method, "url": url}
        self.ops.append(op)
        try:
            r = self.s.request(method, API + url, timeout=30, **kw)
        except Exception as e:  # noqa: BLE001
            self.fail(op, "连接错误", str(e)[:120])
            return 0, ""
        if r.status_code >= 500:
            try:
                body = r.json()
            except Exception:  # noqa: BLE001
                body = r.text[:200]
            self.fail(op, f"HTTP {r.status_code}", str(body)[:200])
        elif r.status_code < 400:
            self.n_2xx += 1
        else:
            self.n_4xx += 1
        if expect_extra:
            expect_extra(op, r)
        return r.status_code, (r.json() if r.status_code < 500 else "")

    def step(self, i: int) -> None:
        roll = self.rng.random()
        if roll < 0.18:                                   # 建用户
            body = self.rand_body_user()
            def chk(op, r):
                if r.status_code == 201:
                    uid = r.json().get("uid")
                    self.created_uids.append(uid)
                    node = 0 if "eijing" in str(body.get("region", "")) else 1
                    self.expect["user"][node] += 1
                    # read-your-writes
                    self.call(op["i"], "ryw-user", "GET", f"/users/{uid}")
            self.call(i, "POST /users", "POST", "/users", json=body, expect_extra=chk)
        elif roll < 0.33:                                 # 建文章
            body = self.rand_body_article()
            def chk(op, r):
                if r.status_code == 201:
                    aid = r.json().get("aid")
                    self.created_aids.append(aid)
                    if body.get("category") == "science":
                        self.expect["article"] = [self.expect["article"][0] + 1,
                                                  self.expect["article"][1] + 1]
                    else:
                        self.expect["article"] = [self.expect["article"][0],
                                                  self.expect["article"][1] + 1]
                    self.call(op["i"], "ryw-article", "GET", f"/articles/{aid}")
            self.call(i, "POST /articles", "POST", "/articles", json=body, expect_extra=chk)
        elif roll < 0.48:                                 # 建阅读
            body = self.rand_body_read()
            def chk(op, r):
                if r.status_code == 201:
                    # 期望账本：按该 uid 用户所在 region 记到对应节点
                    uid = body["uid"]
                    u1 = N1["user"].count_documents({"uid": uid})
                    u2 = N2["user"].count_documents({"uid": uid})
                    if u1:
                        self.expect["read"][0] += 1
                    elif u2:
                        self.expect["read"][1] += 1
                    # uid 在两节点都没有：POST 应已 404，不该走到 201
                    else:
                        self.fail(op, "幽灵read", f"read 插入成功但 uid={uid} 不存在")
            self.call(i, "POST /reads", "POST", "/reads", json=body, expect_extra=chk)
        elif roll < 0.58:                                 # 改用户（含危险的分片键修改！）
            uid = self.rng.choice(([str(self.rng.randint(0, 9999))] * 3)
                                  + (self.created_uids or ["0"]) + ["ghost-uid"])
            body = {}
            if self.rng.random() < 0.25:
                body["region"] = self.rng.choice(REGIONS_OK + REGIONS_BAD)   # 改分片键
            else:
                body[self.rng.choice(["obtainedCredits", "preferTags", "phone"])] = self.rand_str()
            self.call(i, "PUT /users", "PUT", f"/users/{uid}", json=body)
        elif roll < 0.70:                                 # 条件查询
            which = self.rng.random()
            if which < 0.4:
                region = self.rng.choice(REGIONS_OK + REGIONS_BAD + ["Beijing"])
                lim = self.rng.choice([1, 5, 20, 100, 0, -3, 99999])
                self.call(i, "GET /users", "GET", f"/users?region={requests.utils.quote(str(region))}&limit={lim}")
            elif which < 0.8:
                cat = self.rng.choice(CATS_OK + CATS_BAD[:4])
                self.call(i, "GET /articles", "GET", f"/articles?category={requests.utils.quote(str(cat))}&limit=5")
            else:
                uid = self.rng.choice([str(self.rng.randint(0, 9999)), "not-exist", "0"])
                self.call(i, "GET /reads", "GET", f"/reads?uid={uid}&limit=5")
        elif roll < 0.82:                                 # join
            uid = self.rng.choice([str(self.rng.randint(0, 9999))] + (self.created_uids or []) + ["999999"])
            self.call(i, "GET /userreads", "GET", f"/userreads/{uid}?limit=10")
        elif roll < 0.9:                                  # 热门榜
            g = self.rng.choice(["daily", "weekly", "monthly", "yearly", ""])
            self.call(i, "GET /popular", "GET", f"/popular/{g}")
        elif roll < 0.96:                                 # 正文
            aid = str(self.rng.randint(0, 9999))
            self.call(i, "GET /text", "GET", f"/articles/{aid}/text")
        else:                                             # 畸形请求
            m = self.rng.random()
            if m < 0.33:
                self.call(i, "POST bad-json", "POST", "/users",
                          data="{not json", headers={"Content-Type": "application/json"})
            elif m < 0.66:
                self.call(i, "POST array-body", "POST", "/users", json=[1, 2, 3])
            else:
                self.call(i, "GET bad-limit", "GET", "/users?limit=abc")

    # ---------- 主循环 ----------
    def run(self, ops: int, check_every: int, replay_to: int | None) -> None:
        print(f"fuzz: ops={ops} seed={self.seed} check_every={check_every}")
        t0 = time.time()
        for i in range(1, ops + 1):
            self.step(i)
            if check_every and i % check_every == 0:
                self.full_check(self.ops[-1] | {"i": i})
            if replay_to and i >= replay_to:
                break
        self.full_check({"i": ops, "name": "final", "method": "-", "url": "-"})
        print(f"\n===== fuzz 报告 seed={self.seed} =====")
        print(f"操作 {min(ops, replay_to or ops)} 个: 2xx={self.n_2xx} 4xx={self.n_4xx} "
              f"BUG={len(self.fails)} 用时{time.time() - t0:.0f}s")
        for f in self.fails:
            print(f"  - op#{f['op']} {f['name']} [{f['kind']}] {f['detail']}")
        return len(self.fails)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ops", type=int, default=300)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--check-every", type=int, default=100)
    ap.add_argument("--replay", type=int, default=None, help="只跑到第 N 个操作（配合相同 seed）")
    ap.add_argument("--cleanup", action="store_true", help="删除带 _fuzz 标记的测试数据后退出")
    a = ap.parse_args()
    if a.cleanup:
        total = 0
        for db in (N1, N2):
            for coll in ("user", "article", "read"):
                total += db[coll].delete_many({"_fuzz": 1}).deleted_count
        print(f"cleanup: 删除 _fuzz 测试数据 {total} 条")
        return 0
    n = Fuzz(a.seed).run(a.ops, a.check_every, a.replay)
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
