# iphone-usb

用 `uv` 安装的 iPhone USB 命令行工具：设备检测、基带与 SIM 状态、完整本地备份、硬盘占用分析，以及自动刷新且带预计完成时间的网页。

使用 [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) 调用 iPhone 的诊断和 `mobilebackup2` 服务。备份使用标准 Apple 本地备份结构，不自定义数据格式。

## 安装

需要 macOS、[uv](https://docs.astral.sh/uv/) 和可传输数据的 USB 线。需要 Python 3.12 或更高版本，uv 可管理 Python。首版在 macOS 上验证；不声明支持 Windows。

```sh
uv tool install --python 3.12 'git+https://github.com/v1xingyue/iphone-usb.git@v0.2.0'
iphone-usb --help
```

不安装，直接运行：

```sh
uvx --python 3.12 --from 'git+https://github.com/v1xingyue/iphone-usb.git@v0.2.0' iphone-usb devices
```

## 检测与连接

```sh
iphone-usb devices
iphone-usb pair
iphone-usb diagnose --samples 2 --interval 5 --hardware
iphone-usb logs --seconds 15
iphone-usb restart --yes
```

连接手机，解锁并在手机上确认信任。多台设备连接时使用 `--udid DEVICE_UDID`（放在相应子命令后）。重启后需在手机上输入锁屏密码。工具不接受或保存锁屏密码。

诊断不会输出完整 IMEI / ICCID。设备列表会显示 UDID，日志可能含个人信息，请自行脱敏后分享。`BBNotReady`、空字段或驱动注册状态都不能单独证明硬件损坏；USB 接口返回的状态可能不完整。此工具不是苹果官方硬件诊断工具。

## 直接备份到移动硬盘

先挂载硬盘，并创建目标目录，例如将以下 `MyDisk` 替换为实际卷名：

```sh
mkdir -p '/Volumes/MyDisk/iPhone-Backups'
iphone-usb backup --output '/Volumes/MyDisk/iPhone-Backups' --unencrypted
```

- 每次创建新的时间戳目录，不覆盖以前的备份。目标目录必须已经存在，避免硬盘未挂载时意外写入 Mac 内置盘。
- 默认保留设备现有的加密设置。`--unencrypted` 仅在设备已关闭备份加密时允许继续；不会自动移除加密或索要旧备份密码。
- 未加密备份不包含健康数据、已存储密码等。iCloud 同步内容、已从设备卸载的内容，以及 Apple 本地备份服务本身排除的内容不保证存在于备份中；备份不是手机存储的逐字节镜像。
- 备份准备阶段可能长时间显示 0%，期间手机在扫描文件。只有手机实际显示授权提示时才需要在手机上输入密码。
- 前台运行备份命令。保持终端、手机、硬盘和 Mac 连接；退出或中断备份进程会停止备份。关闭进度页面不会停止备份。
- 完成传输后校验 plist、快照状态和未加密的 Manifest.db。加密备份仅校验可读取的 plist，不解密数据库。这不是逐文件内容校验，也不是实际恢复测试。

## 实时进度和预计完成时间

使用备份命令打印的本次目录：

```sh
iphone-usb monitor '/Volumes/MyDisk/iPhone-Backups/RUN_DIRECTORY' --open
iphone-usb status '/Volumes/MyDisk/iPhone-Backups/RUN_DIRECTORY' --watch
```

网页默认监听 `http://127.0.0.1:8765`，每 2 秒刷新；备份状态每 5～15 秒更新。端口冲突时使用 `--port 8766`。该服务仅绑定本机，不上传数据。

预计剩余和预计完成时刻优先使用最近约 3 分钟的进度；样本不足时使用整体平均值并标注粗略估计。准备阶段、停滞或状态超过 90 秒未更新时不承诺完成时间。文件类型、USB 速度和磁盘状态会影响估算。即使传输进度达到 100%，也必须等到状态为 `complete` 才算本次命令完成。

也支持之前使用的 `backup-run-status.json`，可把文件路径直接传给 `monitor` / `status`。

## Finder 恢复

备份不由 Finder 启动、也不在 Finder 默认目录中，所以 Finder 可能不显示进度或最近备份时间。完成后可检查并将备份注册到 Finder：

```sh
iphone-usb verify '/Volumes/MyDisk/iPhone-Backups/RUN_DIRECTORY/DEVICE_UDID'
iphone-usb finder-link '/Volumes/MyDisk/iPhone-Backups/RUN_DIRECTORY'
iphone-usb finder-link '/Volumes/MyDisk/iPhone-Backups/RUN_DIRECTORY' --apply
```

`finder-link` 默认只展示计划。`--apply` 创建 `~/Library/Application Support/MobileSync/Backup` 符号链接，若已有符号链接会先保留旧链接；若已有真实目录则拒绝替换，避免覆盖已有备份。一次链接展示一个运行目录里的备份，需要切换时重新执行。硬盘卷名或路径改变会导致链接失效。

之后重新打开 Finder，选择 iPhone → 管理备份 / 恢复备份。恢复时硬盘必须连接，目标 iPhone 的系统通常需不低于备份系统版本。不同系统的兼容性以 Finder 实际验证为准；首版尚未做真实设备恢复测试。

## 核对硬盘空间

```sh
iphone-usb disk-usage '/Volumes/MyDisk'
iphone-usb disk-usage '/Volumes/MyDisk' --json --report './disk-usage.json'
```

按根目录项目统计文件内容字节数和实际分配字节数，包括 `.Trashes` 等隐藏目录。不会跟随符号链接或进入其他挂载盘，也不删除文件。读取错误会列入 JSON，并以退出码 2 表示不完整结果。大量小文件可能明显放大 ExFAT 的实际占用；删除但尚未清空的废纸篓也仍占空间。占用分析不是硬盘健康或文件系统完整性检查，统计时增删文件会影响结果。其他错误退出码为 1，中断为 130。

## 给 Agent 使用

仓库包含 [iphone-usb skill](skills/iphone-usb/SKILL.md)，支持自动匹配相关任务，也可用 `$iphone-usb` 显式调用。

安装 CLI 后，克隆仓库并安装 skill（已存在同名 skill 时先检查，避免覆盖）：

```sh
git clone https://github.com/v1xingyue/iphone-usb.git
mkdir -p ~/.codex/skills
cp -R iphone-usb/skills/iphone-usb ~/.codex/skills/iphone-usb
```

使用 `~/.agents/skills` 的 Agent，可将 skill 安装到该目录。重新打开会话以刷新技能发现。例如：

> 使用 $iphone-usb 检查连接的 iPhone，先读取基带和 SIM 状态。

> 使用 $iphone-usb 将手机备份到我指定的移动硬盘，并打开带预计完成时间的进度页面。

## 开发

```sh
uv sync --locked
uv run ruff check .
uv run pytest
uv build
uv run iphone-usb --help
```

测试覆盖预计完成时间、停滞与旧状态、磁盘占用、备份元数据损坏、加密设置保护，以及 Finder 链接保留。测试不重启、不清空、不恢复真实手机。

MIT License · v1xingyue · qixingyue@gmail.com
