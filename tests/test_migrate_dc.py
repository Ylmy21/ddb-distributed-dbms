"""migrate_dc 全流程单元测试（内存版 meta/db，不需要真实 Mongo）。

覆盖：
  1. 片段拷贝（拓扑保持：science 双副本 -> DC2 双副本）
  2. 对账与目录翻转（fragments 指向 DC2；DC1 节点 role=migrated；stores 翻转）
  3. 重复迁移被节点映射校验拦截
  4. 迁移后 restore 回切可用（rehome 找到 DC2 持有者）

运行: python3 tests/test_migrate_dc.py
"""

from __future__ import annotations

import sys
import types

sys.path.insert(0, "app")

import ddb.ops as ops  # noqa: E402
from ddb.catalog_defaults import (  # noqa: E402
    DC_NODE_MAP, DEFAULT_FRAGMENTS, DEFAULT_NODES,
)


# ---------------- 伪 pymongo 集合/库 ----------------

class FakeColl:
    def __init__(self, name: str):
        self.name = name
        self.docs: list[dict] = []

    def _match(self, doc, flt):
        for k, v in (flt or {}).items():
            if k == "$or":
                if not any(self._match(doc, c) for c in v):
                    return False
                continue
            if k not in doc:
                return False
            val = doc[k]
            if isinstance(v, dict) and "$in" in v:
                if val not in v["$in"]:
                    return False
            elif val != v:
                return False
        return True

    def find(self, flt=None, projection=None):
        return [dict(d) for d in self.docs if self._match(d, flt)]

    def find_one(self, flt=None, **kw):
        for d in self.docs:
            if self._match(d, flt):
                out = dict(d)
                for k in (kw.get("projection") or {}):
                    if kw["projection"][k] == 0:
                        out.pop(k, None)
                if {"_id": 0} == kw.get("projection"):
                    out.pop("_id", None)
                return out
        return None

    def count_documents(self, flt=None):
        return sum(1 for d in self.docs if self._match(d, flt))

    def estimated_document_count(self):
        return len(self.docs)

    def insert_many(self, docs):
        self.docs.extend(dict(d) for d in docs)

    def insert_one(self, doc):
        self.docs.append(dict(doc))

    def delete_many(self, flt=None):
        n = self.count_documents(flt)
        self.docs = [d for d in self.docs if not self._match(d, flt)]
        return types.SimpleNamespace(deleted_count=n)

    def update_one(self, flt, update, upsert=False):
        if "$set" in update:
            for d in self.docs:
                if self._match(d, flt):
                    d.update(update["$set"])
                    return
            if upsert:
                doc = dict(flt)
                doc.update(update["$set"])
                self.docs.append(doc)
        elif "$set" in update:
            raise NotImplementedError

    def update_many(self, flt, update):
        for d in self.docs:
            if self._match(d, flt):
                d.update(update["$set"])

    def drop(self):
        self.docs = []


class FakeDB:
    def __init__(self):
        self.colls: dict[str, FakeColl] = {}

    def __getitem__(self, name):
        if name not in self.colls:
            self.colls[name] = FakeColl(name)
        return self.colls[name]


class FakeMeta:
    """ddb_meta 库（nodes / fragments / stores）。"""

    def __init__(self):
        self.colls = {"nodes": FakeColl("nodes"), "fragments": FakeColl("fragments"),
                      "stores": FakeColl("stores")}

    def __getitem__(self, name):
        return self.colls[name]


# ---------------- 伪 Router ----------------

