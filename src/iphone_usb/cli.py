"""Small argparse CLI; no device connection occurs for --help or local monitoring."""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from . import __version__


def positive_int(value):
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("必须大于零")
    return parsed


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def parser():
    root = argparse.ArgumentParser(
        prog="iphone-usb", description="iPhone USB 诊断、备份、硬盘占用分析与实时进度"
    )
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("devices", help="列出 USB 设备及用于选择设备的 UDID")
    for name, help_text in (
        ("pair", "请求信任；请在手机上确认"),
        ("diagnose", "读取基带及 SIM 状态，不能代替硬件诊断"),
        ("restart", "重启手机；需要显式 --yes"),
        ("logs", "只读采集蜂窝和备份相关日志"),
        ("backup", "完整备份到指定目录；每次创建独立备份"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--udid", help="多台设备连接时必填")
        if name == "diagnose":
            command.add_argument("--samples", type=positive_int, default=2)
            command.add_argument("--interval", type=positive_int, default=5)
            command.add_argument("--hardware", action="store_true", help="查询基带驱动注册情况")
        elif name == "restart":
            command.add_argument("--yes", action="store_true", required=True)
        elif name == "logs":
            command.add_argument("--seconds", type=positive_int, default=15)
        elif name == "backup":
            command.add_argument("--output", type=Path, required=True, help="已存在的目标目录")
            command.add_argument(
                "--unencrypted",
                action="store_true",
                help="要求不加密；若手机已启用加密则报错，不自动关闭",
            )
    command = commands.add_parser("disk-usage", help="统计目录（含隐藏文件）的内容与实际占用")
    command.add_argument("path", type=Path)
    command.add_argument("--json", action="store_true", help="将完整结果输出到 stdout")
    command.add_argument("--report", type=Path, help="保存 JSON 报告；父目录必须存在")
    command = commands.add_parser("monitor", help="实时网页；不启动或停止备份")
    command.add_argument("status", type=Path, help="状态 JSON 或本次备份的目录")
    command.add_argument("--port", type=int, default=8765)
    command.add_argument("--open", action="store_true", help="自动打开浏览器")
    command = commands.add_parser("status", help="读取一次状态，或在终端持续刷新")
    command.add_argument("path", type=Path)
    command.add_argument("--watch", action="store_true")
    command.add_argument("--interval", type=positive_int, default=2)
    command = commands.add_parser("verify", help="校验完成备份的元数据和未加密清单数据库")
    command.add_argument("path", type=Path, help="含 Info.plist 和 Manifest.db 的设备备份目录")
    command = commands.add_parser("finder-link", help="让 Finder 发现备份；默认仅展示计划")
    command.add_argument("path", type=Path, help="已完成备份的运行目录或设备目录")
    command.add_argument("--apply", action="store_true", help="应用目录链接，保留此前的符号链接")
    return root


async def run_device(args):
    from . import device

    if args.command == "devices":
        return await device.devices()
    if args.command == "pair":
        client = await device.connect(args.udid, pair=True)
        try:
            return {"trusted": client.paired}
        finally:
            await client.close()
    if args.command == "diagnose":
        return await device.diagnose(args.udid, args.samples, args.interval, args.hardware)
    if args.command == "restart":
        await device.restart(args.udid)
        return {"restart_requested": True}
    if args.command == "logs":
        return await device.logs(args.udid, args.seconds)
    if args.command == "backup":
        from .backup import run_backup

        return await run_backup(
            args.output,
            args.udid,
            args.unencrypted,
            progress=lambda state: print(f"进度 {state['percent']:.2f}%", flush=True),
        )
    raise ValueError("Unknown device command")


def run(args):
    if args.command in {"devices", "pair", "diagnose", "restart", "logs", "backup"}:
        emit(asyncio.run(run_device(args)))
    elif args.command == "disk-usage":
        from .disk import audit
        from .status import write_json

        def progress(rows):
            total = sum(row["allocated"] for row in rows.values()) / 1e9
            print(f"已统计实际占用 {total:.2f} GB…", file=sys.stderr, flush=True)

        result = audit(args.path, progress)
        if args.report:
            write_json(args.report.expanduser(), result)
        if args.json:
            emit(result)
        else:
            print(f"{'项目':<35} {'内容 GB':>10} {'磁盘占用 GB':>12}")
            for name, row in result["entries"].items():
                print(f"{name:<35} {row['bytes'] / 1e9:>10.3f} {row['allocated'] / 1e9:>12.3f}")
            print(f"统计总占用：{result['allocated_bytes'] / 1e9:.3f} GB")
            print(f"卷已用空间：{result['volume_used_bytes'] / 1e9:.3f} GB")
            print(f"读取错误：{result['error_count']}；{result['note']}")
        if not result["complete"]:
            return 2
    elif args.command == "monitor":
        from .dashboard import serve

        serve(args.status.expanduser(), args.port, args.open)
    elif args.command == "status":
        from .status import Estimator, read_status

        estimator = Estimator()
        while True:
            emit(read_status(args.path.expanduser(), estimator))
            if not args.watch:
                break
            time.sleep(args.interval)
    elif args.command == "verify":
        from .backup import verify_backup

        emit(verify_backup(args.path))
    elif args.command == "finder-link":
        from .finder import link_backup

        emit(link_backup(args.path, args.apply))
    return 0


def main():
    args = parser().parse_args()
    try:
        raise SystemExit(run(args))
    except KeyboardInterrupt:
        print("\n操作已停止。关闭进度页面不会停止单独运行的备份。", file=sys.stderr)
        raise SystemExit(130) from None
    except Exception as exc:
        print(f"错误：{type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
