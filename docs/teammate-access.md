# 队友接入指南（SSH 隧道）

服务全部只监听机主的 127.0.0.1，队友通过 SSH 隧道"借用"机主的本地端口访问，全程加密，不暴露任何服务端口。

## 0. 拿密码

账号 `ddbmate`，密码在机主项目目录的 `teammate-ssh-credentials.txt`（已 gitignore，不入库）。
**请通过安全渠道传输**（当面 / 加密 IM），不要发群聊。

## 1. 建立隧道（在校园网内任意机器）

```bash
ssh -N -L 27017:127.0.0.1:27017 `
       -L 27018:127.0.0.1:27018 `
       -L 27019:127.0.0.1:27019 `
       -L 27020:127.0.0.1:27020 `
       -L 6379:127.0.0.1:6379 `
       -L 50070:127.0.0.1:50070 `
       -L 8000:127.0.0.1:8000 `
       ddbmate@59.66.17.110
```

- `-N`：不开 shell，只做转发（该账号也拿不到 shell，只能转发）
- 输入密码后窗口挂住不动就是正常的，**别关**
- 想后台挂着：加 `-f` 参数

## 2. 隧道建立后，本机可用

| 服务 | 队友本机地址 | 认证 |
|---|---|---|
| DBMS1 主（rs0） | `mongodb://localhost:27017/?directConnection=true` | 暂无账号（仅隧道内可达）|
| DBMS2 主（rs1） | `mongodb://localhost:27018/?directConnection=true` | 同上 |
| DBMS1/2 备节点 | 27019 / 27020 | 同上 |
| Redis | `redis://:<密码>@localhost:6379/0` | 有密码（见 compose）|
| HDFS Web UI | http://localhost:50070 | 无（仅隧道内可达）|
| 课程 App（运行时） | http://localhost:8000/docs | — |

## 3. 安全说明（为什么这样设计）

- `ddbmate` 是**非管理员**专用账号，sshd 配置：`PermitTTY no` + `ForceCommand sleep` —— 拿不到命令执行
- 防火墙 22 端口**仅放行校园网段 59.66.0.0/16**（后续可收窄到你的固定 IP）
- 所有 DB 服务保持 127.0.0.1 绑定 + CampusFix 入站阻断，隧道走环回不经过公网
- 密码怀疑泄露 → 机主重跑 `scripts/setup-ssh-teammate.ps1`（会轮换密码，需管理员）

## 4. 常见问题

- **连不上**：确认和机主在同一校园网；确认机主电脑开机且 Docker Desktop 在运行（`docker compose ps` 看容器）
- **想要自己的完整环境**：clone 仓库后看 README「快速启动」+ 数据生成流程，本机跑一套
