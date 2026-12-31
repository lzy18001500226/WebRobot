# Edge 抖音接口样本验证（2026-11-17）

当前 Edge 扩展接入已实际取得火鸡面大侠的作品和评论样本。该验证与此前本地测试页的连续截图测试分别记录。

## 实际结果

- 路径：Open Browser Use 1.1.0 → Edge 扩展 → CDP `Runtime.evaluate` → 页面内同源 `fetch`。
- 在当前连接的 Edge 个人资料中新开作者公开主页，加载现有 `douyin/page/browser_collect.js`；使用其 `request` 方法，仅请求一页作品和一页一级评论。
- 作品接口 `status_code=0`，返回 18 条，`has_more=1`，尚有下一页。
- 作品 `7702662800468743586` 的一级评论接口 `status_code=0`，返回 9 条，`total=9`、`has_more=0`；本轮没有遍历回复。
- 未重新登录，未导出 Cookie；页面请求使用当前浏览器会话。接口成功不单独证明登录身份，因为公开数据也可能允许匿名访问。
- 测试后移除本轮注入的采集对象，关闭本轮新建标签。未运行全账号批量任务。

原始响应和报告保存在本地 Git 忽略目录：

`.\data\douyin\56893968747\probe-edge-20261117-200838`

文件为 `works-page.json`、`comments-page.json`、`report.json`。

## 截图与采集的区别

本轮接口读取不依赖截图、逐作品点击或滚动。此前截图来自 Open Browser Use 通过 Edge 扩展调用 CDP `Page.captureScreenshot`，并非 Codex 内置浏览器截图或 Windows 桌面截图。此前测试在 Edge 最小化时首张成功、第二张 10 秒超时；唯一底层原因尚未确定，见 [截图验证记录](../../docs/browser-use-edge-validation-20261117.md)。

## 验证边界

本轮证明当前 Edge 接入可以取得作品和一级评论样本。没有验证全量作品分页、全部评论与回复、媒体下载或无人值守稳定性。样本文案包含“版本过低，升级后可展示全部信息”，不算完整文案。本轮全流程桌面前后状态一致检查为 false，不能宣称全流程焦点或鼠标完全不变；该字段不能单独确定变化原因。
