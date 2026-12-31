# 浏览器工具与 Open Browser Use 接入

两个平台的 [sync.py 采集入口](../../README.md#命令行采集) 使用 Playwright CLI 启动的专用 Edge 会话。首次运行请按[抖音](../../douyin/QUICKSTART.md#可见-edge-启动)或[小红书](../../xiaohongshu/README.md#分批续采)的步骤登录。

本文其余章节介绍可选的 Open Browser Use 扩展，适用于扩展连通性测试和抖音的 `edge_collect.py` 入口。上游版本为 **1.1.0 / Windows x64**。[无界面小样](../../docs/headless-browser-validation-20261117.md) · [抖音登录和评论实测](../../docs/headed-login-profile-and-viewport-20261118.md)

## 当前优先路线：Edge

不需要选择或登录 Google 账户。扩展安装在浏览器的“个人资料”中；应选择平时已经登录抖音、小红书的那个 Edge 个人资料。浏览器同步账号与网站登录账号是两件事，无需为使用本工具开启同步。

在该 Edge 窗口打开 `edge://extensions`，开启开发者模式，点击“加载解压缩的扩展”，选择：

```text
.\runtime\open-browser-use\1.1.0\extension-ready
```

核对扩展为 **Open Browser Use 1.1.0**，ID 为 `pnbmoicbkopffjjgfgfglopechaiemkp`。本阶段只在一个 Edge 个人资料中加载即可。

微软文档说明，Windows 上的 Edge 支持 Native Messaging，并可回退读取 Chrome 的原生主机注册位置；本机上一步已经完成该主机注册。因此先复用已注册组件，不改写浏览器偏好文件、不强制安装扩展，也不额外修改注册表。

上游 1.1.0 的浏览器个人资料枚举未包含 Edge，因此不能把其 `--browser edge` 当作已经支持。仓库新增了兼容入口：从运行时 `active.json` 取得实际 socket 和主机 PID，只在存在一个活动主机、且 Windows 父进程链确认浏览器为 `msedge.exe` 时使用该连接。拒绝自动回落到 Chrome；不读取 Cookie、浏览器个人资料文件或扩展存储。

```powershell
# Edge 连通检查
& '.\.venv\Scripts\python.exe' -X utf8 `
  '.\scripts\browser\probe.py' --browser edge

# 连接成功后才执行：本地页面截图、页面点击和桌面状态对照
& '.\.venv\Scripts\python.exe' -X utf8 `
  '.\scripts\browser\probe.py' --browser edge --smoke

# 项目本地 CLI 的 Edge 入口；后续网页任务要使用自己的 session-id
& '.\.venv\Scripts\python.exe' -X utf8 `
  '.\scripts\browser\obu.py' ping --browser edge --session-id webrobot-edge-check
```

兼容入口目前仅处理**一个活动主机/一个已连接个人资料**，不支持 Edge 多个人资料自动识别，也不接受额外的 `--profile`。多个浏览器或个人资料同时连接时停止，不擅自选择。`obu.py` 的这一兼容入口与上游 EXE 直接调用不同。

用户加载扩展后，2026-11-17 17:04:12 的实际探测返回 `pong`，原生主机父进程核对为 `msedge.exe`。17:09 的本地页面测试取得首张截图并完成页面点击，但点击后的第二张截图超时；记录显示 Edge 当时处于最小化状态。用户选择先记录该限制，不继续调整窗口。详见 [Edge 实测记录](../../docs/browser-use-edge-validation-20261117.md)。

## 当前状态

- 官方 Windows CLI 已下载，发行包 SHA-256 与 GitHub Release 公布值相符，`version` 返回 `1.1.0`。
- 已注册 Chrome Native Messaging Host，并准备带稳定 key 的扩展目录。
- 用户已在 Edge 加载扩展，单主机连接已实际验证。
- 本地测试页首张截图成功：3302 × 1891、80,249 字节，PNG 完整解码并经实际查看；页面坐标点击使计数器从 0 变为 1。对应截图与点击前后的系统鼠标位置、前台窗口句柄均未变化。
- 最小化状态下的第二次截图发生 10 秒超时。**最小化连续截图未通过，普通窗口被遮挡的条件尚未测试。**窗口最小化与被其他窗口遮挡分别记录；不将二者混为同一种后台条件。
- 20:08 在当前 Edge 配置中新开抖音作者主页，经页面内接口实际取得 18 条作品和一条作品的 9 条一级评论；未重新登录或导出 Cookie。该结果只证明接口样本可取得，不单独证明登录身份，也不代表全量采集完成。见 [Edge 抖音样本验证](../../douyin/docs/edge-validation-20261117.md)。
- 现有内置浏览器采集与本接入并存；没有迁移 Cookie，没有更改抖音、小红书采集脚本，也没有建立定时任务。

## 组件关系

```text
Agent / WebRobot
  -> 本仓库 CLI 入口（obu.py）
  -> 官方 open-browser-use.exe
  -> 本机 Native Messaging Host
  -> 所选浏览器的 Open Browser Use 扩展
  -> 已登录的网页标签：CDP 截图、页面输入与接口读取
```

页面内输入与 Windows 系统鼠标输入是不同路径。本轮本地页面截图、点击前后未观察到系统鼠标或前台窗口变化；这不保证其他窗口条件或任意网站行为完全相同。Edge 单主机实际连接已验证，连续截图与平台采集仍有未验收项目。

## 安装与复现

从仓库根目录执行。脚本只使用 Python 标准库；当前已有 `.venv`，也可使用自己安装的 Python 3.10+。其他机器须把示例路径改为实际仓库位置。

```powershell
& '.\.venv\Scripts\python.exe' -X utf8 `
  '.\scripts\browser\install.py' --register
```

脚本从官方 Release 获取锁定版本，校验两个原始 ZIP 的 SHA-256，解压 CLI，再调用官方 `setup --zip --browser chrome --no-open`。原始 ZIP 保留；上游为安装准备的带 key ZIP 使用单独文件。

安装器产生：

| 位置 | 用途 |
| --- | --- |
| `runtime/open-browser-use/1.1.0/bin/` | 官方 CLI |
| `runtime/open-browser-use/1.1.0/extension-ready/` | 用户在 Chrome 加载的带 key 扩展 |
| `%LOCALAPPDATA%/OpenBrowserUse/native-host/` | 上游创建的稳定主机入口 |
| `%LOCALAPPDATA%/OpenBrowserUse/NativeMessagingHosts/` | 上游创建的主机清单 |
| `HKCU/Software/Google/Chrome/NativeMessagingHosts/com.ifuryst.open_browser_use.extension` | Chrome 查找主机清单的注册项 |

上游 `setup` 可能调用已有的 `npx skills update open-browser-use -g -y`；本机这次输出报告刷新了已有的 open-browser-use skill。本仓库没有另行修改 Codex 配置，也没有全局修改 PATH。

**Chrome 备选路线：**如明确决定使用 Chrome，在目标个人资料中打开 `chrome://extensions`，开启开发者模式，点击“加载已解压的扩展程序”，选择：

```text
.\runtime\open-browser-use\1.1.0\extension-ready
```

扩展名称应为 **Open Browser Use**，版本 **1.1.0**，ID 为 `pnbmoicbkopffjjgfgfglopechaiemkp`。现有 ChatGPT 扩展与本扩展不同。安装、启用及权限确认由用户操作；不通过改写浏览器偏好文件或强制安装策略跳过确认。无需为这一步关闭现有浏览器。

## 连通性与本地页面验收

```powershell
# 仅检查真实扩展连接，不读取用户网页或 Cookie。
& '.\.venv\Scripts\python.exe' -X utf8 `
  '.\scripts\browser\probe.py'

# 连通后：只在新建的本地测试页截图、点击计数器，最后关闭自己的测试标签。
& '.\.venv\Scripts\python.exe' -X utf8 `
  '.\scripts\browser\probe.py' --smoke
```

多个连接目标存在时须显式提供 `--browser chrome --profile 'Default'` 等实际选择，不自动切换用户配置。查看目标：

```powershell
& '.\.venv\Scripts\python.exe' -X utf8 `
  '.\scripts\browser\obu.py' profiles --connected --json
```

验证记录位于 `runtime/browser-use-validation/<时间>/report.json`；每个截图阶段成功后分别产生 `before.png`、`after.png`，失败时可能只有前者。连接为零返回码为 2；运行异常返回码为 1。结果按阶段记录，不用单个总状态代替全部验收；记录总状态为失败时，仍需核对其中已通过与未通过的具体阶段。

`probe.py --smoke` 的范围：

1. 使用独立 session，新建自己的本地 HTTP 测试标签；不操作现有用户标签。
2. `Page.captureScreenshot` 从网页渲染结果取得 PNG，不能代替实际查看图片是否正常。
3. 对已知测试按钮检查显示尺寸及命中位置，发送 CDP 坐标点击，核对计数器从 0 变为 1；不点击测试页中的隐藏链接。
4. 以只读 Windows API 记录截图、点击前后系统鼠标位置和前台窗口句柄；不发送原生鼠标输入，不激活或调整 Windows 窗口。用户同时移动鼠标或切换应用会影响读数。
5. 仅在枚举到一个所选浏览器窗口时，记录其是否非最大化，以及五个命中测试点是否被其他窗口覆盖。该检查不代表逐像素遮挡证明，也不代表多窗口、最小化、锁屏或任意应用支持。
6. 最后只清理当前 session 的测试标签，保留 JSON 和图片证据。

**登录复用须单独验收：**在选定浏览器个人资料中由用户登录目标网站，再对该配置中已登录的公开内容做读取测试。优先使用现有已登录的 Edge 个人资料。Codex 内置浏览器、Edge 与 Chrome 的登录状态不会因安装本扩展而自动迁移。本地计数器通过不能证明平台登录复用、评论完整性或跨日无人值守。

## 采集器如何接入

平台侧继续负责账号核对、作品与评论分页、终止条件、去重、媒体下载及失败记录。此目录只负责浏览器连接、截图和页面交互入口。后续可将目前在内置浏览器中运行的采集逻辑接到同一 CDP 通道；本轮没有改写平台请求签名或加入模拟指纹、鼠标噪声、验证码自动解答。

每次实际任务使用独立 `--session-id`，先列出标签再选择或认领，只读取当前任务相关公开内容。验证码、会话失效和请求错误单独记录，保留断点，不能记为空结果。

## 来源

- [上游项目](https://github.com/iFurySt/open-browser-use)
- [固定发行版 v1.1.0](https://github.com/iFurySt/open-browser-use/releases/tag/v1.1.0)
- [上游接入 Skill](https://github.com/iFurySt/open-browser-use/blob/v1.1.0/skills/open-browser-use/SKILL.md)
- [上游安装说明](https://github.com/iFurySt/open-browser-use/blob/v1.1.0/skills/open-browser-use/references/installation.md)
- [Microsoft Edge Native Messaging 文档](https://learn.microsoft.com/en-us/microsoft-edge/extensions/developer-guide/native-messaging)
- 上游采用 MIT 许可；源码与原始媒体不纳入本接入的 Git 内容。
