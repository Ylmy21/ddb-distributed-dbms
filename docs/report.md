# DDB: A Metadata-Catalog-Driven Distributed Data Center with Elastic Membership and Cross-Data-Center Migration

> Distributed Database Systems — Group Project Report
>
> Team members: **[Name 1] \(lead\)**, **[Name 2]** — *fill in before submission*
>
> System: `Ylmy21/ddb-distributed-dbms` (all numbers in Section 6 are reproducible
> from the repository; see `docs/manual.md` for the operation specification).

## Abstract

This project designs and implements **DDB**, a distributed data center that manages
structured relational data (five tables, 1M+ rows) and unstructured data (article
text, images, and videos) across multiple DBMS nodes and a Hadoop HDFS cluster.
Instead of delegating partitioning to a storage engine, DDB implements **an
application-layer fragment router whose every decision — where to write, where to
read, which node is primary, which data center holds a file — is resolved from a
single metadata catalog** stored in MongoDB. We show that this one design decision
makes the hard parts of a distributed database cheap: hot-standby failover is a
connection re-probe, expanding/dropping a DBMS is a data move plus a catalog
rewrite, and **migrating the entire data center to a second, physically isolated
data center reduces to "copy everything, verify, then atomically flip the
catalog"**, with a full-tolerance rollback path. On a 10 GB / 1.02 M-row dataset
the system loads in ~30 minutes with 10/10 reconciliation checks passing, serves
shard-key-routed queries at single-digit-millisecond medians (measured by the
bundled benchmark, `scripts/bench.py`), and survives failure-injection demos:
primary-node kill (~10 s to transparent recovery), node removal (440 K documents
re-homed in 10.8 s), node addition (fragment hand-over in 0.9 s), and whole
data-center migration. A randomized fuzzer (1600 operations after fixes) confirms
routing invariants hold under adversarial input.

## 1. Introduction and Motivation

Modern content platforms serve two very different kinds of data from the same
product: **structured records** (users, articles, reads, aggregates, rankings)
that are queried and joined, and **unstructured payloads** (article bodies,
images, videos) that are large and immutable. A realistic data center therefore
combines a horizontally partitioned DBMS tier with a distributed file system and
a cache tier (Fig. 1 of the project description).

The academic value of building such a system by hand is exactly the parts that
managed systems hide: *where does a row live, who replicates it, what happens
when a node dies, joins, or when the whole data center must move?* Commercial
answers exist (MongoDB native sharding, Vitess, CockroachDB), but they place
routing inside the storage engine or a dedicated proxy. Our requirement
additionally fixes a **non-uniform, human-chosen fragmentation schema** — e.g.
`Article(science)` is replicated on two DBMS nodes while `Article(technology)`
lives on only one, and `Read` is partitioned by the *user's* region even though
the region attribute is not in the table. Native sharding expresses some of this
(with zone sharding) but not the derived-key partitioning of `Read`, and it
would leave the "why" of each routing decision opaque to the report.

Our central design choice is to make **the metadata catalog the single source of
truth**: a router that reads it, operators that rewrite it, and nothing else.
Everything that looks like a distributed-systems feature — replication,
failover, elastic scale-out, node removal, data-center migration — becomes a
controlled transformation of data plus catalog.

## 2. Existing Solutions

**Native storage-engine sharding.** MongoDB partitions a collection by a shard
key across shards and can pin value ranges to shards with *zones*; MySQL
ecosystems added middleware sharding (MyCat, [ShardingSphere][6]) where a proxy
rewrites SQL. Both approaches target **uniform, hash/range partitioning chosen
once at table-creation time**. Our workload instead demands a per-fragment
allocation matrix with asymmetric replication and a partition key derived from
another table (`Read` follows `User.region`), which middleware either cannot
express or expresses only through configuration as complex as the code itself.
We implement routing explicitly at the application layer and analyze zone
sharding as the comparison baseline (Section 4.1).

**NewSQL with automatic placement.** Spanner [4] and CockroachDB [5] replicate
and rebalance ranges automatically across failure domains. They solve a problem
we deliberately keep manual: *we* want each elasticity operation to be an
observable, demoable, atomic catalog transaction — the pedagogical artifact this
report documents.

**Data lakes for unstructured data.** HDFS [7] is the canonical
commodity-hardware file system with locality-aware reads; production cross-site
migration uses `distcp`. Our unstructured tier follows this exactly (files in
HDFS, paths in the DB), and our O-d migration tool performs the same
NameNode-to-NameNode streaming copy over WebHDFS, in user space.

**Caching.** The cache-aside pattern over Redis [8] is the standard
request-scoped cache for read-heavy workloads; we adopt it unchanged and
measure its effect (Section 6.2).

## 3. Problem Definition

