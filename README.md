# AutoMarketIntel 北美改装产品选品系统

当前版本：`v1.0-stable`

AutoMarketIntel 是面向北美汽车改装与汽配产品的本地选品工作台，用于沉淀 Amazon / SellerSprite / ASIN 文本 / 车型适配 / 品类机会评分等数据，并支持持续录入、校对和阶段性评审。

## 当前 V1.0 能力

- 品类机会池：以 Market Analysis 数据为核心，支持 ASIN 样本池、销量、销售额、CR4、有效样本等指标。
- ASIN 产品库：支持粘贴商品文本、ASIN、Amazon URL，沉淀标题、品牌、图片、销量、价格、评分、利润估算和备注。
- 车型与平台：支持车型库、发动机/平台库、ASIN 适配关系、Excel 车型匹配导入。
- 评分体系：保留 Amazon Opportunity Score V1.0，并新增 Hill 评分体系，可切换查看。
- 数据安全：生产/测试数据库隔离，正式服务使用 `172.21.24.25:8000`。
- 后台补全：系统空闲时自动补品类 ASIN 图片、车型 Wiki 图片和简介。

## 启动

双击 `start.bat` 后访问：

`http://172.21.24.25:8000`

使用时请保持启动窗口不要关闭。

## 停止

在启动窗口按 `Ctrl+C`，或双击 `stop.bat` 停止 8000 端口上的生产服务。

## 版本回顾

每个稳定节点会使用 Git tag / GitHub Release / 本地压缩包三种方式保存：

- Git tag：用于代码回退。
- GitHub Release：用于查看每个版本说明和下载源码。
- 本地压缩包：用于保存代码、配置说明和 SQLite 数据快照。

当前建议发布节点：`v1.0-stable`。
