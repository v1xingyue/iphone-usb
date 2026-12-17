"""USB-only device operations; sensitive identifiers are excluded from diagnostics."""

import asyncio
import time


async def connect(udid: str | None = None, *, pair: bool = False):
    from pymobiledevice3.lockdown import create_using_usbmux
    from pymobiledevice3.usbmux import list_devices

    devices = [d for d in await list_devices() if d.connection_type == "USB"]
    if udid:
        devices = [d for d in devices if d.serial == udid]
    if not devices:
        raise RuntimeError("没有找到 USB 连接的 iPhone。请解锁手机并检查数据线。")
    if len(devices) != 1:
        raise RuntimeError("连接了多台设备，请用 --udid 指定设备。")
    client = await asyncio.wait_for(
        create_using_usbmux(
            serial=devices[0].serial, connection_type="USB", autopair=pair, pair_timeout=45
        ),
        timeout=55,
    )
    if not client.paired:
        await client.close()
        raise RuntimeError("信任验证未通过。请运行 iphone-usb pair，并在手机上允许信任。")
    return client


async def devices() -> list[dict]:
    from pymobiledevice3.usbmux import list_devices

    return [
        {"udid": d.serial, "transport": d.connection_type}
        for d in await list_devices()
        if d.connection_type == "USB"
    ]


async def diagnose(udid=None, samples=2, interval=5, hardware=False) -> dict:
    client = await connect(udid)
    result = {"samples": [], "note": "诊断字段缺失不等于硬件损坏；需结合手机界面及维修检测。"}
    try:
        for index in range(samples):
            if index:
                await asyncio.sleep(interval)
            values = await client.get_value()
            selected = {
                key: values.get(key)
                for key in (
                    "ProductType",
                    "ProductVersion",
                    "ActivationState",
                    "BasebandStatus",
                    "BasebandVersion",
                    "SIMStatus",
                    "SIMTrayStatus",
                )
            }
            selected["imei_available"] = bool(values.get("InternationalMobileEquipmentIdentity"))
            selected["iccid_available"] = bool(values.get("IntegratedCircuitCardIdentity"))
            selected["carrier_bundle_count"] = len(values.get("CarrierBundleInfoArray") or [])
            result["samples"].append(selected)
        if hardware:
            from pymobiledevice3.services.diagnostics import DiagnosticsService

            async with DiagnosticsService(client) as service:
                driver = await service.ioregistry(ioclass="AppleBaseband")
                result["baseband_driver"] = {
                    "registered": bool(driver),
                    "class": (driver or {}).get("IOClass"),
                }
    finally:
        await client.close()
    return result


async def restart(udid=None):
    from pymobiledevice3.services.diagnostics import DiagnosticsService

    client = await connect(udid)
    try:
        async with DiagnosticsService(client) as service:
            await service.restart()
    finally:
        await client.close()


async def logs(udid=None, seconds=15):
    import re

    from pymobiledevice3.services.syslog import SyslogService

    client = await connect(udid)
    pattern = re.compile(r"baseband|modem|SIMStatus|BackupAgent2|mobilebackupd", re.I)

    async def stream():
        async with SyslogService(client) as service:
            async for line in service.watch():
                line = str(line)
                if pattern.search(line):
                    print(line, flush=True)

    started = time.monotonic()
    try:
        await asyncio.wait_for(stream(), timeout=seconds)
    except TimeoutError:
        pass
    finally:
        await client.close()
    return {"captured_seconds": round(time.monotonic() - started)}