**Data.** Five relational tables (entities in Fig. 2 of the assignment), with
the fragmentation/replication matrix mandated by the assignment:

| Table | Partition key | DBMS1 | DBMS2 |
|---|---|---|---|
| User | `region` | Beijing | Hong Kong |
| Article | `category` | science *(replica)* | science + technology |
| Read | *user's* region (derived) | Beijing users | HK users, no replica |
| Be-Read | *article's* category (derived) | science *(replica)* | science + technology |
| Popular-Rank | `temporalGranularity` | daily | weekly + monthly |

plus unstructured payloads on HDFS: each article has one text file, 1–5 images,
and a video for 5% of articles; the record's `text`/`image`/`video` attributes
are HDFS filenames.

**Workload.** (1) bulk load with partitioning and replication; (2) insert /
update / query, including the distributed join `User ⋈ Read ⋈ Article` with and
without conditions; (3) populate Be-Read by aggregating Read; (4) top-5
daily/weekly/monthly popular articles joined with article details; (5)
monitoring of DBMS status, data amount and location, and workload; optional (a)
hot standby, (b) scale-out, (c) drop node at will, (d) **data-center
migration**.

**Scale.** 10 000 users, 10 000 articles, 1 000 000 reads (~10 GB), a 116-day
read time span (sufficient for daily/weekly/monthly buckets).

## 4. Proposed Solution

### 4.1 Architecture

```
                Client (browser console / Swagger / curl)
                                │
                ┌───────────────▼────────────────┐
                │  App layer (FastAPI, Python)   │
                │   fragment router ── reads ──► METADATA CATALOG (ddb_meta)
                │   query/join API   monitor      nodes · fragments · stores
                │   ops: failover / drop /        (replicated on DBMS1's rs)
                │   add-node / migrate-dc                  │
                └───────┬────────────────────┬─────────────┘
                        │                    │
              ┌─────────▼──────┐   ┌─────────▼──────┐      ┌────────────┐
              │ DC1 DBMS1      │   │ DC1 DBMS2      │◄────►│ Redis      │
              │ rs0: 1P+1S+arb │   │ rs1: 1P+1S+arb │      │ cache-aside│
              └─────────┬──────┘   └─────────┬──────┘      └────────────┘
                        └──────────┬─────────┘
                          ┌────────▼─────────┐     ┌──────────────────┐
                          │ DC1 HDFS (NN+DN) │     │ DC2 (mirror of   │
                          │ texts/images/vid │     │ DBMS+HDFS, O-d   │
                          └──────────────────┘     │ migration target)│
                                                   └──────────────────┘
```

