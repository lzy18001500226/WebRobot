# 可见登录窗口的资料与尺寸

2026-11-18。用户发现任务 Edge 未登录，最大化后网页仅占窗口左上部分。

## 登录资料

复测通过 Playwright CLI 启动本机安装的 Microsoft Edge。

任务指定了独立的 `user-data-dir`：`.\runtime\headless-browser\profiles\douyin-headless`。此前该目录一直停在抖音首次扫码登录阶段，没有迁移日常 Edge 的 Cookie。因此，同一个 Edge 程序可以同时存在“日常资料已登录”和“任务资料未登录”的页面。浏览器的 Microsoft 同步账户与网站登录状态也不能相互替代。

用户在任务窗口内完成抖音扫码登录后，关闭该窗口，再用相同资料目录启动无界面 Edge。后台截图显示已登录头像、个人主页入口和“已关注”。不同实例应依次使用同一个资料目录。[Playwright 持久上下文](https://playwright.dev/docs/api/class-browsertype#browser-type-launch-persistent-context)

## 网页没有铺满的原因与修复

此前 `headed-login.config.json` 沿用了本地小样的固定 `viewport=1280×800` 和 `deviceScaleFactor=1`。运行时读取确认，最大化的窗口没有取消网页尺寸模拟：`page.viewportSize()` 和网页 `innerWidth/innerHeight` 都为 1280×800。

已将可见登录配置改为 `viewport: null`，移除固定设备像素比，并用 `--start-maximized` 启动。仅关闭并重开本任务的 CLI 会话，继续使用同一份任务资料目录，没有操作其他 Edge 实例。

修复后运行时读取 `page.viewportSize() = null`，实际网页尺寸为 2126×1029 CSS 像素；新截图已查看，页面重新铺满截图宽度。该尺寸是当时页面的实际尺寸，不等同于显示器物理分辨率。未修改 Windows 分辨率、系统缩放或日常 Edge 的缩放设置。[Playwright viewport 说明](https://playwright.dev/docs/api/class-browser#browser-new-context-option-viewport)

原始证据位于 `output/playwright/douyin-headless-20261118/`：`viewport-before.log`、`viewport-after.log`、`headed-login-responsive.png`。运行产物已被 Git 忽略。

## 上方启动参数提示

进程命令行确认存在 `--disable-blink-features=AutomationControlled`。所用 `@playwright/cli@0.1.24` 的底层包会默认加入该参数：本机 npx 缓存的 `playwright-core/lib/coreBundle.js` 第 75300–75303 行可查。它解释了截图中的命令行警告，不是网站登录状态的依据。本次没有修改第三方工具包来隐藏该提示。

## 续采实测

续采实测使用无界面会话 `webrobot-douyin-headless-20261118`。登录证据为 `headed-after-user-login.png`、`headless-after-login.png` 和 `login-proof.log`。

用同一会话运行 `douyin/scripts/headless_collect.py`，从前次 Edge 采集运行复制并校验 23 份原始分页。回放得到 137 条作品、13 条一级评论和 14 条已完成评论分页的作品。第一次新请求是第 15 条作品的楼中楼回复，抖音显示点字验证码。脚本停止在该请求，保留已落盘分页和无界面会话。证据为 `headless-comments-challenge.png` 和 `data/douyin/56893968747/runs/headless-20261118-164155-578646/report.json`。

## 可见窗口操作实测

重开可见专用 Edge 后，使用 Playwright CLI 打开作品 `7700851642833050467` 并点击「评论(3)」。页面显示 2 条一级评论、1 条作者回复和「暂时没有更多评论」，本次点击没有出现验证弹窗。截图 `output/playwright/douyin-headless-20261118/headed-comment-panel.png` 及同目录 `headed-comment-panel.snapshot.log` 保留实测结果。当前专用 Edge 保持可见，可见路线的全账号批量采集和媒体归档仍待验证。
