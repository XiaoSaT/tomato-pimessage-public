# 自托管部署

## Docker Compose + HTTPS

在你自己管理的主机上，从仓库根目录运行：

```sh
docker compose -f deploy/compose.yml up -d --build
curl -fsS http://127.0.0.1:3080/pi-notify/healthz
```

HTTP 后端默认只映射到主机的 `127.0.0.1:3080`。可用环境变量或 Compose 的 `--env-file` 指向仓库外文件，设置 `TOMATO_PIMESSAGE_HTTP_PORT`（反代需对应修改）。SQLite 放在 Compose 的命名卷，不用挂载现有应用、签名目录或账户文件。

将**自己的**域名解析到该主机。在主机上使用任意支持 HTTPS 和 WebSocket 的可信反代，例如主机上的 Caddy：

```sh
export TOMATO_PIMESSAGE_DOMAIN=notify.example.com  # 换成你的域名
caddy run --config deploy/Caddyfile.example --adapter caddyfile
```

示例适用于反代运行在同一台主机上；容器化反代的 `127.0.0.1` 不等于主机，请自行接入专用私有网络，不要公开明文后端。正式运行可交由操作系统服务管理。使用既有 HTTPS 反代时，保留 `/pi-notify/` 路径、转发 Authorization，并转发 WebSocket Upgrade。在客户端可访问的位置验证 `https://你的域名/pi-notify/healthz`。健康检查不会验证已配对或收到消息。

服务端默认不信任转发的客户端 IP，因此经同一个反代来的请求可能共享限流配额。不要关闭 TLS 校验或把凭据塞进 URL。

## 不使用 Docker

```sh
npm ci
npm run build
npm start
npm run admin -- publisher "My Pi"
npm run admin -- pair "My inbox"
```

默认只监听 `127.0.0.1:3000`。进程可用 `TOMATO_PIMESSAGE_SERVER_HOST`、`TOMATO_PIMESSAGE_SERVER_PORT` 覆盖（仍兼容 `HOST`、`PORT`）。数据库默认在用户数据目录，可配置 `TOMATO_PIMESSAGE_DATA_DIR`，或设 `TOMATO_PIMESSAGE_DB` 指向绝对文件路径；详见[配置分层](configuration.md)。管理 CLI 必须和服务使用同一配置。Windows 自行部署需为数据目录设置仅服务运行账户可访问的 ACL。

如果旧的独立服务使用仓库内的 `data/notify.db`，停服后先做一致性备份并迁到仓库外，再为服务和 CLI 设置同一绝对路径；新默认值不会自动迁移或覆盖旧数据。现有 Compose 命名卷路径不变。

## 凭据与数据

- 管理端为本机命令，不是 HTTP 管理接口。Compose 下使用 `docker compose -f deploy/compose.yml exec notify npm run admin -- <命令>`。
- `publisher [名称]` 创建只能发送的令牌；`pair [名称]` 生成只能兑换一次的订阅配对码。
- `list` 列出身份和撤销状态；`revoke <ID>` 撤销已生成的令牌。遗失发布令牌时撤销旧身份、生成新的。
- 同一服务器上的所有有效订阅都能读到该实例保留的通知。不同信任组单独部署，不要当作多租户服务。
- 对 SQLite 做一致性备份，并限制数据与备份的读取权限；备份不应进 Git。Compose 删除容器不应删除卷，除非你明确要清除所有服务器数据。
