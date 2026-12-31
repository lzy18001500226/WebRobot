# 独立无界面 Edge 小样验收

2026-11-17。目标：Agent 截图和点击自己的页面时，不要求恢复、置前或切换用户的日常 Edge。采用 Playwright 技能的 CLI 工作流，未调用桌面 Computer Use。

## 实测结论

| 检查 | 实际结果 | 证据 |
| --- | --- | --- |
| 独立浏览器 | Edge 157.0.4341.42，实际进程带 `--headless` 和专用 `--user-data-dir` | `owned-browser-process.json`、`page-state.log` |
| 两个页面分别截图 | A、B 各生成 1280×800 PNG，并已实际查看 | `page-a-before.png`、`page-b-before.png` |
| 未选中的页面截图与输入 | CLI 当前页面保持 B；通过 A 的 Page 对象截图，向其 `(177,349)` 发送一次鼠标点击，A 从 0 变为 1，B 保持 0 | `page-a-while-b-current.png`、`page-a-after-click.png`、`page-b-after-a-click.png`、`page-state.log` |
| 新画面与输入结果 | 点击后截图显示计数 1、`Last click trusted: true` 和更新的页面时间 | `page-a-after-click.png`；trusted 只表示页面事件属性，不表示能通过站点风控 |
| 桌面状态 | 该次截图/点击命令前后，系统鼠标坐标、前台窗口句柄相同；枚举到的日常 Edge 窗口仍最小化 | `desktop-observation.json`；仅为两端取样，不是全程监控 |
| 重启持久性 | 关闭本任务浏览器，使用同一专用 profile 重开；自有测试页 localStorage 计数及合成 Cookie 均保留 | `persistence-probe.log`、`page-a-after-restart.png` |

运行日志及截图保存在本地的 `output/playwright/<会话名>/` 目录。

只验证了自有 HTTP 测试页。尚未验证独立环境的抖音/小红书登录、验证码通过、评论续采、跨日运行、锁屏或机器休眠。独立浏览器仍消耗内存和 CPU/GPU；本次未做资源基准。没有迁移日常浏览器 Cookie，也没有切换平台采集执行器或改写全局 MCP 配置。

## 本次环境

- 执行入口：`npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli`，无需给用户安装另一套浏览器扩展。
- 浏览器使用本机安装的 Microsoft Edge。
- 配置：[`headless-probe.config.json`](../scripts/browser/config/headless-probe.config.json)。
- 测试 profile：`.\runtime\headless-browser\profiles\webrobot-headless-20261117-verify1`，与日常 Edge 分离。
- 本地 HTTP 服务使用现有 `.\.venv\Scripts\python.exe`；没有安装 Python Playwright 包、下载新 Chromium 或登录真实站点。
- CLI 通过 npx 获取，固定入口版本；尚未做整个依赖树的供应链锁定或正式打包。

## 复现步骤

在仓库根目录打开两个 PowerShell 终端，准备 Node.js、npm、Edge 和 Python。请为每次测试创建新的专用浏览器资料目录，并确认本地 9875 端口可用。

终端一运行自有测试页服务；此服务仅返回 fixture，不提供项目文件浏览：

```powershell
# 在仓库根目录执行。
& '.\.venv\Scripts\python.exe' -u '.\scripts\browser\fixtures\headless-fixture-server.py'
```

终端二运行，命令按顺序执行。`$probeSession` 每次新建，首次运行会通过 npx 获取所指定的 CLI 版本：

```powershell
$repo = (Get-Location).Path
$probeSession = 'webrobot-headless-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff')
$probeProfile = Join-Path $repo "runtime\headless-browser\profiles\$probeSession"
$probeOutput = Join-Path $repo "output\playwright\$probeSession"
New-Item -ItemType Directory -Path $probeOutput -Force | Out-Null
Set-Location -LiteralPath $probeOutput

npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=$probeSession open 'http://127.0.0.1:9875/fixture?page=A' --browser=msedge --config="$repo\scripts\browser\config\headless-probe.config.json" --profile=$probeProfile
npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=$probeSession screenshot --filename=page-a-before.png
npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=$probeSession tab-new 'http://127.0.0.1:9875/fixture?page=B'
npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=$probeSession screenshot --filename=page-b-before.png
npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=$probeSession run-code --filename="$repo\scripts\browser\fixtures\headless-page-probe.js"
npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=$probeSession tab-list

npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=$probeSession close
npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=$probeSession open 'http://127.0.0.1:9875/fixture?page=A' --browser=msedge --config="$repo\scripts\browser\config\headless-probe.config.json" --profile=$probeProfile
npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=$probeSession run-code --filename="$repo\scripts\browser\fixtures\headless-persistence-probe.js"
npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=$probeSession close
```

页面及输入代码仅允许本地 fixture，防止误操作其他网页。查看 PNG 的身份、计数和更新时间，不能只凭 CLI 退出码宣布成功。结束后在终端一按 Ctrl+C 关闭自有服务。不要使用 `close-all` / `kill-all` 或删除其他会话目录。

本次第一份输入脚本用 `console.log`，CLI 没有展示该对象；随后通过只读 `read-state.js` 独立取回实际页面状态。归档脚本已改用返回对象。一次内联 JS 查询因 PowerShell 外部参数引号解析报语法错误，改为文件传参后成功，没有在失败命令中发送输入。浏览器 Console 中的 404 为自有服务未提供 `/favicon.ico`，与截图/点击验收分开记录。

## 接入方向

下一阶段为平台单条样本接入：在专用 profile 内建立并复用登录状态，再接现有分页、断点、媒体校验。接口批量采集为主，截图用于查看页面及必要的页面交互。截图能力通过不代表验证码、会话和全量完整性已通过。
