# DDB System Manual — Installation, Configuration, and Operation

> Operation specification for the DDB distributed data center
> (companion to `docs/report.md`). All commands are copy-pasteable.

## 1. Overview

DDB is a "data center" orchestrated with Docker Compose: an application-layer
fragment router (FastAPI), two MongoDB replica sets (DBMS1/DBMS2, each with a
hot standby), HDFS for unstructured payloads, Redis as cache, a web console
with monitoring, and an isolated second data center (DC2) used by the
cross-data-center migration demo. Every routing decision comes from the
metadata catalog (`ddb_meta`), so all node/topology operations are data moves
plus catalog rewrites — no code changes.

| Component | Container(s) | Host port (loopback only) |
|---|---|---|
| DBMS1 (rs0) | mongo1a (P), mongo1b (S), arb1 | 27017, 27019 |
| DBMS2 (rs1) | mongo2a (P), mongo2b (S), arb2 | 27018, 27020 |
| DBMS3 (expansion, O-b) | mongo3a | 27021 |
| DC2 DBMS1 / DBMS2 (O-d) | mongo4a / mongo5a | 27022 / 27023 |
| HDFS DC1 | namenode, datanode | 50070, 50075 |
| HDFS DC2 | namenode2, datanode2 | 50071, 50076 |
| Redis (password auth) | redis | 6379 |
| Application | runs on host: `uvicorn` | 8000 |

## 2. Installation

### 2.1 Prerequisites

- Windows 10/11 with **Docker Desktop (WSL2 backend)**; move the Docker virtual
  disk off C: (Settings → Resources → Disk image location → D:); allocate
  ~16 GB memory. Or Linux with Docker Engine. The final acceptance run used a
  Linux KVM container behind a Docker socket proxy (no named volumes, no host
  port publishing, 1 GiB memory per container): services were reached through
  local 127.0.0.1 port forwards and the DataNode JVM heap was lowered to 256 MB
  (`HADOOP_HEAPSIZE` in the compose override) so uploads would not restart it.
- Python 3.11+ (`python3`; the earlier Windows run used Anaconda).
- ~40 GB free on the data drive (Docker volumes + generated dataset).

### 2.2 Bring up the data center (DC1)

```bash
git clone https://github.com/Ylmy21/ddb-distributed-dbms && cd ddb-distributed-dbms

cd deploy
docker compose up -d            # 10 containers: 2 replica sets + HDFS + Redis
docker ps --format "table {{.Names}}\t{{.Status}}"

# replica sets should show PRIMARY / SECONDARY / ARBITER:
docker exec mongo1a mongosh --quiet --eval "rs.status().members.map(m=>m.name+' '+m.stateStr)"
```

First boot runs `mongo-init` once to initiate `rs0`/`rs1`; it exits after
printing both statuses.

### 2.3 Self-check

```bash
cd ..
python3 scripts/check-env.py
```

Checks Docker, compose services, replica sets, Redis **with the security
section** (unauthenticated PING must be rejected — `[3.5]` two `OK` lines),
HDFS health, and the generated dataset. This output is also the evidence
screenshot for the campus security audit.

## 3. Configuration

- **Ports / topology** — `deploy/docker-compose.yml` (all published ports are
  bound to `127.0.0.1`; do not remove the prefix). DC2 lives in
  `deploy/docker-compose.dc2.yml` (separate network/volumes/ports).
- **Redis password** — `deploy/docker-compose.yml` (`--requirepass`) and
  `app/ddb/config.py` (`REDIS_PASSWORD`); keep both in sync.
- **App connection points** — `app/ddb/config.py`: Mongo candidate URIs,
  Redis URL, WebHDFS. The catalog anchor can be overridden with the
  environment variable `DDB_META_CANDIDATES` (used after a full DC1
  decommission following O-d migration).
- **Fragmentation rules** — `app/ddb/catalog_defaults.py` and
  `loader/catalog.py` (must stay in sync); `restore` resets the live catalog
  from these defaults.
- **Dataset location** — `D:\dbms\generator` (loader reads `.dat` files and
  the `articles/` tree from here, staged into the `gen_data` volume).

## 4. Data Generation and Bulk Load

0. **Synthetic generator** (used for the final run; same table shape, ~0.9 GB):
   `scripts/gen_data.py --out /data --seed 42` writes `user.dat`, `article.dat`,
   `read.dat` (JSONL, epoch-ms timestamps) and 40 507 files under
   `articles/article{aid}/` (1 text + 1–5 images, 5 % videos) — 10 000 users
   (6 024 Beijing / 3 976 Hong Kong), 10 000 articles (4 526 science), 1 M reads
   over 116 days.
