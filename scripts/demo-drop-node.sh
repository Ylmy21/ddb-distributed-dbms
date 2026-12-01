#!/bin/bash
# O-c 摘除节点演示：drop DBMS2 -> 数据迁移+目录更新 -> 查询照常 ->
# 物理关掉 DBMS2 仍正常 -> 恢复分片 -> rebalance 复位。
# 用法: bash scripts/demo-drop-node.sh   （应用需在 8000 端口运行）
set -u
API=http://127.0.0.1:8000

show_stats() {
  curl -s --max-time 30 $API/stats | D:/anaconda3/python.exe -c "
import json,sys; d=json.load(sys.stdin)
print('    totals:', {k: v for k, v in d['totals'].items()})
for n in d['nodes']: print('   ', n['label'], n['node'], n['collections'])" 2>/dev/null || echo "    stats ERR"
}

echo "=== [1] 摘除前的数据分布 ==="
show_stats

echo "=== [2] 摘除 DBMS2（mongo2a）：迁移独占片段 + 改目录 ==="
curl -s --max-time 120 -X POST "$API/admin/drop-node?node=mongo2a" | D:/anaconda3/python.exe -c "
import json,sys; d=json.load(sys.stdin)
print('    moved:', json.dumps(d.get('moved', {}), ensure_ascii=False))
print('    用时:', d.get('secs'), 's')" 2>/dev/null || echo "    drop ERR"

echo "=== [3] 摘除后的分布（全部在 DBMS1）与查询 ==="
show_stats
curl -s --max-time 10 "$API/users?limit=2" | D:/anaconda3/python.exe -c "import json,sys; print('    /users fan-out count =', json.load(sys.stdin)['count'])" 2>/dev/null
curl -s --max-time 10 "$API/popular/weekly" | D:/anaconda3/python.exe -c "import json,sys; d=json.load(sys.stdin)['data']; print('    /popular/weekly period =', d['period'], 'top1 readNum =', d['items'][0]['readNum'])" 2>/dev/null

echo "=== [4] 物理关掉 DBMS2 容器，验证系统仍可用 ==="
docker stop mongo2a >/dev/null && echo "    docker stop mongo2a 完成"
curl -s --max-time 10 "$API/users?limit=2" | D:/anaconda3/python.exe -c "import json,sys; print('    /users 仍正常, count =', json.load(sys.stdin)['count'])" 2>/dev/null || echo "    查询失败!"
docker start mongo2a >/dev/null && echo "    docker start mongo2a（为演示复位做准备）"

echo "=== [5] 恢复默认分片 + rebalance 清理错位数据 ==="
curl -s --max-time 60 -X POST $API/admin/restore | head -c 80; echo
curl -s --max-time 120 -X POST "$API/admin/rebalance" | D:/anaconda3/python.exe -c "
import json,sys; d=json.load(sys.stdin); print('    rebalance 清理:', json.dumps(d.get('removed', {}), ensure_ascii=False), d.get('secs'), 's')" 2>/dev/null
show_stats
