# 抖音采集方法与操作手册

本手册记录 2026-11-17 的首次采集及后续增量测试。首个实测账号为火鸡面大侠（抖音号 56893968747）。当前命令见[运行指南](../QUICKSTART.md)。

从其他电脑复现先看 [复现指南](../QUICKSTART.md)。本手册、代码和复现指南统一归属于 `WebRobot/douyin/`。

## 结论与适用范围

当前可固定的路线是：**用户在 Codex 内置浏览器登录 → 浏览器页面上下文请求作品和评论接口 → 导出 JSON → 本地 Python 下载媒体并归档校验。**

这就是浏览器辅助爬虫。它通过接口分页取得未在屏幕上展开的数据，因此不必逐条打开作品、点评论区、滚动加载。截图、点击与滚动只在页面核对、正文展开或需要用户处理验证时使用；内置浏览器操作不控制 Windows 系统鼠标。

单次账号采集的主流程已经实测跑通；目前不是“一条命令启动的独立无人值守爬虫”。此外，列表接口中的部分长文案被截断，必须与图文图片、长文正文的完整性分开验收。

## 不浏览页面能否采集评论

| “不浏览”的含义 | 当前结论 |
| --- | --- |
| 人不看页面、不打开每条作品、不点评论区、不滚动 | 可以；脚本在已登录页面后台请求一级评论及回复接口 |
| 评论没有被渲染到页面上 | 可以；接口响应直接提供记录，采集不受当前 DOM 展示数量限制 |
| 只开一个已登录的抖音标签，在同一标签请求其他作品评论 | 本轮就是这样取得 138 条作品的评论，不必逐条跳转作品页面 |
| 完全不启动浏览器，只运行本地 Python | 当前不行；`archive.py` 负责本地归档与媒体下载，评论鉴权仍依赖浏览器会话 |
| 保证平台上存在的每一条评论永远都能取到 | 不能保证；以当前会话中接口实际返回且分页结束的内容为准 |

本轮实际取得 146 条一级评论和 115 条回复，共 261 条，198 次分页请求全部走到终页。它验证了“不人工浏览评论区也能批量采集”，没有验证“不需要浏览器”或“长期无人值守”。遇到验证码时，本轮仍由用户完成验证。

## 各部分负责什么

| 部分 | 实际作用 | 当前使用方式 |
| --- | --- | --- |
| Codex 内置浏览器 | 维持登录会话，提供页面上下文及必要的页面交互 | 复用用户已登录的抖音；不导出 Cookie |
| 浏览器 CDP 能力 | 让 Codex 向这个标签执行页面脚本、读取进度和创建导出 | 使用内置浏览器工具提供的 CDP 能力；不是已验证的外部调试端口接入 |
| `douyin/page/browser_collect.js` | 作品列表、一级评论、回复的接口分页及 JSON 导出 | 通过 CDP 注入已登录的 `www.douyin.com` 标签 |
| `douyin/scripts/archive.py` | 将导出拆成作品目录、文案、评论表，下载并校验媒体 | 在 `.\.venv` 内运行 |
| MediaCrawler | 核对接口名称、字段及分页思路的开源参考 | 固定源码版本见 `douyin/config/upstream.json`；本轮没有执行其主程序 |
| LCU、RedNote-MCP 等 | 先前调研的其他工具 | 本轮未接入，不是当前链路的运行依赖 |
| OCR / faster-whisper | 将图中文字或视频语音转成可检索文本 | 属于后续内容处理；不承担登录、分页或下载，本轮全量归档没有新跑 ASR |

不能把这套方式理解为任意电脑直接请求几个网址就一定成功。当前已经验证的是：在该内置浏览器的已登录抖音页面中，使用页面的 `fetch` 和会话可以取得响应。脚本没有自行构造平台签名，也没有验证脱离浏览器的独立接口鉴权。

## 请求与停止规则

