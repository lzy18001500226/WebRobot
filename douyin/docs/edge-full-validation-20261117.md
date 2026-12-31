# Edge 批量采集验证（2026-11-17）

状态：作品分页完成，评论与回复因平台验证码中断，尚未完成全量验收。此状态与此前内置浏览器归档的完成状态分别记录。

## 当前实测

- 执行器为 Open Browser Use 1.1.0，通过已连接的 Edge 扩展和 CDP 调用现有页面脚本的 `request`；不依赖截图、逐作品点击或评论区滚动。
- 作品接口 8 页到达 `has_more=0`，去重 137 条；随后读取主页文字得到 `作品\n137`。与旧归档相比少一条 `7708303131881442624`，原因未确定，旧资料保留。
- 14 条作品的评论与所需回复分支完成；第 15 条作品的一级评论已取到，其回复请求遇到验证。因此断点保存了 15 页一级评论、13 条唯一一级评论、0 条回复，未把第 15 条作品标成完成。
- 首次尝试在第 4 个作品列表请求遇到 `Detached while handling command`。前 3 页已落盘，恢复时从本地复用；恢复尝试又遇到一次 `Debugger unattached`，重新连接后继续成功。
- 验证中断后仅检查当前标签 DOM：存在来自 `rmc.bytedance.com` 的可见验证 iframe，约 380×348 CSS 像素，`display:block`，不是根据请求超时猜测登录失效。
- 保留采集标签供用户验证，并停止 API 采集。后续需完成验证后再续采。没有导出 Cookie、重新登录、修改 Edge 配置或启动定时任务。

## 本地证据

运行目录：

`.\data\douyin\56893968747\runs\edge-20261117-203158-904585`

- `run.json`：账号、初始时间及请求间隔。
- `raw/*.json`：每页的请求参数与实际响应，成功响应在下一页请求前写入。
- `works-export.json`：作品清单、分页链及终页标记。
- `comments-export.json`：评论、父评论关系、各作品和回复分支的完成状态，包含部分进度。
- `report.json`：最近一次尝试的状态、错误、调试连接恢复记录、采集标签。
- `attempts/*-previous-report.json`：被恢复尝试替代的旧报告。
- `challenge-state.json`、`profile-count-state.json`：只读页面检查结果。

`report.json` 中 `network_requests` 是宿主采集器调用页面请求的次数，不是服务器接收次数；调试连接恢复可能重放一次只读 GET，另见 `transport_recoveries`。不得用该字段代替实际成功响应数。

## 重现与恢复

在 `仓库根目录` 执行，保持安装了 Open Browser Use 扩展的 Edge 个人资料开启：

```powershell
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\edge_collect.py --account 56893968747
```

处理平台验证后，使用同一运行目录恢复：

```powershell
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\edge_collect.py --account 56893968747 --run-dir '.\data\douyin\56893968747\runs\edge-20261117-203158-904585'
```

恢复会优先使用本次保留的采集标签及原会话，重放本地已保存页，网络只补缺页。若保留标签已关闭，程序会明确报错；不要删除已保存页。采集最终完成后，`archive/` 会生成按作品分组的正文返回值、评论和 CSV；本入口没有下载媒体或补齐截断文案。

本地检查 `test_edge_collect.py` 覆盖持久化续采、非法页拒绝、游标循环停止、有限重连及验证错误不重试。这些检查不代替平台全量实测。

## 验证码自动操作的后续检查

用户授权自动处理后，尝试经现有 Edge 扩展取得验证码画面：`Page.captureScreenshot` 在 12 秒后超时，只读窗口检查显示 Edge 仍最小化。尝试通过 `Target.attachToTarget` 接入验证码子目标时，调试接口返回 `Not allowed`，未继续该读取路径。没有发送验证码点击，没有验证成功，也没有恢复评论请求；最终断开父标签的调试连接，保留原采集标签与数据断点。

本次原始检查和结果在运行目录 `verification-visual/`，汇总为 `attempt-report.json`。普通页面坐标点击已通过本地页面实测；验证码视觉识别、点击、通过核验与续采尚未形成已验证流程。下一步需分开验证非最小化且被遮挡窗口的截图条件。
