#!/bin/bash
# O-b 扩容演示：DBMS3(mongo3a) 加入集群，接管 technology 文章+BeRead 片段。
# 过程：起容器 -> 注册+迁移+改目录（一条命令）-> 查询/写入自动路由到新节点 -> 复位。
# 用法: bash scripts/demo-expand.sh
set -u
API=http://127.0.0.1:8000

show_stats() {
  curl -s --max-time 30 $API/stats | D:/anaconda3/python.exe -c "
import json,sys; d=json.load(sys.stdin)
print('    totals:', d['totals'])
for n in d['nodes']: print('   ', n['label'], n['node'], n['collections'])" 2>/dev/null || echo "    stats ERR"
}

echo "=== [1] 扩容前（2 个 DBMS）==="
show_stats

echo "=== [2] 新服务器 DBMS3 上线（docker compose up mongo3a）==="
docker compose -f "$(dirname "$0")/../deploy/docker-compose.yml" up -d mongo3a 2>&1 | tail -1
sleep 4

echo "=== [3] 加入集群并接管 technology 片段（注册+迁移+目录更新+清旧副本）==="
curl -s --max-time 120 -X POST "$API/admin/add-node?node=mongo3a&take=article:technology&take=beread:technology" \
  | D:/anaconda3/python.exe -c "
import json,sys; d=json.load(sys.stdin)
print('    took:', d.get('took'), '| moved:', json.dumps(d.get('moved', {}), ensure_ascii=False))
print('    cleaned:', json.dumps(d.get('cleaned', {}), ensure_ascii=False), '| 用时', d.get('secs'), 's')" 2>/dev/null || echo "    add-node 失败"

echo "=== [4] 扩容后：technology 数据在 DBMS3，查询与写入自动跟随 ==="
show_stats
curl -s --max-time 20 "$API/articles?category=technology&limit=3" | D:/anaconda3/python.exe -c "
import json,sys; d=json.load(sys.stdin); print('    /articles?category=technology -> nodes =', d['nodes'], 'count =', d['count'])" 2>/dev/null
curl -s --max-time 20 -X POST "$API/articles" -H "Content-Type: application/json" \
  -d '{"category":"technology","title":"expansion-test-article","language":"en"}' \
  | D:/anaconda3/python.exe -c "import json,sys; d=json.load(sys.stdin); print('    新增 technology 文章写入节点:', d['nodes'])" 2>/dev/null

echo "=== [5] 复位：恢复默认目录（含数据回迁）+ 安全验证 ==="
curl -s --max-time 180 -X POST $API/admin/restore | D:/anaconda3/python.exe -c "
import json,sys; d=json.load(sys.stdin)
print('    回迁 recovered:', json.dumps(d.get('recovered', {}), ensure_ascii=False))
print('    清理 cleaned:', json.dumps(d.get('cleaned', {}), ensure_ascii=False))" 2>/dev/null
curl -s --max-time 120 -X POST "$API/admin/rebalance" | D:/anaconda3/python.exe -c "
import json,sys; d=json.load(sys.stdin); print('    rebalance 清理:', json.dumps(d.get('removed', {}), ensure_ascii=False))" 2>/dev/null
show_stats
# 安全闸：确认 technology 数据已在 mongo2a 上，才允许删 mongo3a
TECH=$(curl -s --max-time 30 "$API/articles?category=technology&limit=1" | D:/anaconda3/python.exe -c "import json,sys; print(json.load(sys.stdin)['count'])" 2>/dev/null)
if [ "${TECH:-0}" -ge 1 ]; then
  docker rm -f mongo3a >/dev/null 2>&1 && echo "    mongo3a 容器已移除（复位完成，数据安全）"
else
  echo "    !! technology 查询异常，保留 mongo3a 容器以便排查"
fi
