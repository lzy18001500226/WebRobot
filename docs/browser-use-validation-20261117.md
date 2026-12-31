# Open Browser Use 接入验证：2026-11-17

本文保留安装及早期未连接阶段的记录。用户加载 Edge 扩展后的最新实测结果见 [Edge 实测记录](browser-use-edge-validation-20261117.md)：单连接、本地首张截图和页面点击成功，最小化状态下第二张截图超时；连续截图及平台登录复用仍未验收。

## 目标与边界

在 `仓库根目录` 中接入可独立于 Codex 使用的浏览器执行器，并分别验证截图、页面输入、桌面焦点和目标网站登录复用。现有内置浏览器采集仍保留；此次未运行全账号采集、转写或定时任务。

## 已取得证据

| 项目 | 观察结果 |
| --- | --- |
| 上游发行版 | `iFurySt/open-browser-use v1.1.0`，官方 Windows amd64 ZIP |
| CLI ZIP | 3,766,203 字节；SHA-256 `4a75cf4a258d8631e281dad586047d97134001b0fb9a19338a7c618c482ae3e2` |
| 原始扩展 ZIP | 37,586 字节；SHA-256 `1f092e384740a0b192de70720fe3661fb0d4a6abaf84a3ddf14af71968868de4` |
| CLI 启动 | `version` 实际返回 `1.1.0` |
| Native Messaging Host | 上游 `setup --zip --browser chrome --no-open` 注册完成；清单与实际入口文件存在 |
| 稳定主机入口 | `%LOCALAPPDATA%/OpenBrowserUse/native-host/open-browser-use.exe` 与项目安装的 EXE 哈希一致 |
| keyed 扩展 | 已准备 `runtime/open-browser-use/1.1.0/extension-ready/`；从 manifest key 推导出的 ID 为 `pnbmoicbkopffjjgfgfglopechaiemkp`，与原生主机允许的 origin 一致 |
| 独立安装入口 | `install.py` 的下载校验、解压及 CLI 版本检查已执行；原生注册通过上述官方命令执行 |
| 初次连接探测 | 2026-11-17 13:44:43 +08:00，连接目标数为 **0**，状态 `extension_not_connected` |
| Python 静态检查 | 新增的 `install.py`、`obu.py`、`probe.py` 均通过 `py_compile` |
| 桌面观测辅助函数 | 实际运行成功：能够只读取得系统鼠标位置、前台句柄、Chrome 窗口最大化状态及五点命中结果；没有进行原生窗口输入或激活 |
| 运行文件隔离 | 安装文件和验证报告均命中现有 `.gitignore` 的 `runtime/` 排除规则 |

初次报告位于：`.\runtime\browser-use-validation\20261117-134443-450615\report.json`。

## 未完成的验收

- Chrome 扩展尚未连接，已交由用户完成一次手动加载。
- `probe.py --smoke` 的真实浏览器截图和按钮点击尚未执行；目前没有这条新执行路径产生的截图。
- 窗口非最大化、被遮挡时的截图质量，截图及点击是否保持系统鼠标和前台窗口不变，尚未通过实测。
- 目标网站在选定 Chrome 配置中的登录复用，尚未验证。未从内置浏览器或 Edge 导出登录状态。
- 未将现有抖音/小红书采集器切换到 Open Browser Use，未验证完整评论、跨日会话或无人值守。

本轮只读观测时 Chrome 处于**最大化**状态，五个命中点被其他窗口覆盖；这不是浏览器截图已经成功的证据。

## 安装器额外行为

上游 `setup` 输出报告刷新了已有 `open-browser-use` Agent skill。上游实现会在能够找到 `npx` 时调用其 skill 更新流程。此行为已在接入说明中注明；本仓库没有自行修改 Codex MCP 配置、浏览器偏好文件或强制安装策略。

## 继续步骤

1. 用户在 Chrome 加载准备好的 `extension-ready` 目录，确认扩展名称、版本与 ID。
2. 运行 `probe.py`，必须实际连接成功才能继续。
3. 运行 `probe.py --smoke`，查看 PNG 和 JSON，而不是只看脚本退出码。根据真实窗口状态分别记录最大化、非最大化和遮挡条件。
4. 对选定配置中实际已登录的平台执行只读内容获取，再评估把现有采集逻辑接到该通道。

Git 当前仍有既有未跟踪内容，本轮新增内容未提交、未推送。安装和脚本准备完成不代表独立采集器或自动化已上线。

操作入口见 [接入说明](../scripts/browser/README.md)。

## 后续修正：优先使用现有 Edge

用户明确希望使用现有 Edge，不再要求其选择 Google 账户。浏览器个人资料承载网站登录状态；选择已登录目标网站的 Edge 个人资料即可，不要求浏览器账号同步。

已核对微软 Native Messaging 文档：Edge 可使用 Chrome 注册项作为回退。上游 1.1.0 的个人资料发现未包含 Edge，所以在 WebRobot 中新增单连接兼容检查 `edge_connection.py`，而没有宣称上游已原生支持 Edge 个人资料路由。

兼容检查仅接受由真实运行时注册提供的 socket 与 PID，核对活动 socket 唯一且所属原生主机的浏览器父进程是 `msedge.exe`，然后使用上游通用协议。多个活动主机停止，不猜测个人资料；不修改浏览器配置文件、不读取 Cookie、不自动迁移登录状态。

新增兼容脚本通过语法检查，父进程链函数对当前 Python 进程的实际观测符合其 PID 与程序名；Edge 窗口状态观测运行成功。这些仅证明辅助函数运行，**不能证明 Edge 扩展通信成功**。

2026-11-17 15:17:24 +08:00 的实际 Edge 探测返回连接数 0、`extension_not_connected`，证据位于 `.\runtime\browser-use-validation\20261117-151724-666130\report.json`。仍需用户在所选 Edge 个人资料加载已准备的扩展，随后才能验证截图、点击和目标网站会话。
