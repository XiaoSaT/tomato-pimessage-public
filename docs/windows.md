# Windows 原生收件箱与桌面直达

## 启动和后台通知

1. 安装带 Tk 的 Python 3.9+。在项目目录运行 `python -B scripts/web_inbox.py pair`，填写服务器 HTTPS 地址和专用配对码。如果同一 Windows 用户已配对网页版，直接使用已有订阅。
2. 运行 `pythonw.exe -B apps/windows/native_inbox.py`。如果使用 Windows Python Launcher，可运行 `pyw -3 -B apps/windows/native_inbox.py`；也可用自己安装目录下的 `pythonw.exe` 绝对路径。
3. 第一次同步的历史不会弹横幅。后续新消息通过 Windows 通知提醒，仅显示项目和状态，不显示正文。消息窗口的「测试提醒」只检查本机通知，不访问服务器。
4. 如果没有横幅，检查「设置 → 系统 → 通知」和勿扰。原生通知和浏览器通知可以分别关闭，以免重复提醒。

原生窗口关闭后，同一登录会话的单个后台进程仍每约 12 秒拉取一次，不注册开机启动；退出 Windows 后停止。需要立刻停止时，在任务管理器中启用“命令行”列，仅结束参数含 `apps\windows\native_inbox.py --watch` 的对应进程。暂停通知只停横幅，消息还会同步。

程序在当前用户注册 `tomato-pimessage-inbox:` 协议以打开本机消息详情，不接受外部传入的命令、路径或服务器地址。点击通知时，如果收件箱仍开着，就恢复原窗口并选中对应消息；窗口已关闭才新开一个。开始菜单和「桌面直达」面板打开同一个收件箱。若 Windows 阻止窗口切到前台，任务栏会提示，不会另开窗口。移动仓库后，重新打开原生窗口并发一次测试提醒以更新注册。卸载时可关闭进程，再按需移除当前用户下的 `Software\Classes\tomato-pimessage-inbox`、`Software\Classes\AppUserModelId\TomatoPiMessage.NativeInbox` 注册项及 `%LOCALAPPDATA%\TomatoPiMessage` 数据目录。服务器订阅需另行撤销。

## 迁移到另一个仓库或工作目录

- 已有配对、原生已读状态和通知开关保存在 `%LOCALAPPDATA%\TomatoPiMessage`，不随仓库移动；Pi 发布配置也在 Pi 的用户目录下，不在仓库中。移动同版本代码时保留这些目录，不需要把凭据或缓存复制到项目里。
- 如果 Pi 以本地包路径注册，移动后在新路径重新注册，并清理失效的旧注册。只在空闲会话中输入 `/reload`，也可新开 Pi 会话。新的命令入口为 `/pimessage status` 和 `/pimessage test`。
- 网页默认使用 `127.0.0.1:8788`。若要保留已有书签，可在确认旧进程已退出后用 `python -B scripts/web_inbox.py serve --port <旧端口>`。浏览器的已读标记和通知开关与原生收件箱独立，使用不同端口或不同应用版本时不要假设会自动同步。
- 准备公开 GitHub 仓库时，只发布源代码和示例配置。旧部署脚本、私有备份、令牌、运行产物和真实消息截图应留在仓库外（`.gitignore` 不会移除已提交的数据）。公开前审计待发布的提交；本项目不自带旧版安卓产物。
- 给开始菜单或桌面快捷方式换图标时，在快捷方式属性中选择仓库的 `apps/windows/app.ico`。图标以 `apps/web/icon.svg` 为源；修改后可用装有 Playwright 和 Chrome 的开发环境运行 `python -B scripts/build_windows_icon.py` 重新生成。

## 桌面直达

- 在 Pi 用户配置设 `windowsJump: true`，重新加载 Tomato PiMessage。在 Windows Terminal 中保持对应 Pi 会话打开。可在发送者使用唯一的 Pi 会话名来消除重名。
- 原生消息列表和详情均有「桌面直达」，也可在列表按 `Ctrl+Enter`。通知点击先打开详情；仅显式点击跳转时才尝试切换桌面。
- 助手用新鲜的本机心跳、进程创建时间、项目/会话哈希和终端标题哈希定位窗口。会话不在本机、已退出、重复或标题不匹配时拒绝跳转。不读终端正文、不发送键盘命令、不启动已关闭的会话，不从网页暴露桌面控制。
- 私有 Shell COM 接口仅在 **Windows 11 25H2 build 26200** 启用。在其他版本可以收消息，但不尝试跨桌面；系统更新后请复测。终端隐藏标签、自定义标题、窗口权限不一致或窗口固定到所有桌面都可能限制定位。即使桌面已切换，Windows 也可能阻止软件把终端置顶。
