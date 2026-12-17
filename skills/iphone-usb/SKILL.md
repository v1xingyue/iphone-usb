---
name: iphone-usb
description: 使用 iphone-usb CLI，通过 USB 检测真实 iPhone 的基带与 SIM、备份到移动硬盘、显示带预计完成时间的进度，并让 Finder 发现完成的备份。适用于 macOS，不用于模拟器或 iCloud 账户管理。
---

# iPhone USB

使用 `iphone-usb` CLI 完成用户要求的操作，不重新实现配对、重启或备份协议。

## 工具与连接

先检查 `command -v iphone-usb` 和 `iphone-usb --version`。缺少 CLI 时安装：

```sh
uv tool install --python 3.12 'git+https://github.com/v1xingyue/iphone-usb.git@v0.2.0'
iphone-usb devices
iphone-usb --help
```

未找到设备时检查解锁、数据线及 USB 连接。USB 被识别不代表已通过信任；必要时运行 `iphone-usb pair`，让用户在手机上确认，不收集锁屏密码。多台设备时按用户选择，在设备子命令后传 `--udid DEVICE_UDID`。

按已有授权执行，不重复确认。只读诊断请求不包含重启、新备份或修改 Finder 目录的授权。不要在系统安装、备份或恢复进行时重启手机。

## 诊断与重启

```sh
iphone-usb diagnose --samples 2 --interval 5 --hardware
iphone-usb logs --seconds 15
```

区分观测与推测：`BBNotReady` 表示当前基带未就绪；USB 字段缺失不等于手机本机也缺失 IMEI 或固件，不能单独证明硬件损坏。结合手机「设置 → 通用 → 关于本机」及重启后的结果判断。驱动注册成功也不能证明硬件工作正常。

用户已要求重启、且当前没有系统安装或数据传输时，运行 `iphone-usb restart --yes`。之后等待重新连接，必要时让用户在手机上输入锁屏密码，再复查；暂时断连不是硬件损坏的证据。

## 外置硬盘备份

确认实际挂载路径、目标目录和可用空间，不能照搬示例卷名。只在已确认挂载的硬盘内创建备份子目录；磁盘未挂载时不能创建同名 `/Volumes/...` 本地目录代替。

```sh
iphone-usb backup --output '/Volumes/DISK/iPhone-Backups'
```

默认保留手机已有加密设置。用户明确要求不加密时添加 `--unencrypted`；若设备已开启加密，此参数会拒绝继续，不会移除加密。未加密备份不含健康数据、已存储密码等，应如实说明并保留用户选择。

记录命令打印的本次运行目录和执行会话。不要为了查进度再次启动备份。准备阶段可能长时间为 0%，手机正在扫描文件。备份日志的密码通知不代表授权界面仍在阻塞；用户没看到弹窗时应检查进度，必要时短时采集日志，确认 `BackupAgent2` 是否仍在扫描或传输。

保持备份进程、手机、硬盘和 Mac 运行。关闭监控页面不会停止备份；中断备份进程会停止。不要同时从 Finder 再发起备份、更新或恢复。

## 进度与预计完成时间

```sh
iphone-usb status '/Volumes/DISK/iPhone-Backups/RUN_DIRECTORY'
iphone-usb monitor '/Volumes/DISK/iPhone-Backups/RUN_DIRECTORY' --open
```

也可直接传 `backup-run-status.json`，包括早期脚本的状态文件。端口冲突时使用 `--port 8766`，不要结束不属于本任务的服务。

用户询问比例时读取最新状态，不重复旧数值。预计时间基于最近进度，初期按整体均速只能粗略估计；准备、停滞或超过 90 秒未更新时不能承诺完成时刻。图表只呈现实际测到的进度变化，不伪造传输速度。传输比例 100% 后还可能在校验，只有任务成功返回且 `state` 为 `complete` 才报告完成。

## Finder 恢复目录

备份直接写入自定义目录，Finder 不一定显示进度或最近备份时间。用户要求配置 Finder 时，先确认备份完成：

```sh
iphone-usb verify '/Volumes/DISK/iPhone-Backups/RUN_DIRECTORY/DEVICE_UDID'
iphone-usb finder-link '/Volumes/DISK/iPhone-Backups/RUN_DIRECTORY'
iphone-usb finder-link '/Volumes/DISK/iPhone-Backups/RUN_DIRECTORY' --apply
```

首次 `finder-link` 仅展示计划，`--apply` 应用链接并保留旧符号链接；真实目录不会被覆盖。不要注册不完整备份。硬盘路径需稳定，目标手机系统通常不能低于备份系统版本。元数据校验不是逐文件内容校验或真实恢复测试，未经验证不保证某台新手机一定能恢复。

## 硬盘占用

```sh
iphone-usb disk-usage '/Volumes/DISK'
iphone-usb disk-usage '/Volumes/DISK' --json --report './disk-usage.json'
```

比较文件内容与实际分配空间，关注隐藏的 `.Trashes` 和 ExFAT 大分配单元对小文件的影响。大量文件统计需要时间，应保留执行会话并读取进度。报告读取错误及统计期间文件变化；空间差异本身不能证明硬盘损坏。该命令不删除文件，也不授权清空废纸篓或格式化。

分享或发布结果时不要包含完整设备标识、私人日志、备份数据或本次状态文件。