| 内容 | 页面内请求的路径 | 关键分页字段 |
| --- | --- | --- |
| 创作者作品 | `/aweme/v1/web/aweme/post/` | `sec_user_id`、`max_cursor`、`has_more` |
| 一级评论 | `/aweme/v1/web/comment/list/` | `aweme_id`、`cursor`、`has_more` |
| 评论回复 | `/aweme/v1/web/comment/list/reply/` | `item_id`、`comment_id`、`cursor`、`has_more` |
| 长文全文 | 对应作品的文章页面 | 定位实际正文，保存正文、HTML、来源及采集时间 |

请求使用 `credentials: 'include'`。新脚本默认请求间隔 3 秒、超时 15 秒；这些是本项目的实现参数，不代表平台承诺的安全访问频率。

逐作品保存原始响应与父评论 ID，分别遍历一级评论和需要取得的回复。按作品 ID 与评论 CID 去重；以各分页序列末页 `has_more=0` 判断结束，不用页面上的评论总数替代实际返回记录。

HTTP、接口状态、超时、游标停滞或可见验证码发生时，保存失败状态与已有结果；不能写成“没有评论”或静默跳过。出现验证码时保存断点并在浏览器处理，完成后恢复。检测逻辑不是对所有平台验证页面的完整覆盖。

## 当前代码如何操作

以下 JavaScript 是在已登录抖音标签的页面上下文执行，不是在本地 Node.js 中直接联网运行。由 Codex 的浏览器 CDP 工具注入 `douyin/page/browser_collect.js` 全文后，会返回 `ready: true` 并建立 `window.WebRobotDouyin`。

脚本本身使用标准页面 JavaScript。其他人也可在自己的已登录抖音浏览器标签的开发者工具中运行脚本，再执行下文步骤；这条普通浏览器的执行方式可由代码得到，但本项目尚未在另一台电脑完成独立实测。普通浏览器中的下载方式见复现指南。

### 1. 取得作品清单

账号配置来自 `.\douyin\config\accounts.json`。启动后只查询进度，不用一次长时间等待工具返回：

```javascript
window.WebRobotDouyin.startWorks({
  nickname: '火鸡面大侠',
  douyin_id: '56893968747',
  sec_user_id: 'MS4wLjABAAAAgqaLOZy_VDyyTCHrAEREe3Dt6yUfnx0Vh8ZgF3429Gc4EvPHYgrGdFvFT5Hahz-V'
});
```

```javascript
window.WebRobotDouyin.progress();
```

确认 `running=false`、`complete=true` 且无错误后，再导出：

```javascript
window.webrobotWorksSnapshot = {...window.WebRobotDouyin.state, promise: undefined};
window.WebRobotDouyin.makeExport('works-20261117.json');
```

通过浏览器工具下载返回的 `#webrobot-export` 文件链接，将实际下载结果复制到账号目录 `raw/`。日期应改为实际运行日期。`makeExport` 只是创建导出链接，不能把它的返回值当作文件已经保存成功。

### 2. 取得评论及回复

确认作品清单已经导出并落盘，再开始评论。该工具当前只保存一份活动状态，开始评论会替换 `state`，因此必须先保存作品快照。

```javascript
window.WebRobotDouyin.startComments(window.webrobotWorksSnapshot.works);
window.WebRobotDouyin.progress();
```

进度查询需要在后续调用中重复进行，直到完成或出现错误。完成要求 `running=false`、`complete=true`，底层状态 `finished=true`，并核对每条作品和回复的完成标记。之后：

```javascript
window.WebRobotDouyin.makeExport('comments-20261117.json');
```

同样下载文件链接并确认落盘。中断时先导出部分结果，命名中加 `checkpoint`，不能冒充最终文件。在同一页面恢复的示例：

```javascript
window.webrobotCommentsCheckpoint = {...window.WebRobotDouyin.state, promise: undefined};
// 等作业已停止且页面验证已处理后再调用。
window.WebRobotDouyin.startComments(
  window.webrobotWorksSnapshot.works,
  window.webrobotCommentsCheckpoint
);
```

