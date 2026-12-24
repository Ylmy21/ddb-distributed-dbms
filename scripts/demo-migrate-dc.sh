#!/bin/bash
# O-d 跨数据中心迁移演示：DC2（第二套 compose 栈）上线 ->
# 全部片段 + HDFS 文件树迁移过去 -> 目录翻转，查询/正文读取由 DC2 服务 ->
# 关掉 DC1 的 DBMS 依然可用 -> restore 秒级回切 -> DC2 栈下线。
# 用法: bash scripts/demo-migrate-dc.sh   （应用需在 8000 端口运行）
# 快速模式（跳过 HDFS 大文件搬运）: HDFS_PREFIX=/ddb/articles/article1 bash scripts/demo-migrate-dc.sh
set -u
API=http://127.0.0.1:8000
DC2=deploy/docker-compose.dc2.yml

show_stats() {
  curl -s --max-time 30 $API/stats | python3 -c "
import json,sys; d=json.load(sys.stdin)
print('    totals:', d['totals'])
for n in d['nodes']: print('   ', n['label'], n['node'], n['collections'])" 2>/dev/null || echo "    stats ERR"
}

echo "=== [1] 迁移前：数据中心1（DBMS1/DBMS2）服务全部数据 ==="
show_stats

echo "=== [2] 启动数据中心2（独立网络 + 独立端口：mongo4a/5a + namenode2/datanode2）==="
docker compose -f "$(dirname "$0")/../$DC2" up -d 2>&1 | tail -2
echo "    等待 DC2 的 HDFS NameNode 就绪..."
for i in $(seq 1 20); do
  sleep 3
  code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 4 "http://127.0.0.1:50071/jmx" 2>/dev/null || echo 000)
  [ "$code" = "200" ] && { echo "    NameNode2 就绪 (${i}x3s)"; break; }
done

echo "=== [3] 执行跨中心迁移：片段拷贝 + HDFS 文件树搬运 + 对账 + 目录翻转 ==="
EXTRA=""
[ -n "${HDFS_PREFIX:-}" ] && EXTRA="?hdfs_prefix=${HDFS_PREFIX}"
curl -s --max-time 3600 -X POST "$API/admin/migrate-dc${EXTRA}" | python3 -c "
import json,sys; d=json.load(sys.stdin)
if 'detail' in d: print('    迁移失败:', d['detail']); sys.exit(1)
print('    node_map:', json.dumps(d.get('node_map', {})))
print('    moved:', json.dumps(d.get('moved', {}), ensure_ascii=False))
h = d.get('hdfs', {})
if h.get('skipped'): print('    hdfs: skipped')
else: print('    hdfs: {} files, {} bytes, {}s'.format(h.get('files'), h.get('bytes'), h.get('secs')))
print('    meta_mirror:', json.dumps(d.get('meta_mirror', {})), '| redis_flushed:', d.get('redis_flushed'))
print('    总用时:', d.get('secs'), 's')" 2>/dev/null || echo "    migrate-dc 失败（详见应用日志）"

echo "=== [4] 迁移后：查询/写入/正文读取全部由 DC2 服务 ==="
show_stats
curl -s --max-time 20 "$API/users?region=Beijing&limit=2" | python3 -c "
import json,sys; d=json.load(sys.stdin); print('    /users?region=Beijing -> nodes =', d['nodes'], 'count =', d['count'])" 2>/dev/null
AID=$(curl -s --max-time 20 "$API/articles?limit=1" | python3 -c "import json,sys; print(json.load(sys.stdin)['data'][0]['aid'])" 2>/dev/null)
curl -s --max-time 30 "$API/articles/$AID/text" | python3 -c "
import json,sys; d=json.load(sys.stdin); print('    /articles/$AID/text 从 DC2 的 HDFS 读回，前60字:', d['text'][:60].replace(chr(10),' '))" 2>/dev/null
curl -s --max-time 20 "$API/admin/stores" | python3 -c "
import json,sys; d=json.load(sys.stdin); print('    活跃 HDFS 存储 ->', d['active'].get('_id'), d['active'].get('webhdfs'))" 2>/dev/null

echo "=== [5] 物理验证：关掉 DC1 的两个 DBMS，已迁移的系统依然可查询 ==="
if [ "${SKIP_STOP:-0}" = "1" ]; then
  echo "    跳过（SKIP_STOP=1）：当前环境下停容器会重置可写层并丢数据；"
  echo "    改为撤掉 DC1 端口转发 + 让应用读 DC2 镜像目录（见 docs/manual.md 7.4）"
else
  docker stop mongo1a mongo2a >/dev/null && echo "    docker stop mongo1a mongo2a 完成"
  for i in 1 2 3 4 5; do
    sleep 2
    C=$(curl -s --max-time 15 "$API/users?limit=2" | python3 -c "import json,sys; print(json.load(sys.stdin)['count'])" 2>/dev/null || echo ERR)
    printf "    %ss 后 /users fan-out count = %s\n" "$((i*2))" "$C"
  done
  docker start mongo1a mongo2a >/dev/null && echo "    docker start mongo1a mongo2a（DC1 复位为 migrated 备用）"
fi

echo "=== [6] 回切：目录翻转回 DC1（拷贝语义，数据本就保留，秒级）==="
curl -s --max-time 600 -X POST $API/admin/restore | python3 -c "
import json,sys; d=json.load(sys.stdin)
print('    recovered:', json.dumps(d.get('recovered', {}), ensure_ascii=False))
print('    cleaned:', json.dumps(d.get('cleaned', {}), ensure_ascii=False))" 2>/dev/null
show_stats
curl -s --max-time 20 "$API/admin/stores" | python3 -c "
import json,sys; d=json.load(sys.stdin); print('    活跃 HDFS 存储 ->', d['active'].get('_id'), d['active'].get('webhdfs'))" 2>/dev/null

echo "=== [7] 关闭数据中心2（卷一并删除，可反复演示）==="
docker compose -f "$(dirname "$0")/../$DC2" down -v 2>&1 | tail -1
echo "    O-d 演示完成。"
