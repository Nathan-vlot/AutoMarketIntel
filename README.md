# 改装产品选品工作台

本系统是一个本地网页工具，用于收集、识别、录入和分析北美汽车改装产品数据，并逐步沉淀公司自己的选品评分体系。

## 打开方式

双击：

`start.bat`

然后浏览器会打开：

`http://127.0.0.1:8000`

使用时请保持启动窗口不要关闭。

## 停止方式

最温和的方式：在 `start.bat` 的黑色窗口里按 `Ctrl+C`，按提示确认结束。

也可以双击：

`stop.bat`

它会查找本机 `8000` 端口上的服务，先询问再停止，不会使用强制结束参数。SQLite 数据会在每次录入/导入时自动写入，不需要退出前手动保存。

## 文件夹说明

- `data/uploads`：上传文件归档目录。
- `data/uploads/B076G82DX3_JDMSPEED火花塞线`：推荐的 ASIN 文件夹命名方式。
- `data/uploads/_未识别ASIN`：系统暂时无法从文件名或表格内容识别 ASIN 的文件。
- `data/product_selection.sqlite`：本地数据库。
- `data/outputs`：导出的中文 Excel 主控表。

## 上传归档规则

推荐文件名包含 ASIN 和备注，例如：

- `B076G82DX3_JDMSPEED火花塞线_卖家精灵销量.xlsx`
- `B076G82DX3_JDMSPEED火花塞线_Amazon详情页.png`

系统上传时会自动建立：

`data/uploads/B076G82DX3_JDMSPEED火花塞线/`

你也可以自己手动建立 ASIN 文件夹，把相关文件放进去。点击网页里的“重新扫描文件夹并重建数据”后，系统会递归读取这些文件。

## 已有功能

- 上传 Excel/CSV/截图。
- 截图 OCR，中英文混合识别。
- 人工录入非亚马逊、非卖家精灵体系的数据。
- 选品排行榜。
- 单 ASIN 趋势分析：销量、BSR、关键词。
- 多 ASIN 对比。
- 按 ASIN 删除旗下相关数据。
- 保存当前评分版本，形成评分历史。
- 导出中文 Excel 主控表。

## 当前评分逻辑

当前默认权重：

- 需求分：30%
- BSR 分：20%
- 销售额分：15%
- 评论壁垒分：10%
- 人工判断分：25%

下一步可以把权重做成网页可编辑，并增加改装赛道、适配车型、供应链、合规风险等更细的评分维度。
## AutoMarketIntel v0.2 Refactor Status

The current stable entry point is still `start.bat` or `python app.py`.

Phase 1 prepares the lightweight v0.2 structure and documentation only. It does not move or delete the legacy database at `data/product_selection.sqlite`, and it does not replace the existing static UI.

Backup strategy:

- GitHub stores code and documentation.
- SQLite stores the system data.
- Excel Export is the human-readable report view and is saved under `data/exports/AutoMarketIntel_Master_YYYYMMDD_HHMMSS.xlsx`.
- Full project backup is manual: compress the whole project folder and name the archive by date.

See:

- `docs/PROJECT_STRUCTURE.md`
- `docs/DATA_DICTIONARY.md`
- `docs/BACKUP_POLICY.md`
- `docs/VERSION_LOG.md`
