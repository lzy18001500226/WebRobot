# 小红书

从指定作者的公开主页读取笔记清单，归档发布文案、图片或视频、一级评论及回复。

从空目录开始可使用 [scripts/sync.py](scripts/sync.py) 采集并归档，参数见[命令行采集](../README.md#命令行采集)。首次生成快照时由 `--profile-id` 指定目标作者主页中的 24 位 ID，后续沿用该作者目录。

样本归档用 [scripts/archive_sample.py](scripts/archive_sample.py)，输入为已经导出的笔记样本 JSON。跨批次核对笔记 ID 和样本评论 ID 用 [scripts/preview_incremental.py](scripts/preview_incremental.py)。浏览器内读取和样本格式见 [采集方法](docs/collection-method.md)。

历史补采先用 [scripts/plan_history.py](scripts/plan_history.py) 对照已观测的笔记清单与正式目录，优先安排可复用的旧样本。采集入口 [scripts/collect_visible.py](scripts/collect_visible.py) 使用已登录的专用浏览器会话，逐篇核对作者和笔记 ID，读取文案、轮播图或视频、一级评论和回复。归档入口 [scripts/archive_visible_batch.py](scripts/archive_visible_batch.py) 校验媒体和来源后入库。已有正式笔记用 [scripts/merge_note_comments.py](scripts/merge_note_comments.py) 合并新评论，更新写入作品目录的 `comments-current.json`。首份采集记录仍在 `comments.jsonl`。

## 分批续采

从仓库根目录执行。已有专用 Playwright 会话时，选中小红书标签并使用实际会话名。首次建立专用 Edge 会话可执行下面的命令，登录后回到作者主页。

```powershell
$repo = (Get-Location).Path
$session = 'webrobot-xhs'
$url = 'https://www.xiaohongshu.com/user/profile/61f036ec0000000010006548'
$artifacts = Join-Path $repo 'output\playwright\xhs'
New-Item -ItemType Directory -Path $artifacts -Force | Out-Null
Push-Location -LiteralPath $artifacts
try {
    npx.cmd --yes --package @playwright/cli@0.1.24 playwright-cli -s=$session open $url --browser=msedge --headed --profile="$repo\runtime\headless-browser\profiles\xhs-visible"
} finally {
    Pop-Location
}
```

用 [sync.py](scripts/sync.py) 可直接执行整批流程。分步执行时，在新的账号批次目录运行 `--snapshot-only` 逐屏读取当前清单，再由计划命令按 ID 选择正式目录尚未收录的笔记。

```powershell
$python = '.\.venv\Scripts\python.exe'
$account = '.\data\xiaohongshu\1382840706'
$run = "$account\runs\refresh-20261204-example"
$plan = "$run\archive-plan.json"
$session = 'webrobot-xhs'
New-Item -ItemType Directory -Path $run
& $python -X utf8 .\xiaohongshu\scripts\collect_visible.py --run-dir $run --session $session --snapshot-only --profile-id 61f036ec0000000010006548
& $python -X utf8 .\xiaohongshu\scripts\plan_history.py `
  --account-root $account --snapshot "$run\visible-snapshot.json" --limit 16 --output $plan
& $python -X utf8 .\xiaohongshu\scripts\collect_visible.py --run-dir $run --plan $plan --session $session
& $python -X utf8 .\xiaohongshu\scripts\archive_visible_batch.py --run-dir $run --plan $plan
```

续采使用原计划，重跑采集和归档两条命令。已经落盘的浏览器采集和已经归档的有效媒体会复用。媒体入库前检查解码和 SHA-256。评论区可见内容出现在 `comments.jsonl`，用评论 ID 去重并保存每条回复所属的一级评论 ID。已到页面末尾并展开可见回复后，如实际读到的数量少于页面标示，收据会保留 `comment_coverage` 和 `comments_declared`。这类笔记的评论仍需复核。其余未完成项见批次 `capture-report-*.json` 和 `partial-captures/`。

遇到安全限制、登录或验证，或页面操作失败后无法核实浏览器状态时，采集会结束并报告 `paused`。`pending_unvisited` 列出本次未打开的笔记。恢复之前先确认同一窗口能打开目标笔记及其评论区。发现页能加载只表明该页可访问。

刷新已有笔记的评论时，使用新批次和包含正式笔记 ID 的计划文件。运行 `collect_visible.py --comments-only` 保存 `comment-captures/<笔记ID>.json`，再用 `merge_note_comments.py --capture <该文件> --apply` 合并。正在补采的长评论区可用 `--comment-steps` 扩大单篇可执行的页面动作数。

2026-12-04 对同一作者实测增量。主页滑至底部后共观察到 93 个笔记 ID，包含 11 月 17 日记录的全部 88 个，另有 5 个未见于旧目录。使用 [scripts/archive_visible_batch.py](scripts/archive_visible_batch.py) 将这 5 篇的配文、41 张图片、1 条视频和 11 条评论及回复加入账号正式归档。相同批次复跑复用了 5 篇，全部文件的哈希与修改时间均未变化。另在一篇旧笔记的样本中识别出 1 条未收录的一级评论 ID。历史笔记的全量归档和全账号评论增量仍待验证。[增量验证记录](docs/incremental-validation.md)

2026-11-17 已在 Codex 内置浏览器完成首轮实测。用户登录后，访问 `www.xiaohongshu.com`，确认“具身漫步”小红书号为 `1382840706`，主页 ID 为 `61f036ec0000000010006548`。网页请求客户端可以直接获取目录、详情、一级评论及回复分页，不需要逐条打开或滚动评论区。

11 月 17 日样本实测结果：

- 目录分页 3 页已结束，去重 88 篇（86 图文、2 视频）；搜索显示 89 篇，相差 1 篇，原因待确认。
- 一篇图文的 383 字符发布文案、7 张图片、1 条根评论和 1 条回复已保存；图片是网页 `1080×1800` 版本，未取得原始 `1440×2400` 版本。
- 另一篇笔记连续取得两页根评论；其中一个回复分支 7 条已到末页，其余评论没有取完。
- 一条 61.508435 秒 MP4 和封面已下载；视频与音频全部解码通过。
- 共 9 个媒体文件、4,853,780 字节，均有 SHA-256 和解码结果。账号全量归档、无人值守和定时任务尚未验收。

该轮样本保存在 `data/xiaohongshu/1382840706/probe-20261117/`。后续批次的浏览器采集入口为 `collect_visible.py`。

具体证据见 [首轮验证记录](docs/validation-20261117.md)，复用方式和限制见 [采集方法](docs/collection-method.md)。平台运行数据与来源字段保存在账号目录，运行数据由 Git 忽略。
