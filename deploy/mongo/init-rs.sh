#!/bin/bash
# 等待全部 mongod 可连接后，初始化 rs0 / rs1（若尚未初始化）
set -u

wait_ping() {
  local host=$1 i=0
  until mongosh --host "$host" --quiet --eval "db.adminCommand('ping')" >/dev/null 2>&1; do
    i=$((i+1))
    if [ $i -gt 60 ]; then echo "timeout waiting $host"; return 1; fi
    sleep 2
  done
}

init_rs() {
  local host=$1 rsid=$2 m1=$3 m2=$4 arb=$5
  mongosh --host "$host" --quiet --eval "
    try {
      rs.status();
      print('$rsid already initialized');
    } catch (e) {
      rs.initiate({_id: '$rsid', members: [
        {_id: 0, host: '$m1', priority: 2},
        {_id: 1, host: '$m2', priority: 1},
        {_id: 2, host: '$arb', arbiterOnly: true}
      ]});
      print('$rsid initiated');
    }"
}

for h in mongo1a mongo1b arb1 mongo2a mongo2b arb2; do
  wait_ping "$h" || exit 1
done

init_rs mongo1a rs0 mongo1a:27017 mongo1b:27017 arb1:27017
init_rs mongo2a rs1 mongo2a:27017 mongo2b:27017 arb2:27017

sleep 5
echo "--- rs0 ---"; mongosh --host mongo1a --quiet --eval "rs.status().members.map(m=>m.name+' '+m.stateStr)"
echo "--- rs1 ---"; mongosh --host mongo2a --quiet --eval "rs.status().members.map(m=>m.name+' '+m.stateStr)"
echo "init-rs done"