class FakeRouter:
    def __init__(self):
        self.meta = FakeMeta()
        self.dbs: dict[str, FakeDB] = {}
        self.invalidations = 0
        # 按默认目录初始化
        self.meta["nodes"].insert_many([{"_id": k, **v} for k, v in DEFAULT_NODES.items()])
        self.meta["fragments"].insert_many(
            [{"_id": f"{t}:{i}", "table": t, **f}
             for t, frags in DEFAULT_FRAGMENTS.items() for i, f in enumerate(frags)])

    @property
    def fragments(self):
        return [dict(f) for f in self.meta["fragments"].docs]

    def db(self, node_id):
        if node_id not in self.dbs:
            self.dbs[node_id] = FakeDB()
        return self.dbs[node_id]

    def node_info(self, node_id):
        return self.meta["nodes"].find_one({"_id": node_id}) or {}

    def invalidate_all(self):
        self.invalidations += 1

    def _pick_primary(self, cands):
        return types.SimpleNamespace(close=lambda: None)


# ---------------- 造数据 + 打桩 ----------------

def seed_data(r: FakeRouter):
    """按分片规则给 DC1 节点造数据。"""
    users = ([{"_id": f"u{i}", "id": f"u{i}", "uid": str(i), "region": "Beijing"} for i in range(60)]
             + [{"_id": f"u{i}", "id": f"u{i}", "uid": str(i), "region": "Hong Kong"} for i in range(60, 100)])
    arts = ([{"_id": f"a{i}", "id": f"a{i}", "aid": str(i), "category": "science"} for i in range(45)]
            + [{"_id": f"a{i}", "id": f"a{i}", "aid": str(i), "category": "technology"} for i in range(45, 55)])
    reads = [{"_id": f"r{i}", "id": f"r{i}", "uid": str(i % 100), "aid": str(i % 55)}
             for i in range(500)]
    bereads = [{"_id": f"br{i}", "id": f"br{i}", "aid": str(i), "readNum": 5} for i in range(55)]
    ranks = [{"_id": f"rank:{g}:p", "id": f"rank-{g}-p", "temporalGranularity": g}
             for g in ("daily", "weekly", "monthly")]

    for u in users:
        node = "mongo1a" if u["region"] == "Beijing" else "mongo2a"
        r.db(node)["user"].insert_one(u)
    for a in arts:
        for node in (["mongo1a", "mongo2a"] if a["category"] == "science" else ["mongo2a"]):
            r.db(node)["article"].insert_one(a)
    for rd in reads:
        node = "mongo1a" if int(rd["uid"]) < 60 else "mongo2a"
        r.db(node)["read"].insert_one(rd)
    for br in bereads:
        a = next(a for a in arts if a["aid"] == br["aid"])
        for node in (["mongo1a", "mongo2a"] if a["category"] == "science" else ["mongo2a"]):
            r.db(node)["beread"].insert_one(br)
    for rk in ranks:
        node = "mongo1a" if rk["temporalGranularity"] == "daily" else "mongo2a"
        r.db(node)["popular_rank"].insert_one(rk)


def stub_heavy_parts(copies: list):
    """把真正搬数据/走网络的部分换成内存实现。"""

    def fake_copy(r, table, src, dst, flt):
        moved = 0
        for d in list(r.db(src)[table].docs):
            if r.db(src)[table]._match(d, flt):
                r.db(dst)[table].insert_one(dict(d))
                moved += 1
        copies.append((table, src, dst, moved))
        return moved

    ops._copy = fake_copy
    ops._copy_hdfs_tree = lambda src, dst, root="/ddb": {
        "ok": True, "files": 3, "bytes": 100, "secs": 0.0, "src_files": 3}
    ops._mirror_meta = lambda r, n: {"nodes": 4, "fragments": 11, "stores": 2}
    ops._ensure_dc_indexes = lambda r, nodes: None


