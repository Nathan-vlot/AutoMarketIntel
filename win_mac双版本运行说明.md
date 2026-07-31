# AutoMarket Windows / Intel Mac 运行说明

这个文件夹是 Windows 与 Intel Mac 共用的迁移版本，并非只能在 Mac 上运行。

正式数据库：

`data/production/prod.sqlite`

迁移时保留的只读快照：

`data/migration_snapshot/prod_mac_intel_migration_20260731.sqlite`

## 使用前的重要说明

- 建议先把整个 `AutoMarket` 文件夹从 OneDrive 复制到当前电脑的本地目录，再启动系统。
- OneDrive 文件夹主要用于迁移和停机备份，不建议直接在同步目录中长期运行。
- 不要让 Windows 和 Mac 同时打开、写入同一份 SQLite 数据库。
- 换电脑前，先停止旧电脑上的系统，再复制最新的 `data/production/prod.sqlite`。

两个平台打开系统的地址均为：

`http://127.0.0.1:8000`

## Windows 使用方法

### 第一次运行

双击：

`install.bat`

安装完成后双击：

`start.bat`

### 后续启动

双击：

`start.bat`

### 停止系统

双击：

`stop.bat`

Windows 会使用独立环境 `.venv-win`，不会与 Mac 的运行环境混用。

## Intel Mac 使用方法

建议先把项目复制到 Mac 本地目录，例如：

`~/AutoMarket`

### 第一次运行

打开“终端”，执行：

```bash
cd ~/AutoMarket
chmod +x *.command
./AutoMarket_Mac.command
```

脚本会自动检查 Python、创建 `.venv-mac`、安装依赖、启动系统，并打开浏览器。

如果电脑没有 Python 3.11 或更高版本，可以先安装 Homebrew，再执行：

```bash
brew install python@3.12
```

### 后续启动

双击 `AutoMarket_Mac.command`，或在终端执行：

```bash
./start_mac.command
```

### 停止系统

在启动窗口按 `Control+C`，或者另开终端执行：

```bash
./stop_mac.command
```

Mac 会使用独立环境 `.venv-mac`，不会与 Windows 的运行环境混用。

## 换电脑时的数据迁移

1. 停止旧电脑上的 AutoMarket。
2. 确认 `data/production/prod.sqlite` 已完整复制或同步。
3. 把整个项目文件夹复制到新电脑的本地目录。
4. 在新电脑首次运行对应平台的安装入口。
5. 打开系统后检查品类、ASIN、车型和平台数据是否正常。

如果正式数据库意外损坏，可保留当前文件后，再使用迁移快照进行恢复；不要直接覆盖唯一的数据副本。
