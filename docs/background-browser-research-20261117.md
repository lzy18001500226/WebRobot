# 不占用工作桌面的浏览器执行层调研

日期：2026-11-17。第一阶段范围为官方文档、项目源码与上游问题记录。用户随后选择独立无界面浏览器，第二阶段已用 npx Playwright CLI 和本机 Edge 完成自有页面小样，见 [实测及复现记录](headless-browser-validation-20261117.md)。未迁移登录或操作用户日常浏览器。项目文档能力与本机实测结果分别记录。

## 需求与结论

用户希望继续正常使用日常 Edge，同时 Agent 能对自己的目标页面取得新截图、按页面坐标点击并继续采集。需要隔离鼠标、焦点和任务页面；单纯换一个 Windows 窗口截图库，不能保证覆盖未选中的浏览器标签。

优先验证 **Playwright / Microsoft Playwright MCP 启动的独立 headless Edge 或 Chromium + 专用持久资料目录**。Vercel agent-browser 是同类需求的另一种 CLI/MCP 入口。截图来自任务浏览器的页面渲染，输入送往任务页面，不需要操作日常 Edge 的工作标签。

这是基于公开能力的方案选择，尚未在本机验证抖音登录、验证码通过或完整续采。

## 三种状态须分别验收

1. 浏览器被其他应用遮挡：窗口仍存在，部分窗口捕获方案可工作。
2. 同一浏览器窗口切到其他标签：窗口句柄没有变，当前窗口画面已换成其他网页。需要按页面目标捕获。
3. 浏览器窗口最小化：当前本机扩展 CDP 截图曾多次超时；不能从“后台标签可操作”推导出“最小化始终可截图”。

Chrome 的 `captureVisibleTab` 文档明确限定为指定窗口当前活动标签的可见区域，不能当作任意后台标签截图 API。[Chrome 官方文档](https://developer.chrome.com/docs/extensions/reference/api/tabs#method-captureVisibleTab)

上游有同类 Edge CDP 最小化截图超时报告；其中恢复/置前再截图的解决方式会影响用户窗口，不符合本需求。该 issue 的关闭修复针对初始化 hook 的竞态，不能视作所有最小化截图问题已解决。[Playwright #41650](https://github.com/microsoft/playwright/issues/41650)

## 开源项目比较

| 项目 | 已有公开能力 | 本需求中的取舍 |
| --- | --- | --- |
| [Microsoft Playwright MCP](https://github.com/microsoft/playwright-mcp) / [Playwright](https://github.com/microsoft/playwright) | headless、Edge 通道、持久资料目录、截图和视觉坐标点击 | 首选小样；由工具独立启动任务浏览器，避免继续附加到最小化的日常 Edge |
| [Vercel agent-browser](https://github.com/vercel-labs/agent-browser) | 后台 daemon、独立 session、截图、页面鼠标操作，Windows 原生包，MCP 入口 | 适合给现有本地 Agent 一个 CLI 执行器；同样优先用独立 headless 实例 |
| [Open Browser Use Electron](https://github.com/iFurySt/open-browser-use/tree/main/packages/open-browser-use-electron) | 可嵌入多标签浏览器、持久 profile、按 tab ID 截图和输入 | 便于以后做自己的浏览器面板；源码尚未独立发布 npm，本地 smoke 矩阵以 macOS 为主，最小化和跨域 iframe 明确待验证 |
| [trycua/cua](https://github.com/trycua/cua) | 本地 Linux 沙盒桌面、截图与桌面输入；Windows 可通过 Docker 运行 Linux 沙盒 | 需要完整可视桌面时的备选；部署与资源开销高于单独浏览器 |
| [amontlabs/lcu](https://github.com/amontlabs/lcu) | 将现有 Computer Use 运行时接到其他 harness | 当前 README 把 Windows 11 x64 标为候选；不是已确认的本机截图修复 |

Playwright 文档说明，各页面可被单独操作，不必把页面置前。[多页面文档](https://playwright.dev/docs/pages) 这不覆盖任意既有 headed 浏览器最小化状态；推荐用独立 headless 实例避免依赖该状态。

Microsoft MCP 的参数包括 `--headless`、`--browser msedge`、`--user-data-dir`、`--caps vision`。这些参数和持久 profile 能力有官方文档支持，但组合在抖音上的站点行为仍须本机验证。[官方 MCP 文档](https://github.com/microsoft/playwright-mcp)

agent-browser 的 session 分别拥有浏览器实例、Cookie、存储及认证状态，能够独立管理任务。[session 文档](https://agent-browser.dev/sessions)

## 无界面浏览器仍然有页面画面

Chrome headless 不显示平台窗口，但仍执行浏览器渲染；Playwright 可以取得页面 PNG。它不是把日常浏览器最小化后继续截窗口。[Chrome headless](https://developer.chrome.com/docs/automation-and-testing/headless)、[Playwright 截图](https://playwright.dev/docs/screenshots)

例如用户在日常 Edge 看网页，采集任务在自己的浏览器实例打开抖音。Agent 读取任务页面的截图，并向该页面发送坐标输入，两边不共用系统鼠标和活动标签。浏览器仍消耗计算资源，隔离的是交互与页面状态。

## 如果以后需要自建内置浏览器

Electron 原生支持 offscreen rendering，也提供 `webContents.capturePage` 的 `stayHidden` 选项；它们是独立渲染与隐藏截图的基础能力，不代表安装一个扩展就能改造现有 Edge。[离屏渲染](https://www.electronjs.org/docs/latest/tutorial/offscreen-rendering)、[capturePage](https://www.electronjs.org/docs/latest/api/web-contents#contentscapturepagerect-opts)

Open Browser Use 的 Electron 包可作为集成参考，但其文档明确列出最小化窗口、跨域 iframe 等验证缺口。不能把其演示成功当作本次抖音验证已成功。[Electron 包限制](https://github.com/iFurySt/open-browser-use/blob/main/packages/open-browser-use-electron/README.md#lifecycle-and-capability-limits)

## 登录与下一次验证

为任务建立专用 profile，首次在该环境登录，后续复用持久目录。浏览器重启时不主动清空资料，不代表站点会话永远不失效。不要同时用日常浏览器和任务浏览器争用同一个资料目录；Playwright 官方也要求不同实例使用不同目录。[持久上下文说明](https://playwright.dev/docs/api/class-browsertype#browser-type-launch-persistent-context)

建议下次只做一个小样，不立即重跑账号全量：

1. 独立无界面浏览器打开两个自有测试页，分别截图，核对页面身份。
2. 对其中一页点击计数器，再截图确认结果更新，避免把旧图当新图。
3. 确认程序没有发送 Windows 鼠标输入、切换日常 Edge 标签或要求置前。
4. 专用 profile 登录后关闭重开，验证站点会话实际保留。
5. 再验证抖音样本接口及采集断点接入。截图、输入、验证码通过和数据完整性分别验收。

独立桌面备选可按 Cua 官方快速入门，在 Windows 的 Docker 环境运行 Linux 沙盒；Agent 的桌面输入发生在沙盒内部。[Cua 本地沙盒](https://cua.ai/docs/cua-cli/quickstart)
