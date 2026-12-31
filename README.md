# WebRobot

WebRobot 是抖音和小红书的命令行归档工具，按作者保存公开图文、视频、发布文案、一级评论、回复及来源。可以分批补采、单独刷新评论，或从上次中断的批次继续。

实测环境为 Windows、Python 3.13、Node.js 22、npm 和 Microsoft Edge。采集脚本通过 Playwright CLI 使用专用 Edge 会话，可独立于 Codex 运行。首次在专用窗口登录自己的账号，后续复用同一浏览器资料目录。遇到登录或验证提示时，在原窗口处理后续采。

## 从哪里开始

| 平台 | 入口 | 已验证的范围 |
| --- | --- | --- |
| 抖音 | [平台说明](douyin/README.md) · [运行指南](douyin/QUICKSTART.md) | 火鸡面大侠归档、截断文案补采、评论刷新与去重、新作品入库 |
| 小红书 | [平台说明和样本入口](xiaohongshu/README.md) | 具身漫步的 5 篇新增笔记已入库，首轮清单已归档 68/93 篇，完成批次可复用。[验证记录](xiaohongshu/docs/incremental-validation.md) |
| Boss 直聘 | [接入状态](boss/README.md) | 已预留平台目录 |
| 仓库级浏览器工具 | [连接方式和配置](scripts/README.md) | 专用 Edge 和扩展路线各有独立说明 |

## 命令行采集

在 PowerShell 里克隆仓库并安装两个平台共用的依赖。

```powershell
git clone https://github.com/lzy18001500226/WebRobot.git
Set-Location WebRobot
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\douyin\requirements-lock.txt
```

如果已安装 uv，也可以在仓库根目录使用下面两条命令完成环境创建和依赖安装。

```powershell
uv venv --python 3.13 .venv
uv pip install --python .\.venv\Scripts\python.exe -r .\douyin\requirements-lock.txt
```

按平台启动[抖音会话](douyin/QUICKSTART.md#可见-edge-启动)或[小红书会话](xiaohongshu/README.md#分批续采)，登录并打开目标作者主页。下面的示例各试采一条，选择对应平台的命令执行。`--session` 填实际会话名，`--account` 指定账号目录，`--profile-id` 填作者主页网址中 `/user/` 或 `/user/profile/` 后的标识，去掉问号及后面的参数。已建档的作者可以省略 `--profile-id`。

```powershell
$python = '.\.venv\Scripts\python.exe'
$creator = (Get-Content .\douyin\config\accounts.json -Raw -Encoding UTF8 | ConvertFrom-Json).creators[0]
& $python -X utf8 .\douyin\scripts\sync.py --session webrobot-douyin-visible --account $creator.douyin_id --profile-id $creator.sec_user_id --limit 1
& $python -X utf8 .\xiaohongshu\scripts\sync.py --session webrobot-xhs --account 1382840706 --profile-id 61f036ec0000000010006548 --limit 1
```

默认处理 1 条未归档作品及其评论和回复，`--limit 0` 选择全部。数量限制作用于本批作品，程序仍需读取作者目录。用 `--comments-only` 刷新已归档作品的评论，新增记录按 ID 合并到对应作品目录下的 `comments-current.json`。

中断后，复制终端输出的 `Run` 目录，使用同一平台和账号运行 `--resume-from`。续采时采用原批次的模式和数量，已完成的批次会直接跳过。以下以小红书为例。

```powershell
# 刷新已归档笔记的评论
& $python -X utf8 .\xiaohongshu\scripts\sync.py --session webrobot-xhs --account 1382840706 --comments-only --limit 1

# 仅在续采时使用，将路径替换成实际输出的目录
$run = '.\data\xiaohongshu\1382840706\runs\sync-<批次时间>'
& $python -X utf8 .\xiaohongshu\scripts\sync.py --session webrobot-xhs --account 1382840706 --resume-from $run
```

每批的 `done.json` 记录处理结果。检查 `articles_to_review` 中需要另行补正文的抖音长文，以及 `reply_count_mismatches` 或 `comment_gaps` 中的平台统计差额。归档只覆盖当前账号可访问的内容，网站改版、访问限制和登录过期都可能中断运行。

## 目录约定

```text
WebRobot/
  douyin/
    scripts/    抖音运行入口
    core/       分页、归档与运行状态
    page/       在抖音页面中执行的 JavaScript
    config/     账号与上游参考版本
    tests/      抖音离线测试
    docs/       抖音运行与实测记录
  xiaohongshu/
    scripts/    小红书采集、归档和评论更新
    page/       主页与笔记详情读取
    docs/       小红书操作说明
  boss/         Boss 直聘接入目录
  scripts/
    sync_run.py 批次参数、断点与完成记录
    browser/    浏览器连接、安装、配置和验证工具
  docs/         项目约定及实测记录的索引
  data/         按平台、账号和作品 ID 保存的归档与断点
  runtime/      本地浏览器资料和上游工具
  output/       截图、日志和临时验证产物
  .venv/        本机 Python 环境
```

采集结果写入 `data/<平台>/<账号ID>/`，同一作品按 ID 对照。账号归档的 `raw/` 保存原始响应，`runs/` 保存每次运行的结果和断点，`posts/` 保存按作品归档的文件。登录状态留在专用浏览器资料里。`data/`、`runtime/`、`output/` 和 `.venv/` 均由 Git 忽略。

新增平台在相应的 `<平台>/scripts/` 放命令入口。仓库根目录的 `scripts/browser/` 放各平台可用的浏览器工具。

## 本地验证

从仓库根目录运行。第一次设置 Python 环境可按 [依赖安装说明](douyin/QUICKSTART.md#准备环境) 操作。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s .\douyin\tests -t .
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s .\xiaohongshu\tests
node .\douyin\tests\test_browser_collect.cjs
```

这些检查使用本地样本。历次真实数据的覆盖范围可从 [实测记录索引](docs/README.md) 查看。

每次采集遵循根目录的 [AGENTS.md](AGENTS.md)。日常采集的文件保留方式、重复证据及清理候选见 [空间盘点](docs/storage.md)。
