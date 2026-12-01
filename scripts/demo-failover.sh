#!/bin/bash
# O-a 热备容错演示：杀掉 DBMS1 主节点 -> 副本集自动切主(mongo1b) ->
# 中间件重选连接 -> 查询恢复 -> 重启旧主 -> 回归副本。
# 用法: bash scripts/demo-failover.sh        （需 docker + 应用在 8000 端口运行）
set -u
API=http://127.0.0.1:8000

probe() {
  local h u
  h=$(curl -s --max-time 8 $API/health | D:/anaconda3/python.exe -c "import json,sys;d=json.load(sys.stdin);print(d['mongo1'].get('via') or d['mongo1'].get('ok'))" 2>/dev/null || echo ERR)
  u=$(curl -s --max-time 8 "$API/users?region=Beijing&limit=1" | D:/anaconda3/python.exe -c "import json,sys;print(json.load(sys.stdin)['count'])" 2>/dev/null || echo ERR)
  printf "  %s  DBMS1经=%-28s 查询count=%s\n" "$(date +%H:%M:%S)" "$h" "$u"
}

echo "=== [1] 正常状态 ==="
probe

echo "=== [2] 模拟 DBMS1 主节点(mongo1a)宕机 ==="
docker stop mongo1a >/dev/null && echo "  docker stop mongo1a 完成，等待副本集选举 + 中间件重选..."
for i in $(seq 1 15); do sleep 2; probe; done

echo "=== [3] 旧主恢复，回归副本 ==="
docker start mongo1a >/dev/null && echo "  docker start mongo1a 完成..."
for i in $(seq 1 8); do sleep 2; probe; done

echo "=== [4] 副本集最终状态 ==="
docker exec mongo1a mongosh --quiet --eval "rs.status().members.map(m=>m.name+'='+m.stateStr).join(' ')"
