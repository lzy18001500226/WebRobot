# 抖音采集复现指南

从空目录开始可使用 [scripts/sync.py](scripts/sync.py) 采集并归档，参数见[命令行采集](../README.md#命令行采集)。下文列出分步采集、核验和恢复命令。

## 复现状态

已在专用 Edge 验证作品和评论分页、截断文案补采及增量入库。跨机器实测和长期无人值守仍待验证。详情见 [平台实测记录](README.md#数据和当前进度)。

专用 Edge 的日常入口见下方[补采文案](#补齐已截断的发布文案)和[采集作品与评论分页](#采集作品与评论分页)。文件职责和当前实测范围见[平台说明](README.md)。

## 准备环境

1. 取得 WebRobot 代码，在仓库根目录打开 PowerShell。下面命令均以该根目录为工作目录；不要求磁盘一定是 D 盘。
2. 准备 Python 3.13，当前实测为 Windows 上的 Python 3.13.5。Playwright CLI 路线另外需要 Node.js、npm 和 Edge。
3. 建立环境并安装锁定依赖：

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\douyin\requirements-lock.txt
```

本地回归检查：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s .\douyin\tests -t .
```

装有 Node.js 时可额外运行：

```powershell
node .\douyin\tests\test_browser_collect.cjs
```

这些检查验证本地逻辑，不能替代真实平台采集验收。

## 可见 Edge 启动

首次启动时在仓库根目录运行以下 PowerShell 命令，在打开的专用窗口里自行登录抖音。已有专用会话时直接使用其名称。运行分页入口前，把该会话的抖音标签留在目标创作者主页。

```powershell
$repo = (Get-Location).Path
$account = (Get-Content -LiteralPath "$repo\douyin\config\accounts.json" -Raw -Encoding utf8 | ConvertFrom-Json).creators |
  Where-Object { $_.douyin_id -eq '56893968747' }
$url = 'https://www.douyin.com/user/' + $account.sec_user_id
$artifacts = "$repo\output\playwright\douyin-visible"
New-Item -ItemType Directory -Path $artifacts -Force | Out-Null
Push-Location -LiteralPath $artifacts
try {
    npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=webrobot-douyin-visible open $url --browser=msedge --headed --config="$repo\scripts\browser\config\headed-login.config.json" --profile="$repo\runtime\headless-browser\profiles\douyin-visible"
} finally {
    Pop-Location
}
```

下面命令的 `--session` 填 `webrobot-douyin-visible`。实际账户使用与当前登录窗口对应的会话名。

## 补齐已截断的发布文案

已有 `caption-quality.json` 时，可在已登录的专用 Edge 补采。先选中抖音标签，将它留在目标创作者主页或该创作者的作品页。

```powershell
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\caption_collect.py --session webrobot-douyin-visible
```

程序使用列表中已知的作品 URL 打开详情页，检查作品地址及作者、展开配文并保留表情。通过校验的正文写入 `caption.full.txt`，来源和 SHA256 写入 `caption.full.json`。下次运行会跳过文件和校验记录一致的作品。覆盖情况见账号目录 `caption-backfill-status.json`。

如果只处理某次运行的新作，可用 `--archive-root` 指定这批作品的归档目录。目录中的 `creator.json` 必须和 `--account` 相符，补采清单从该目录的 `caption-quality.json` 读取。

全程使用选中的同一个标签。每条处理结束后留出固定 2.5 秒，再打开下一条。遇到登录提示或验证码时保存已完成的结果，窗口停在当前页，供用户接手。下次运行按文件校验跳过已完成项。

## 采集作品与评论分页

在专用会话中登录抖音并选中目标作者主页。下面命令将旧运行中已保存的分页复制到新的运行目录，再处理缺失的分页。要获取新的一次快照，省略 `--resume-from`。

```powershell
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\playwright_collect.py --session webrobot-douyin-visible --resume-from '<旧运行目录>'
```

同一入口适用于可见和无界面会话。验证码出现时保存进度并暂停。媒体由下方归档入口处理。旧入口改用 `douyin/scripts/headless_collect.py`，参数用法继续兼容。[专用 Edge 实测](../docs/headed-login-profile-and-viewport-20261118.md)

日常刷新建议加 `--compact`，新快照省略 `--resume-from`。轻量运行保留原始分页、作品和评论导出、报告及失败诊断，可以继续合并评论或准备新作品；成功请求的 CLI 日志和可重建的 `archive/` 浏览副本不再另存。临时需要当轮单独的作品目录或 CSV 时，可用下方归档命令从保存的导出生成。[空间盘点与保留规则](../docs/storage.md)

此前部署了 Open Browser Use 的用户仍可运行 `douyin/scripts/edge_collect.py --account 56893968747`。该扩展路线的 `--run-dir` 会在指定运行内复用已有分页。[扩展接入](../scripts/browser/README.md) · [续采实测](docs/edge-full-validation-20261117.md)

## 合并新增评论

以初次的评论导出或上次合并结果为基线，传入本次采集目录。省略 `--output` 时只预览计数。

```powershell
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\merge_comments.py `
  --base .\data\douyin\56893968747\raw\comments-20261117.json `
  --run-dir '<本次运行目录>'
```

只合并此次已结束分页的作品。按作品 ID 和评论 ID 追加新增记录，保留父评论 ID 和旧记录。指定 `--output` 时写到新文件，原始导出与正式归档仍可单独使用。需要检查今天是否新增评论时，请采一轮新分页，已有断点的原始响应仍对应过去的抓取时间。

## 新作品入库

`--run-dir` 指向账号 `runs/` 中的采集目录。默认只预览，依据正式归档的 `works.jsonl` 找出新增作品。`--prepare` 把这些作品及其评论放到本轮的 `new-works/` 暂存目录。作品列表和本批作品的评论分页须先完成。

```powershell
$run = '.\data\douyin\56893968747\runs\<运行目录>'
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\import_new_works.py --run-dir $run
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\import_new_works.py --run-dir $run --prepare
```

如果结果是 `nothing_to_import`，这批已入库，可以结束。准备好新作品后，只对暂存目录运行媒体归档和文案补采。

```powershell
$batch = Join-Path $run 'new-works'
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\archive.py `
  --works "$batch\raw\works.json" --comments "$batch\raw\comments.json" --root $batch --download
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\caption_collect.py `
  --session webrobot-douyin-visible --archive-root $batch
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\import_new_works.py --run-dir $run --apply
```

入库前会核对作品来源、评论记录、已知截断文案的全文收据，以及媒体清单和文件哈希。长文按[采集手册](docs/collection-method.md)补齐并核对正文，材料不齐时入库会停止。通过校验后才把这批作品移入正式目录，更新作品、评论和媒体索引。旧索引留在本轮的 `previous-indexes-*` 目录，结果写入 `promotion.json`。同一批再次执行入库时，已归档的作品会全部跳过。

## 登录与执行页面脚本

可以使用两种执行环境，使用者任选其一：

- **Codex 内置浏览器（本轮实测路线）**：自行登录抖音，使用浏览器工具的 CDP 能力执行 `page/browser_collect.js` 文件内容。文件与下面片段需要放到页面上下文执行，不能直接用 Node.js 启动。
- **自己的浏览器（待独立平台实测）**：在已登录的 `https://www.douyin.com` 标签中，通过开发者工具运行 `page/browser_collect.js` 全文，然后在同一页面执行下面的片段。无需安装 LCU 或 MediaCrawler，不自动继承别人的登录。

确认返回 `ready: true` 后，再启动作业。作业运行期间保留这个标签，不刷新或关闭。

## 采集作品并导出

在 `accounts.json` 中选择公开创作者配置。首次复现可使用火鸡面大侠示例；更换账号时从目标主页 URL 的 `/user/` 后取得实际 `sec_user_id`，不能只把数字抖音号填进该字段。

```javascript
window.WebRobotDouyin.startWorks({
  nickname: '火鸡面大侠',
  douyin_id: '56893968747',
  sec_user_id: 'MS4wLjABAAAAgqaLOZy_VDyyTCHrAEREe3Dt6yUfnx0Vh8ZgF3429Gc4EvPHYgrGdFvFT5Hahz-V'
});
```

在后续调用中查看状态：

```javascript
window.WebRobotDouyin.progress();
```

等 `running=false`、`complete=true` 且没有错误，再保存快照并创建下载链接：

```javascript
window.webrobotWorksSnapshot = {...window.WebRobotDouyin.state, promise: undefined};
window.WebRobotDouyin.makeExport('works-20261117.json');
```

普通浏览器中执行下面一行，触发该 JSON 文件下载；Codex 路线可使用浏览器工具下载相同的文件链接：

```javascript
document.querySelector('#webrobot-export').click();
```

确认文件确实下载成功后，将它放到 `data/douyin/56893968747/raw/works-20261117.json`。日期和目录按实际运行修改。

## 不浏览评论区，直接分页取得评论与回复

始终在同一已登录标签中执行，不需要打开每条作品或滚动评论区：

```javascript
window.WebRobotDouyin.startComments(window.webrobotWorksSnapshot.works);
```

用 `progress()` 检查状态；结束后确认 `running=false`、`complete=true` 且没有错误，再下载：

```javascript
window.WebRobotDouyin.makeExport('comments-20261117.json');
document.querySelector('#webrobot-export').click();
```

确认下载成功后，放到同一 `raw/` 目录。一级评论与回复保留 `parent_comment_id`，不要只导出屏幕上可见的评论文字。

遇到错误或验证码时，先用 `makeExport('comments-checkpoint-20261117.json')` 下载断点；不要把部分结果命名为完成。验证处理和恢复步骤见 [采集方法手册](docs/collection-method.md)。完成标记只表示本轮接口分页结束，不保证平台隐藏或删除的评论也能取得。

## 归档和下载媒体

只有作品与评论导出文件时，先执行：

```powershell
.\.venv\Scripts\python.exe -X utf8 .\douyin\scripts\archive.py `
  --works .\data\douyin\56893968747\raw\works-20261117.json `
  --comments .\data\douyin\56893968747\raw\comments-20261117.json `
  --root .\data\douyin\56893968747 `
  --download
```

有经过核对的长文全文导出时，另加 `--articles <正文导出文件>`；格式见方法手册。当前未提供独立的长文自动采集入口，不加此参数不能把文章预览当成全文。

`archive.py` 不负责浏览器登录或评论联网采集。它读取导出中的媒体 URL 下载文件；若链接过期，需要重新取得可用链接。

## 判定是否复现成功

至少检查以下内容，而不是只看进程退出码：

- 作品清单：去重、终页 `has_more=0`，与采集时主页数量核对。账号作品数会变化，不应把 138 写成其他日期的固定预期。
- 评论：每条作品的一级评论和所取回复分页到终页，保存原始响应、唯一 CID 与父评论关系；报错不能当作零评论。
- 媒体：查看 `media-status.json` 和每个文件的校验收据，下载成功、可解码且哈希一致；视频要有实际视频流，不能用长文背景音冒充。
- 文案：检查平台截断提示；本次已有 116 条被截断的已知问题，不能因 `caption.txt` 存在就判全文完整。
- 长文：明确是列表预览还是实际全文。图中文字识别和语音转写分别验收，不与媒体下载混同。

当前流程使用专用浏览器会话，已在火鸡面大侠的归档上验证跨日新增作品和评论合并。长期无人值守仍待验证。
