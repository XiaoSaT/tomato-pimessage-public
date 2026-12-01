# Tomato PiMessage

Pi 编程助手的自托管消息通知。Pi 回到可输入状态，或等待你确认时，可把状态送到**本地网页收件箱**和 **Windows 原生收件箱**。Windows 版还可以从消息跳回发出它的 Pi 终端标签及虚拟桌面。

- **网页**：未读、待处理、搜索和浏览器通知。页面只监听回环地址，关闭页面后不再轮询。
- **Windows**：原生通知、离线消息缓存和「桌面直达」。关闭窗口后，后台监听仍可收消息。跨虚拟桌面跳转限 Windows 11 25H2（内部版本 26200），其他版本仍可使用原生收件箱。
- **Pi 扩展与通知服务器**：服务器地址、配对方式和数据目录都由部署者决定；没有预置账号或公共服务。默认不发送；启用后默认不发送正文、目录名或会话名。不开放远程执行或批准接口。

## 1. 部署服务器

见 [自托管部署](docs/deployment.md)。你需要一个可由客户端验证的 HTTPS 地址，例如 `https://notify.example.com/pi-notify/`。示例域名不能直接使用。

在自己的服务主机生成**发布令牌**和**一次性配对码**。以下以 Docker Compose 为例（本地 Node 命令也见部署文档）：

```sh
docker compose -f deploy/compose.yml exec notify npm run admin -- publisher "My Pi"
docker compose -f deploy/compose.yml exec notify npm run admin -- pair "My inbox"
```

令牌或配对码只在受信任的本地管理终端显示。不要发到聊天、工单、截图或项目目录。配对码 10 分钟内有效，只能用一次。

## 2. 配置 Pi

使用近版 Pi（支持 `agent_settled`、`ui_prompt_start` / `ui_prompt_end`），Node.js 24（至少 24.22.1）。

```sh
npm ci
npm run build
npm run init:pi
```

编辑命令显示的用户配置 `~/.pi/agent/tomato-pimessage/config.local.json`（旧 `config.json` 继续有效；实际位置取决于 Pi 配置目录）。真实配置留在用户目录，不用改仓库中的模板。覆盖顺序、进程环境变量和公开检查见[配置分层与本机隔离](docs/configuration.md)：

| 字段 | 如何填写 |
| --- | --- |
| `url` | 你自己的 HTTPS 服务地址；可填域名或完整的 `/pi-notify/` 地址 |
| `token` | 管理端生成的发布令牌；不能用配对码或订阅令牌代替 |
| `enabled` | 准备好后改为 `true` |
| `summaryLength` | 默认 `0`，不发正文。需要预览时可设为 1–500 |
| `includeLabels` | 默认 `false`，不发项目和会话名称 |
| `computer` | 自定义电脑别名，默认 `Pi`；不读取主机名 |
| `windowsJump` | 用 Windows 桌面跳转时设为 `true`；仅写本机匹配用的哈希 |

从仓库根目录试用（不注册全局扩展）：
```sh
pi -e ./packages/pi-extension/src/index.ts
```
确认后若希望永久使用，执行 `pi install "<本仓库的绝对路径>"`。新开 Pi 或空闲时输入 `/reload`。配置路径可用 `TOMATO_PIMESSAGE_CONFIG_DIR` 覆盖；若 Windows 启动器和 Pi 使用不同环境，需在两个进程中指向同一目录。

Pi 命令：`/pimessage status`、`/pimessage test`（发送不对应真实会话的合成提醒）、`/pimessage off` / `on`（本会话）、`/pimessage mute-project`（这个项目的所有本机 Pi 会话）。

## 3. 配对并打开收件箱

需要 Python 3.9+；两个收件箱在同一台电脑、同一系统用户下共用一个只读订阅。

```sh
python -B scripts/web_inbox.py pair
```

在终端输入 HTTPS 地址和一次性配对码。配对码输入不回显。后续正常启动不需要配对码、SSH 或服务器管理权限。

| 使用场景 | 命令 |
| --- | --- |
| 浏览器收件箱 | `python -B scripts/web_inbox.py serve`，打开 [本地收件箱](http://127.0.0.1:8788/) |
| 静默启动浏览器收件箱 | `python -B scripts/background.py pimessage-web python -B scripts/web_inbox.py serve` |
| Windows 原生收件箱 | PowerShell：`pythonw.exe -B apps/windows/native_inbox.py`，或 `pyw -3 -B apps/windows/native_inbox.py` |

网页收件箱可手动开启浏览器通知，点击通知进入消息详情。Windows 通知点击后也会进入对应详情，在列表或详情点击 **「桌面直达」**（也可 `Ctrl+Enter`）。已退出的会话、其他电脑的消息、重名或找不到终端时不会猜测跳转。Windows 使用 Python 自带的 Tk；部署和兼容限制见 [Windows 使用说明](docs/windows.md)。

`/pimessage test` 可验证到收件箱的链路，但不能验证桌面跳转。跳转请用同机仍在运行的真实 Pi 会话产生一条提醒再测试。服务器返回 accepted 只代表服务端已保存，不代表客户端已收到。

## 开发验证

```sh
npm ci
npm run typecheck
npm test
python -m pip install -r requirements-test.txt
npm run test:e2e
python -B -m unittest discover -s scripts/tests -v
python -B apps/web/tests/browser_smoke.py
python -B -m unittest discover -s apps/windows/tests -v
npm run audit:release
```

TLS/WSS 测试只用回环和临时证书；设 `PI_HOST_DIR` 为已安装 Pi 的包根目录可附加宿主加载测试。浏览器测试需要安装 Chrome；Windows 图形测试需活动桌面，桌面切换逻辑用模拟对象测试，不改变当前桌面。

[配置隔离](docs/configuration.md) · [隐私](docs/privacy.md) · [协议](docs/protocol.md) · [本地验证](docs/verification.md) · [第三方说明](THIRD_PARTY_NOTICES.md)
