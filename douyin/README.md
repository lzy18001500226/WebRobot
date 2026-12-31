# 抖音

保存作品信息、文案、长文正文、评论与回复，以及图片和视频。账号配置放在 [accounts.json](config/accounts.json)。准备环境与登录方式见 [运行指南](QUICKSTART.md)，数据完整性与后续更新规则见 [采集手册](docs/collection-method.md)。

## 运行入口

| 任务 | 入口 | 输出 |
| --- | --- | --- |
| 首次归档、增量更新或断点续采 | [scripts/sync.py](scripts/sync.py) | 使用已登录的专用 Edge 会话，按批保存作品、评论与媒体。[运行示例](../README.md#命令行采集) |
| 补齐已截断的发布文案 | [scripts/caption_collect.py](scripts/caption_collect.py) | 在已选中的专用 Edge 标签按作品清单读取。校验后写 `caption.full.txt` 和来源记录 |
| 用专用 Edge 采集作品和评论分页 | [scripts/playwright_collect.py](scripts/playwright_collect.py) | 支持可见或无界面 Playwright 会话，运行结果与断点写入 `runs/`。媒体由归档入口处理 |
| 导入已保存的响应并校验媒体 | [scripts/archive.py](scripts/archive.py) | 用原始响应生成目录、文本和媒体校验记录。部分导出先写入当次运行目录 |
| 合并已采集的新评论 | [scripts/merge_comments.py](scripts/merge_comments.py) | 按作品和评论 ID 去重，预览计数或保存为独立导出 |
| 归档新增作品 | [scripts/import_new_works.py](scripts/import_new_works.py) | 对照正式目录预览，准备待补采的作品，再校验并入库 |
| 使用 Open Browser Use 扩展 | [scripts/edge_collect.py](scripts/edge_collect.py) | 支持此前普通 Edge 扩展路线的分页和续采 |

`scripts/headless_collect.py` 保留旧入口的参数用法，文件路径随本次调整迁入 `scripts/`。`core/` 放分页、断点与归档实现，`page/` 放页面 JavaScript，`config/` 放账号和上游参考版本，`tests/` 放离线检查。

使用 [新作品入库](QUICKSTART.md#新作品入库) 时，已存在的作品 ID 会跳过。旧作品新增的评论继续使用评论合并入口。

## 数据和当前进度

火鸡面大侠（`56893968747`）的正式归档在 `data/douyin/56893968747/`。从 `catalog.csv` 找作品，`posts/<作品ID>/` 保存配文、评论与媒体。`caption.txt` 保留列表返回值，详情页补得的全文见 `caption.full.txt`。`caption-backfill-status.json` 记录补采范围。

- 2026-11-17 首轮归档涵盖当时的 138 条作品、261 条评论和回复、450 个校验通过的媒体文件及两篇长文正文。[首轮归档记录](../docs/douyin-full-archive-20261117.md)
- 2026-11-19 核对了主页显示的 137 条作品，均在旧归档内。已补齐 116 条已知截断配文，专用可见 Edge 实测了单标签补采。[文案复现步骤](QUICKSTART.md#补齐已截断的发布文案)
- 2026-12-03 使用专用可见 Edge 刷新了当日作品列表中 136 条作品的评论与回复，198 页全部走到各分支终页。对照旧档追加 9 条一级评论、4 条回复，合并后 274 条。再次合并同一输入时新增为 0。4 个回复分支的统计数量与实际返回数量不一致，详见 `data/douyin/56893968747/runs/playwright-20261203-135744-671688/report.json`。无人值守仍待验证。[合并操作](QUICKSTART.md#合并新增评论)
- 同一轮发现的 7 条新图文已加入正式归档，共 42 张校验过的图片。6 条截断配文已补齐，其余 1 条与详情页核对一致。正式目录累计 145 条历史作品、492 个媒体文件和 274 条评论及回复。新增批次的验收记录在 `data/douyin/56893968747/runs/playwright-20261203-135744-671688/new-works/promotion.json`。
