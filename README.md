# AutoMarketIntel 北美改装产品选品系统

当前版本：`v1.1-stable`

AutoMarketIntel 是面向北美汽车改装与汽配产品的本地选品工作台，用于整理 Amazon、SellerSprite、ASIN、品类市场、车型适配和发动机平台数据，并支持持续录入、校对与立项分析。

## 当前能力

- 品类机会池：销量、销售额、价格带、品牌/卖家集中度、趋势和机会判断。
- ASIN 产品库：标题、品牌、卖家、图片、价格、评分、评论量、销售数据和附件。
- 车型与平台：车型库、发动机平台库、ASIN 多车型/多平台适配关系。
- 二级市场：按改装用途、发动机平台和车型范围拆分品类市场。
- 数据清洗：排除无效样品、OEM 产品和指定品牌，并统一汇总口径。
- 立项支持：导出品类销量、竞对价格带、适配范围和二次分析数据。

## Windows 启动

第一次使用双击 `install.bat`，以后双击 `start.bat`。

停止系统时双击 `stop.bat`。

## Intel Mac 启动

第一次使用，在终端进入项目目录并执行：

```bash
chmod +x *.command
./AutoMarket_Mac.command
```

以后可以双击 `AutoMarket_Mac.command`，或执行 `./start_mac.command`。

## 访问地址

两个平台均使用：

`http://127.0.0.1:8000`

## 数据与迁移

- 正式数据库：`data/production/prod.sqlite`
- 迁移快照：`data/migration_snapshot/prod_mac_intel_migration_20260731.sqlite`
- Windows 使用 `.venv-win`，Intel Mac 使用 `.venv-mac`。
- 建议从 OneDrive 复制到本地目录后运行。
- 不要让 Windows 和 Mac 同时写入同一份云端 SQLite 数据库。

详细步骤见 `win_mac双版本运行说明.md`。

## 版本保存

稳定节点通过 Git tag、GitHub Release 和完整迁移压缩包保存。代码仓库不提交虚拟环境、临时缓存或运行数据库；数据库随 Release 迁移包单独保存。
