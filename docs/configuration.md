# 配置分层与本机隔离

**仓库只保存安全默认值和示例。** Pi 的发布令牌、订阅、服务器地址、个人路径、数据库和消息历史都不需要放进仓库。日常改代码、测试或切换分支不会改动这些文件。

## 优先级

由低到高：`config/config.default.json` → 本机 `config.local.json` → 同目录的 `.env` → 进程环境变量。Pi 仍兼容旧的用户目录 `config.json`，它在 `config.local.json` 之前读取。不从 Pi 会话的当前项目目录自动读取 `.env`。进程环境变量只读取列出的配置键，文件里的内容不会执行，也不会写入进程环境。

| 组件 | 仓库外的本机目录 | 对外模板 |
| --- | --- | --- |
| Pi 发布扩展 | `~/.pi/agent/tomato-pimessage`（或当前 Pi Agent 目录）；可用 `TOMATO_PIMESSAGE_CONFIG_DIR` 覆盖 | `config/pimessage.example.json`；`npm run init:pi` 会在用户目录创建禁用的 `config.local.json`，不覆盖旧文件 |
| 自托管服务及管理 CLI | Windows：`%LOCALAPPDATA%/TomatoPiMessageServer`；其他系统：`$XDG_CONFIG_HOME/tomato-pimessage-server`，未设置时为 `~/.config/tomato-pimessage-server`；可用 `TOMATO_PIMESSAGE_SERVER_CONFIG_DIR` 覆盖 | `config/server.example.json` |
| Windows / 网页收件箱 | 一次配对后保存在系统用户目录；Windows 为 `%LOCALAPPDATA%/TomatoPiMessage`，订阅使用当前用户的 DPAPI | 不从 `.env` 导入收件令牌，不与发布令牌混用 |

[`.env.example`](../.env.example) 列出了可用的环境变量。只取对应组件需要的行，写入该用户目录的 `.env` 或通过系统服务注入，不要把真实值填回原模板。布尔值用 `true` / `false`（或 `1` / `0`）。启用 Pi 发布必须显式配置有效 HTTPS 地址和发布令牌；覆盖成不同服务器时不会继承旧地址的令牌，请在同一或更高层明确提供对应令牌。没有配置时默认不发送消息、项目名或正文。

## 运行数据

独立服务默认把数据库放在系统用户数据目录：Windows 为 `%LOCALAPPDATA%/TomatoPiMessageServer/data`；其他系统为 `$XDG_STATE_HOME/tomato-pimessage-server`，未设置时为 `~/.local/state/tomato-pimessage-server`。在本机覆盖文件中可设置绝对 `dataDir`，或者设置绝对 `dbPath` 指定文件；也可用 `TOMATO_PIMESSAGE_DATA_DIR` 或 `TOMATO_PIMESSAGE_DB` 注入。较高层只设置数据目录时，不沿用较低层的数据库文件路径。服务和管理 CLI 必须用相同覆盖值。Docker 使用现有命名卷，详见[部署](deployment.md)。收件箱配对凭据、已读缓存、Pi 待发队列和本机心跳仍各自留在用户目录。

## 提交前检查

```sh
# 可选：只在当前仓库启用提交检查，不改全局 Git 设置。
git config --local core.hooksPath .githooks

# 审计工作文件：忽略未跟踪的本地配置，但不会跳过已经被 Git 跟踪的文件。
python -B scripts/audit_release.py
# 审计实际暂存的内容（包括 git add -f 的文件）。
python -B scripts/audit_release.py --staged
# 发布时检查明确的提交，不拿工作目录代替发布快照。
python -B scripts/audit_release.py --ref HEAD
```

尽量只暂存要发布的文件。`.gitignore` 只是防误传，不能删除已经被跟踪的内容或历史里的凭据。审计不代替人工审查；发现真实凭据已公开时应立即撤销或轮换。Git 提交作者、提交者、邮箱也会随公开历史发布，须用适合公开的身份。发布前检查 GitHub 的 Secret scanning 和 Push protection 状态。
