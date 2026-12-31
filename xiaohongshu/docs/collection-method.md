# 小红书采集方法

## 当前批量入口

通过 [小红书运行指南](../README.md#分批续采) 的命令，在已登录的专用 Edge 会话中逐屏读取主页可见卡片，按笔记 ID 排除已入库项目。详情采集只读取所选笔记页面。图集用轮播箭头逐页检查，评论区逐次下滑并展开可见的回复。当根评论到达末尾且回复加载结束时，记录页面标示数、实际可见行数及所属关系。媒体允许从页面实际显示的地址保存，收据含解码结果、尺寸或时长及 SHA-256。

## 11 月 17 日样本路径

用户在 Codex 内置浏览器登录 → 搜索并核对公开账号 → 通过 CDP 检查网页本身的网络请求 → 复用网页已经初始化的 API 请求客户端 → 按接口游标取目录、评论与回复 → 导出 JSON → 本地下载媒体并解码校验。

本轮操作没有占用 Windows 系统鼠标，没有从 Edge 迁移 Cookie，也没有运行 MediaCrawler 主程序或单独实现请求签名。当前只验证了 `www.xiaohongshu.com` 国内页面；之前观察到的 `rednote.com` 路径没有通过登录后采集验收。

## 浏览器侧复现要点

1. 使用 Codex 浏览器工具连接已登录标签，读取当前工具文档，启用该标签的 `cdp` 能力；先通过页面搜索确认账号。
2. CDP `Network.enable` 后，记录事件游标，再打开一篇笔记；从 `Network.requestWillBeSent`、`Network.responseReceived` 核对真实请求。读取指定内容请求的响应体，不批量输出登录信息、Cookie 或无关用户信息。
3. 本次网页暴露 `window.webpackChunkxhs_pc_web`。在已经加载的模块函数中查找 `getApiSnsWebV2CommentPage`、`getApiSnsWebV1UserPosted` 等名称，取得已初始化模块的导出函数。测试时模块为 `25717`；**模块 ID 与压缩后的导出名可能随网站构建变化，不能作为长期固定接口。** 这一步使用 CDP，不能改成受只读限制的 DOM evaluate。
4. 本次模块的调用对应关系如下。请求参数使用 camelCase，由网站客户端转换、鉴权并发送；返回值也已转换为 camelCase。

| 用途 | 本次导出名 | 实际接口 | 核心参数 |
| --- | --- | --- | --- |
| 账号笔记列表 | `t8` | GET `/api/sns/web/v1/user_posted` | `params: {userId, num, cursor, imageFormats, xsecToken, xsecSource}` |
| 笔记详情 | `an` | POST `/api/sns/web/v1/feed` | `{sourceNoteId, imageFormats, extra, xsecSource, xsecToken}` |
| 一级评论 | `S9` | GET `/api/sns/web/v2/comment/page` | `params: {noteId, cursor, topCommentId, imageFormats, xsecToken}` |
| 评论回复 | `z1` | GET `/api/sns/web/v2/comment/sub/page` | `params: {noteId, rootCommentId, num, cursor, topCommentId, imageFormats, xsecToken}` |

5. `xsecToken` 来自对应公开主页或笔记链接/列表条目，不使用其他笔记的令牌替代。列表和评论从空游标开始，后续使用响应 `cursor`；回复先保留内嵌 `subComments`，再从 `subCommentCursor` 获取剩余回复。
6. 每页保存输入游标、返回游标、`hasMore` 和数据；按 `noteId` / 评论 `id` 去重。只有根评论与所有回复分页均已结束，才可声明评论范围取完。展示数量、分页终止和实际去重数量分别记录。
7. 一次只发一个内容请求，分页测试间隔约 1.5 秒。后续请求使用 12 秒等待上限；超时后停止并检查，不能认为外层超时保证底层请求已取消，也不能直接无限重发。验证码、鉴权失败和 HTTP 错误必须单独记录，不能记作零条数据。
8. 导出只保留所需内容，剔除响应中当前登录者的顶层 `userId`，不导出 Cookie、浏览器配置或账号私信。临时采集对象用完后删除，不保留请求拦截器。

以上记录对应 11 月 17 日的样本验证。当前批量入口使用页面上可见的卡片和评论，运行方式见[命令行采集](../../README.md#命令行采集)。

## 本地媒体下载复现

现有环境：`.\.venv`，依赖版本沿用 [抖音环境锁文件](../../douyin/requirements-lock.txt)。从仓库根目录用 PowerShell 执行：

```powershell
& '.\.venv\Scripts\python.exe' `
  '.\xiaohongshu\scripts\archive_sample.py' `
  '.\data\xiaohongshu\1382840706\probe-20261117\probe.json'
```

脚本只处理导出中有详情的样本；不下载账号目录中其余笔记。图片优先使用网页 `WB_DFT` 地址，视频使用详情返回的最高分辨率流与备用地址，不通过猜测路径获取媒体。图片全部解码；视频同时完整解码音频与视频，核对流大小、时长，并计算 SHA-256。

媒体地址可能过期，失效时需要浏览器重新获取对应详情。`WB_DFT` 图像可能低于接口标注的原图尺寸，因此“所有图片页已取得”和“原始分辨率图片已取得”应分开描述。

## 当前验收边界

[11 月 17 日的样本](validation-20261117.md)记录了首次目录与详情分页测试。[增量验证记录](incremental-validation.md)覆盖新笔记入库、评论更新、重复运行和访问限制。
