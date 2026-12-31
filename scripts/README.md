# 仓库级工具

根目录的 `scripts/` 放浏览器安装、连接和本地验证工具。平台采集命令分别位于 `douyin/scripts/` 和 `xiaohongshu/scripts/`。

| 用途 | 文件 | 从哪里开始 |
| --- | --- | --- |
| 选择批次和恢复断点 | `sync_run.py` | [两个平台的命令行入口](../README.md#命令行采集) |
| 专用 Edge | `browser/playwright_session.py`、`browser/config/` | [专用 Edge 启动](../douyin/QUICKSTART.md#可见-edge-启动) |
| 连接已安装 Open Browser Use 的 Edge | `browser/edge_connection.py`、`browser/obu.py`、`browser/install.py` | [扩展接入及历史验证](browser/README.md) |
| 本地页面验证 | `browser/probe.py`、`browser/fixtures/` | [浏览器验证记录](../docs/README.md#浏览器) |

本地上游工具及浏览器资料存放在 `runtime/`。运行日志与截图存放在 `output/`。