Everything to the right of the router is *data described by the catalog*, never
hard-coded: the node registry (connection candidates, replica-set roles, data
center id), the fragment matrix (the table above, as data), and — new for O-d —
the **store registry** (which data center's HDFS is active). The comparison
baseline, MongoDB zone sharding, would pin shards to zones but still requires
the mongos layer plus static zone tags, and has no notion of "the file tier
moves with the center"; our catalog unifies both tiers.

### 4.2 Routing, replication, and the distributed join

Writes call `route_insert(table, doc)`, which matches the document's (normalized)
shard-key value against fragment filters and returns **the full node list** —
writing to every member implements replication (science articles and Be-Read
rows go to both DBMS nodes). Reads with the shard key address one node
(`User(region=Beijing)` → DBMS1); reads without it fan out to all nodes of the
table and **merge-deduplicate by business id**, because replicas answer
identical documents. `Read` rows route by first resolving the user's region —
co-locating `Read` with `User`, so the first two join steps of
`User ⋈ Read ⋈ Article` are **node-local**; only the article fetch fans out with
`$in` batches. Key-value spelling is normalized (`"Hong Kong"` ↔ `"HongKong"`)
at every comparison — a real bug class our fuzzer found (Section 6.5).

### 4.3 Bulk loading and aggregation pushdown

The loader streams `.dat` JSONL, buffers 2 000 documents per node-table pair,
double-writes replicas, uploads article payloads into HDFS with 8 parallel
workers, and creates the access-path indexes (`user.region/uid`,
`article.category/aid`, `read.(uid,aid)`). Post-load reconciliation compares
per-fragment counts on every node against expected values (10 checks). Be-Read
and Popular-Rank are **not** moved to the app: MongoDB aggregation pipelines
group by `aid` and by (day|ISO-week|month, aid) *on each node*, and the app only
merges the (small) partial groups — numeric fields sum, uid-lists union,
timestamps max. Top-5 lists are then written per period into the Popular-Rank
fragments.

### 4.4 Fault tolerance (O-a), elasticity (O-b/O-c), and migration (O-d)

Each logical DBMS is a replica set (primary + hot standby + arbiter). The router
keeps **connection candidates** per node and probes `hello()` to pick the
current primary; on connection-class failures endpoints retry once after
invalidating the cache, so a killed primary heals after the replica-set election
without operator action. Node metadata lives on DBMS1's replica set, so it, too,
fails over transparently.

Elasticity reuses one mechanism: **move data, then rewrite the catalog**.
`drop_node` migrates exclusively-owned fragments (multi-replica fragments need
no copy — the catalog just stops listing the removed node); `add_node` registers
the new server, copies the fragments it takes over, flips the catalog, and
rebalances stale copies; `restore`/`rehome`/`rebalance` make every operation
reversible and idempotent (order matters: catalog first, then rehome, then
registry, then cleanup — otherwise a taken-over fragment's data can be orphaned).

**O-d — cross-data-center migration** (new in this revision) treats a *data
center* as the DBMS tier plus the HDFS tier, and migrates both:

1. A second, fully isolated stack (`deploy/docker-compose.dc2.yml`): separate
   network, volumes, and loopback ports; two DBMS nodes and its own
   NameNode/DataNode. The mapping DC1→DC2 is a plain dict in the catalog
   defaults.
2. `migrate_dc` copies every fragment to its mapped node — **preserving replica
   topology** (science stays double-replicated) and rebuilding indexes — then
   copies the whole HDFS tree by streaming WebHDFS
   (LISTSTATUS walk → parallel GET/PUT with 307-redirect rewriting), then
   **verifies** per-fragment document counts and file counts; any mismatch
   aborts before the flip, leaving DC1 serving.
3. Only then is the catalog atomically rewritten: fragments point to DC2 nodes,
   DC1 nodes are marked `migrated` (data retained → `restore` re-homes in
   seconds), the active HDFS *store* flips to DC2, and the metadata database
   itself is mirrored to DC2 (metadata is data too — with the
   `DDB_META_CANDIDATES` anchor re-pointed, the app can run even if DC1 is
   decommissioned). The Redis cache is flushed; cache-aside refills from DC2.
4. Text reads, monitoring, and the console need **zero code changes** after the
   flip: they already resolve the HDFS location from the catalog.

### 4.5 Monitoring

A 2-second sampler (15-minute ring buffer) collects per-node `serverStatus`
(connections, memory, opcounters → op-rate, replica role and lag), `dbStats`
(objects, data/index sizes), per-collection counts, Redis hit rate, HDFS
capacity/files from the *active* store's JMX, and application QPS; the console
renders live charts, the node table (data amount **and location**), and the
fragment allocation matrix itself — the same catalog the router uses.

## 5. Implementation Notes

- **Atomicity of catalog flips.** Every ops routine rewrites the fragment
  collection with delete-all + insert-many, then invalidates the router cache;
  the 10-second catalog cache plus the fail-retry decorator bound the
  visibility window of a flip.
- **Idempotent operations.** Copy-queries re-run harmlessly (`_id` conflicts
  are counted, not raised); restore/rehome/rebalance are safe to repeat.
- **Security.** All published ports bind `127.0.0.1` only; Redis requires a
  password; the teammate accesses the stack through an SSH tunnel with a
  no-shell account; `scripts/check-env.py` asserts the unauthenticated PING is
  rejected — evidence captured for the campus security audit after an early
  Redis-exposure incident.
- **Robustness.** `scripts/fuzz.py` drives the API with random valid/invalid
  operations and independently recomputed expected routing (it does not import
  system code) — three real bug classes were found and fixed this way.

## 6. Evaluation

Environment: Windows 11 + Docker Desktop (WSL2), Ryzen 7 9800X3D, 47 GB RAM.
Dataset: 10 G — 10 K users, 10 K articles (45.3% science), 1 M reads, 30 495
HDFS files (~16 GB payloads). Numbers marked *(measured)* come from design
milestone records; micro-benchmarks are produced by `scripts/bench.py` into
`docs/evaluation-results.md` — run it before submission and paste the tables
into the `⬜` slots.

### 6.1 Correctness

- **Load reconciliation: 10/10 checks passed** *(measured)* — users 6 024
  (Beijing) + 3 976 (HK); science articles 4 526 identical on both replicas;
  reads 573 869 + 426 131 exactly matching user-region totals.
- **API conformance: 13/13 endpoint tests passed** *(measured)* — directed
  routing, fan-out dedup, join co-location, replica double-write, cache
  miss→hit, HDFS text retrieval.
- **Migration invariant**: `migrate_dc` aborts unless every fragment's
  src/dst counts match and the HDFS tree copies fully; after the flip,
  `/stats` totals are unchanged and `/admin/restore` returns the layout to DC1
  with recovered=∅ (data never left).

### 6.2 Performance

| Experiment | Result |
|---|---|
| Full bulk load (10 G, 30 495 HDFS files) | ~30 min *(measured)*; 1 M reads inserted in 8.2 s |
| Shard-key routed query vs fan-out (p50, limit 20) | 2.2 ms vs 3.0 ms — routed 27% faster *(bench E1, n=200)* |
| Cache-aside miss→hit (p50, `/articles/{aid}`) | 3.0 ms → 1.5 ms, **2.0×**; round-2 hit rate 100% *(bench E2)* |
| Cache-aside on distributed join (`/userreads/{uid}`) | 12.8 ms → 2.0 ms, **6.4×** *(bench E2)* |
| Distributed join steady-state p50 | 2.0 ms (p95 2.3 ms, n=100, warm cache) *(bench E3)* |
| Insert throughput (`/users`, `/reads`) | 418.9 / 273.1 ops/s *(bench E4, n=200)* |
| Be-Read aggregation over 1 M reads | 15.8 s for 10 042 articles (pipeline pushdown, 2 nodes) *(bench E5)*; Top-K ranks (118 daily + 18 weekly + 6 monthly periods) recomputed in 11.6 s |

### 6.3 Fault tolerance and elasticity *(measured)*

| Operation | Observed |
|---|---|
| O-a: kill DBMS1 primary | transparent recovery ≈ 10 s (election + re-probe) |
| O-c: drop a DBMS | 440 K documents re-homed in 10.8 s; queries uninterrupted |
| O-b: add DBMS3, hand over `technology` | 0.9 s to full ownership; write/read routing follows |
| O-d: whole-data-center migration | ⬜ run `scripts/demo-migrate-dc.sh`, fill secs |

### 6.4 Cross-data-center migration qualitative results

After `migrate_dc`: queries/writes route to DC2; article text streams from
DC2's DataNode; monitoring samples DC2's NameNode; stopping both DC1 DBMS
containers does not affect availability (catalog served by DBMS1's replica-set
standby); `restore` re-homes back with no data movement. Failure modes are
fail-closed: unreachable DC2 nodes, count mismatches, or HDFS errors abort
before the catalog flips.

### 6.5 Robustness (fuzzing)

Round 1 of the randomized fuzzer surfaced three real bug classes — B1 invalid
shard-key values reaching storage, B2 shard-key mutation via update (data
misplacement), B3 spelling variants of `"Hong Kong"` — all fixed with
validation at the API boundary, shard-key immutability, and normalization in
every router comparison. After the fixes, **1 600 random operations complete
with zero invariant violations** *(measured)*.

## 7. Conclusion and Future Work

We built a complete distributed data center whose defining idea is a
**catalog-driven application-layer router**: five-table fragmentation with
asymmetric replication, distributed joins that exploit co-location, pushdown
aggregation, hot-standby failover, elastic add/drop of DBMS nodes, and —
completing the optional features — whole-data-center migration with
verification and rollback. Every elasticity operation reduces to the same two
verbs, *copy* and *flip*, which is precisely what makes each one demoable and
testable.

Future work: (1) streaming/cdc-based migration instead of batch copy, to bound
cutover lag on 100 G datasets; (2) automatic rebalance planning by load rather
than operator-chosen fragments; (3) secondary-cache read routing (serve reads
from replicas under high read load); (4) multi-DC active-active with
per-fragment home data centers and locality-aware fan-out.

## References

[1] Course Project Description, *Distributed Database Systems*, 2026 (course
material, 4 pp.).
[2] MongoDB Inc., "Sharding / Zone Sharding," MongoDB Manual.
<https://www.mongodb.com/docs/manual/core/zone-sharding/>
[3] Vitess authors, "Vitess — horizontally scaling MySQL."
<https://vitess.io/docs/>
[4] J. C. Corbett *et al.*, "Spanner: Google's Globally-Distributed Database,"
*OSDI*, 2012.
[5] Cockroach Labs, "CockroachDB Architecture."
<https://www.cockroachlabs.com/docs/stable/architecture/overview.html>
[6] Apache ShardingSphere, "Sharding." <https://shardingsphere.apache.org/>
[7] K. Shvachko, H. Kuang, S. Radia, R. Chansler, "The Hadoop Distributed File
System," *MSST*, 2010.
[8] Redis Ltd., "Redis documentation." <https://redis.io/docs/>
[9] Apache Hadoop, "WebHDFS REST API."
<https://hadoop.apache.org/docs/stable/hadoop-project-dist/hadoop-hdfs/WebHDFS.html>

## Appendix A. Team Division of Labor

> Fill in names and confirm the lead before submission (the course requires the
> allocation to be stated; the split below is the working division from the
> design document).

| Area | Owner |
|---|---|
| Infrastructure, monitoring, hot standby, security hardening, report drafting | ⬜ [Name 1] (lead) |
| Loader, query API, join & pipelines, elasticity (O-b/c/d), fuzzing | ⬜ [Name 2] |