恢复时保留已完成作品，重新采集未完成作品。页面若被关闭或重载，页内变量会丢失；磁盘导出需要由执行方读回并作为 seed 传入，当前没有独立的自动加载入口。

新脚本的分页、去重、回复、断点、游标停滞、验证码停止与超时通过本地模拟测试。本次真实全量使用的是先前注入页面的原作业；新脚本还未单独完成真实平台全量运行，不能将两者混同。

### 3. 补取长文，并检查文案截断

作品带 `article_info` 时按长文处理。列表中的 `article_info.has_more=true` 只表示预览，需进入实际文章页面取得正文。不能把长文附带的背景音乐地址当成视频。

补采导出格式为：

```json
{
  "articles": [{
    "aweme_id": "作品ID",
    "source_url": "实际文章页面URL",
    "method": "rendered_article_body",
    "fetched_at": "实际采集时间",
    "complete": true,
    "markdown": "经核对的完整正文",
    "html": "原正文HTML",
    "body_characters": 0
  }]
}
```

`complete` 与字符数必须来自实际核对，不是按此模板填值。本轮两篇长文已补齐；正文容器定位由 Codex 在页面上核对，尚未做成通用的文章自动采集器。

发布文案 `desc` 是另一个字段。首轮有 116/138 条包含版本截断提示，`preview_title` 也被截断，原值保存在各作品的 `caption.txt`。2026-11-18 在 Codex 内置浏览器打开《深度学习模块缝合技巧》详情页，浏览器的可访问性树直接读到了四节文案和结尾标签。归档对应文案为 107 字符，带版本截断提示，缺少第四节。该样本验证了详情页有可补采内容，116 条记录的逐条补采和完整性复核仍待运行。[实测作品](https://www.douyin.com/note/7700851642833050467)

在专用可见 Edge 打开同一详情页并点击「展开」后，也读到了四节配文、结尾句及最后一个标签。「展开」变为「收起」。本机证据在 `output/playwright/douyin-headless-20261118/headed-caption-expanded.snapshot.log`。2026-11-19 使用此路线补齐 116 条已知截断配文，详情见账号目录 `caption-backfill-status.json`。

### 4. 本地归档和媒体下载

环境：`.\.venv`，Python 3.13.5；依赖锁在 `douyin/requirements-lock.txt`。与旧语音转写环境、模型分开，本轮没有搬动旧环境。

在 `仓库根目录` 运行：

```powershell
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\archive.py `
  --works .\data\douyin\56893968747\raw\works-20261117.json `
  --articles .\data\douyin\56893968747\raw\articles-20261117.json `
  --comments .\data\douyin\56893968747\raw\comments-20261117.json `
  --root .\data\douyin\56893968747 `
  --download
```

该命令读取现有导出并下载其媒体地址，不会自行连接浏览器或发现新作品。媒体地址可能失效；过期后需要重新取得平台返回的地址，而不是反复重试旧链接。

图片保存页面/API 提供的版本，不保证等同上传前的无损原件。视频检查实际视频流与音轨、完整解码和预期时长；图集检查实际图片解码。每个文件保留字节数、SHA256、来源 URL 和校验收据；有效已有文件可跳过下载。

### 5. 保存与验收

```text
.\data\douyin\56893968747\
  raw\                         原始作品、评论分页、正文和断点导出
  catalog.csv                  作品目录
  comments.csv                 评论和回复查看表
  works.jsonl                  全部作品记录及正文来源
  archive-status.json          按内容类别记录实际验收范围
  caption-quality.json         已识别的文案截断记录
  media-status.json            媒体下载状态
  posts\<作品ID>\
    post.json                  作品字段
    caption.txt                平台返回的发布文案，可能被截断
    source.txt                 原作品链接
    article.md / article.html  已取得的长文全文
    article-preview.md         列表预览，保留原始截断状态
    comments.jsonl             原始评论、回复与父评论ID
    comments-status.json       本作品分页状态
    media\                     图片、视频、评论附件及校验收据
```

验收至少检查：作品去重与终页、内容类型、文案是否截断、长文是否全文、评论和回复各自终页、CID 与父评论关系、媒体可解码与哈希一致。只看到程序退出成功或文件存在，都不能替代这些检查。

需要在其他项目中引用归档时，使用作品 ID 或来源链接。浏览器资料和媒体文件保留在本地。

### 6. 续采和增量更新

每个账号使用 `data/douyin/<账号ID>/` 作为正式归档。作品身份由平台和作品 ID 决定，`posts/<作品ID>/` 内分别记录发布文案、长文、媒体、一级评论和回复的状态。`raw/` 保留原始输入，`runs/` 保存每次运行及断点，`output/playwright/` 保存验证截图和日志。

- **接着上次跑**时复用该次运行已经保存的分页。**检查账号有无更新**时重新获取作品清单，与归档作品 ID 比较，详情和媒体优先处理新作品与已知缺项。已有媒体通过下载收据和文件哈希核对后可跳过。
- **补全文案**从 `caption-quality.json` 的截断清单选作品。经详情页核对的全文用 `caption.full.txt` 单独保存，附来源、采集时间和检查结果，再将状态标为已补齐。`caption.txt` 继续保存列表接口返回值。验证日志中出现过全文也需要入档后再标完成。
- **更新评论**按需重查作品，以作品 ID 和评论 ID 对照旧记录，再合并新增或变动的内容。同时保留父评论 ID。历史分页走到终页只说明当时的范围。

媒体复用、分页续跑和已知截断文案的补采都已实现。评论可用 [离线合并入口](../QUICKSTART.md#合并新增评论) 按 ID 追加。2026-12-03 已实际刷新 136 条作品的评论并合并增量，结果写入当次运行目录的 `comments-merged.json`。`archive.py` 会按输入重建 `catalog.csv` 和 `works.jsonl`，导入评论时也会重建评论总表。用部分导出归档前先与现有记录合并，或者写到当次运行目录。

## 本次实测结果与未完成项

| 项目 | 本轮证据 | 状态 |
| --- | --- | --- |
| 作品清单 | 8 页、138 条唯一作品、末页结束，与当时主页 138 一致 | 已验证 |
| 图集 | 133 条图文、436 张正文图片 | 已下载并解码校验 |
| 视频 | 3 条完整 MP4，约 11 秒、61 秒、154 秒，均有音轨 | 已下载并解码校验 |
| 长文 | 2 篇，正文字符 898、871，保存 HTML、Markdown 和来源 | 本轮已补齐 |
| 评论与回复 | 198 页，146 条一级评论、115 条回复，261 条唯一记录 | 本轮所有分页结束并落盘 |
| 全部有效媒体 | 含封面、正文和评论附件共 450 个，84,641,957 字节 | SHA256 与大小复核一致 |
| 发布文案 | 138 份列表返回值已保存，11 月 19 日从详情页补齐其中 116 份截断文案 | 已知缺项已补齐 |
| 验证码恢复 | 用户处理后，原页面作业恢复并完成 | 本轮已验证，仍需人工参与 |
| 新超时版采集脚本 | 本地模拟测试通过 | 真实平台全量运行待验证 |
| 独立启动、跨日增量、无人值守、定时调度 | 尚未完成运行验收 | 未完成 |

评论统计字段合计 245、一级评论接口 total 合计 254，与实际返回的 261 条记录不同。原始响应全部保留，以实际 CID 和分页结果报告；不保证取得已删除、私密或平台隐藏的内容。单次通路成功也不能保证平台以后不调整接口、会话规则或验证机制。

执行细节与证据入口见 [本次归档执行记录](../../docs/douyin-full-archive-20261117.md)。当前可以复用和整理的是上述采集主流程，不能将其写成“所有字段完整、长期无人值守已验证”。