def main():
    r = FakeRouter()
    seed_data(r)
    copies: list = []
    stub_heavy_parts(copies)

    # ---- 1) 迁移 ----
    rep = ops.migrate_dc(r, "dc2")
    assert rep["target"] == "dc2"
    assert rep["node_map"] == DC_NODE_MAP

    # 片段全部指向 DC2，拓扑保持
    frags = {(f["table"], f.get("filter", {}).get("region")
              or f.get("filter", {}).get("category")
              or f.get("filter", {}).get("temporalGranularity")
              or f.get("by_user_region")): f["nodes"] for f in r.fragments}
    assert frags[("user", "Beijing")] == ["mongo4a"]
    assert frags[("user", "HongKong")] == ["mongo5a"]
    assert frags[("article", "science")] == ["mongo4a", "mongo5a"], "science 双副本拓扑必须保持"
    assert frags[("article", "technology")] == ["mongo5a"]
    assert frags[("popular_rank", "daily")] == ["mongo4a"]
    assert frags[("popular_rank", "weekly")] == ["mongo5a"]

    # 节点注册表：DC2 active，DC1 migrated（数据保留）
    nodes = {d["_id"]: d for d in r.meta["nodes"].find()}
    assert nodes["mongo4a"]["role"] == "active" and nodes["mongo4a"]["dc"] == "dc2"
    assert nodes["mongo5a"]["role"] == "active"
    assert nodes["mongo1a"]["role"] == "migrated"
    assert nodes["mongo2a"]["role"] == "migrated"

    # stores 翻转
    stores = {d["_id"]: d for d in r.meta["stores"].find()}
    assert not stores["dc1"]["active"] and stores["dc2"]["active"]

    # 数据双份存在（拷贝语义）
    assert r.db("mongo1a")["user"].count_documents({}) == 60
    assert r.db("mongo4a")["user"].count_documents({}) == 60
    assert r.db("mongo5a")["user"].count_documents({}) == 40
    assert r.db("mongo4a")["article"].count_documents({"category": "science"}) == 45
    assert r.db("mongo5a")["article"].count_documents({"category": "science"}) == 45
    assert r.db("mongo5a")["article"].count_documents({"category": "technology"}) == 10
    assert r.db("mongo4a")["read"].count_documents({}) + r.db("mongo5a")["read"].count_documents({}) == 500

    # 拷贝调用覆盖全部（片段, 成员）组合：user 2 + article 3 + read 2 + beread 3 + rank 3
    assert len(copies) == 13, len(copies)

    # ---- 2) 重复迁移被拦截 ----
    try:
        ops.migrate_dc(r, "dc2")
        raise AssertionError("重复迁移应当报错")
    except ValueError as e:
        assert "未映射" in str(e), e

    # ---- 3) restore 回切 ----
    # rehome 会用 DC2 持有者向 DC1 成员回迁 —— 数据 DC1 本就保留（count>0 -> 跳过）
    rep3 = ops.restore_catalog(r)
    frags3 = {(f["table"], f.get("filter", {}).get("region")
               or f.get("filter", {}).get("category")
               or f.get("filter", {}).get("temporalGranularity")
               or f.get("by_user_region")): f["nodes"] for f in r.fragments}
    assert frags3[("user", "Beijing")] == ["mongo1a"]
    assert frags3[("article", "science")] == ["mongo1a", "mongo2a"]
    nodes3 = {d["_id"]: d for d in r.meta["nodes"].find()}
    assert set(nodes3) == {"mongo1a", "mongo2a"}, "DC2 节点应退出注册表"
    assert nodes3["mongo1a"]["role"] == "active"
    stores3 = {d["_id"]: d for d in r.meta["stores"].find()}
    assert stores3["dc1"]["active"] and not stores3["dc2"]["active"]
    assert rep3["restored"] is True

    # 回切后 DC1 数据无损
    assert r.db("mongo1a")["user"].count_documents({}) == 60
    assert r.db("mongo2a")["article"].count_documents({"category": "technology"}) == 10

    print("PASS: migrate_dc full-flow (topology kept, roles, stores flip, "
          "idempotent guard, restore failback)")
    print(f"  copied fragments: {len(copies)} member-pairs; "
          f"hdfs={rep['hdfs']}; secs={rep['secs']}")


if __name__ == "__main__":
    main()