1. Or run the course data generator locally (10 G default; 50 G/100 G differ
   only in the video-article ratio) — produces the same three `.dat` files and
   `articles/article{aid}/…`.
2. Stage the data into the shared volume and load:

```bash
cd deploy
docker compose --profile loader up -d --no-deps loader-stage
docker cp /path/to/generator/user.dat     loader-stage:/data/
docker cp /path/to/generator/article.dat  loader-stage:/data/
docker cp /path/to/generator/read.dat     loader-stage:/data/
docker cp /path/to/generator/articles     loader-stage:/data/
docker compose --profile loader stop loader-stage

# smoke first (200 users / 200 articles / 5 K reads + 20 articles' files):
docker compose --profile loader run --rm loader python load.py --smoke
# full load (~30 min, HDFS ~30 K files, 1 M reads in ~8 s):
docker compose --profile loader run --rm loader python load.py
```

The loader is idempotent (`--no-drop` to keep existing data): it routes rows
per the fragment matrix (science articles double-written), uploads payloads
to HDFS across articles with `HDFS_UPLOAD_WORKERS` threads (default 32; use 16
on a 1 GiB container), creates indexes, and prints a reconciliation summary
(expected totals per node — 10/10 checks must pass).

If a DataNode restarts mid-load (or the container's writable layer is reset),
the NameNode can keep file entries whose blocks are gone. `loader/repair_hdfs.py`
compares the HDFS tree with the files implied by `article.dat` and re-uploads
missing or truncated files (add `--all` to re-upload the whole tree):

```bash
docker compose --profile loader run --rm loader python repair_hdfs.py --dry-run
docker compose --profile loader run --rm loader python repair_hdfs.py --all --workers 16
docker exec namenode hdfs fsck /ddb/articles -files   # expect Status: HEALTHY
```

## 5. Running the Application

```bash
cd app
pip install -r requirements.txt
python3 -m uvicorn ddb.main:app --host 127.0.0.1 --port 8000
```

- Console: <http://127.0.0.1:8000/> (query tabs, popular ranking, monitoring)
- Swagger: <http://127.0.0.1:8000/docs>

## 6. Daily Operation

| Task | Command |
|---|---|
| Query users (routed / fan-out) | `GET /users?region=Beijing&limit=20` / `GET /users` |
| One user | `GET /users/{uid}` |
| Insert user (auto-shards by region) | `POST /users` body `{"uid":"…","region":"Beijing",…}` |
| Update user (shard keys immutable) | `PUT /users/{uid}` body `{"name":"…"}` |
| Query articles / one article | `GET /articles?category=science` / `GET /articles/{aid}` |
| Article text from HDFS | `GET /articles/{aid}/text` |
| Reads of a user (routed via user's region) | `GET /reads?uid=5` |
| Distributed join | `GET /userreads/{uid}` |
| Populate Be-Read (idempotent rebuild) | `POST /admin/populate-beread` |
| Compute daily/weekly/monthly ranks | `POST /admin/compute-ranks` |
| Top-5 popular with details | `GET /popular/daily` (also weekly/monthly) |
| Data location / totals | `GET /stats` |
| Health | `GET /health` |

Monitoring is automatic (2 s sampling, 15 min ring): open the console's
**监控** tab — live QPS/ops chart, per-node role/replica lag/collections, HDFS
capacity, Redis hit rate, and the live fragment allocation matrix.

## 7. Advanced Features (Demo Scripts)

All scripts assume the app runs on port 8000. Each is reversible and safe to
re-run; they print timing evidence for the report.

### 7.1 O-a — hot standby failover

```bash
bash scripts/demo-failover.sh
```

Kills mongo1a (primary); the replica set elects mongo1b, the router re-probes
and serves queries after ~10 s; restarting mongo1a returns it to the set.

### 7.2 O-c — drop a DBMS

```bash
bash scripts/demo-drop-node.sh
```

Drops DBMS2: exclusively-owned fragments migrate (440 K docs ≈ 10.8 s),
replica fragments just re-point; queries keep working even with DBMS2's
container stopped; `restore` + `rebalance` bring back the default layout.

### 7.3 O-b — scale-out

```bash
bash scripts/demo-expand.sh
```

DBMS3 (mongo3a) joins and takes over the `technology` fragments (≈ 0.9 s);
inserts/queries follow the new catalog; restore re-homes data back and the
container is removed only after a safety check.

### 7.4 O-d — cross-data-center migration

```bash
bash scripts/demo-migrate-dc.sh
# quick variant (single article's files instead of the full HDFS tree):
HDFS_PREFIX=/ddb/articles/article1 bash scripts/demo-migrate-dc.sh
```

Sequence: start DC2 (independent stack) → `POST /admin/migrate-dc` (registers
the DC2 node profiles, copies every fragment with replica topology preserved,
rebuilds indexes, streams the HDFS tree, verifies counts, then atomically
flips the catalog; DC1 keeps its data) → queries, inserts, article-text, and
monitoring are served by DC2 → stop both DC1 DBMS containers to prove
independence → `POST /admin/restore` flips back in seconds → DC2 stack is torn
down (`down -v`).

On a host where restarting a container resets its writable layer (the KVM
proxy used for the final run), do **not** stop the DC1 DBMS containers: prove
independence by removing the DC1 port forwards, restarting the app with
`DDB_META_CANDIDATES=mongodb://127.0.0.1:27022/?directConnection=true` (the
mirrored catalog on DC2), and verifying that queries, joins and article text
still succeed from DC2. Restore the forwards and the default meta candidates
before `POST /admin/restore`.

Direct API: `POST /admin/migrate-dc?skip_hdfs=true` (structured data only) or
`?hdfs_prefix=/ddb/articles/article1` (subtree); `GET /admin/stores` shows
which data center is active.

**Decommissioning DC1 completely** (optional, beyond the demo): the migration
mirrors `ddb_meta` to DC2 (mongo4a). Restart the app with
`DDB_META_CANDIDATES=mongodb://127.0.0.1:27022/?directConnection=true` and the
catalog itself is served from DC2; then `docker compose down` the DC1 stack.

## 8. Evaluation Benchmarks

```bash
python3 scripts/bench.py                  # E1–E4 (~2 min)
python3 scripts/bench.py --with-aggregate # + E5 pipelines
```

Writes `docs/evaluation-results.md` (+ `.json`) with routed-vs-fan-out
latency, cache miss/hit effect, join latency, insert throughput, and
aggregation timings — paste these tables into the report's evaluation section.
Runs only against the default 2-node layout and cleans its `bench-` test rows.

## 9. Robustness Testing

```bash
python3 scripts/fuzz.py --ops 300 --seed 42
python3 scripts/fuzz.py --ops 300 --seed 42 --replay 187   # replay to op #187
```

Random valid/invalid API operations with independently recomputed routing
expectations; any 5xx or invariant violation is a bug. Fixes: B1 invalid shard
keys, B2 shard-key mutation, B3 spelling variants, B4 half-written science
replica when an `aid` already exists in the other category's fragment. With
those fixed, 1600 ops (seed 42) run with zero findings.

Quick endpoint conformance (needs the stack up):

```bash
python3 tests/test_api.py   # 15 checks: routing, dedup, join, replica, cache, HDFS text
```

## 10. Teammate Access (SSH tunnel)

Services listen only on the host's loopback. The teammate tunnels through a
restricted local account (`docs/teammate-access.md`): no shell
(`PermitTTY no`, `ForceCommand sleep`), port 22 open to the campus network
only, all DB ports reachable exclusively inside the tunnel. Rotate the
password with `scripts/setup-ssh-teammate.ps1` if it is suspected leaked.

## 11. Troubleshooting

| Symptom | Fix |
|---|---|
| `check-env.py`: replica set missing SECONDARY | wait ~30 s after first `up`; re-run `mongo-init`: `docker compose up mongo-init` |
| HDFS Web UI 50070 unreachable | `docker logs namenode`; first format takes ~1 min; check `hadoop.env` mounted |
| App: `connection closed` to Mongo | replica set failover in progress; the endpoint retries once — check `/health` |
| Article text 502 | datanode port publishing or the store registry (`GET /admin/stores`); after `skip_hdfs` migration, text is intentionally absent on DC2 |
| Loader: `read 引用了不存在的 uid` | load `user.dat` first (the loader does this by default) |
| Windows console mojibake | scripts already force UTF-8 output; use Windows Terminal |
| Port conflict 27xxx/5xxxx | another compose project is up; `docker compose ls` and `down` it |

## 12. Teardown / Reset

```bash
# stop everything, keep data volumes:
cd deploy && docker compose down && docker compose -f docker-compose.dc2.yml down

# full wipe (data + HDFS + DC2):
docker compose down -v && docker compose -f docker-compose.dc2.yml down -v

# reset only the runtime catalog (topology/roles/stores) to defaults:
curl -X POST http://127.0.0.1:8000/admin/restore
curl -X POST http://127.0.0.1:8000/admin/rebalance
```
