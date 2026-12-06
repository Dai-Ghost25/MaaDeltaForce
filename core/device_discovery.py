# core/device_discovery.py
"""设备发现与默认选择

严格模式：
  0 台  → 报错
  1 台  → 直接用
  ≥2 台 → 报错，列出所有设备，提示用 -D 指定
"""
from __future__ import annotations

import subprocess
import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


class DeviceDiscoveryError(Exception):
    pass


@dataclass
class DiscoveredDevice:
    serial: str
    is_usb: bool

    @property
    def kind(self) -> str:
        return "USB" if self.is_usb else "无线"


def detect_devices(adb_path: str = "adb", timeout: float = 10.0) -> list[DiscoveredDevice]:
    """执行 adb devices，解析出当前已授权且状态为 device 的设备"""
    try:
        result = subprocess.run(
            [adb_path, "devices"],
            capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace",
        )
    except FileNotFoundError:
        raise DeviceDiscoveryError(
            f"找不到 adb 可执行文件: {adb_path}。"
            f"请检查 settings.txt 的 adb_path，或确认 adb 已加入 PATH"
        )
    except subprocess.TimeoutExpired:
        raise DeviceDiscoveryError(f"adb devices 超时（{timeout}s）")
    except Exception as e:
        raise DeviceDiscoveryError(f"执行 adb devices 失败: {e}")

    if result.returncode != 0:
        raise DeviceDiscoveryError(
            f"adb devices 返回码 {result.returncode}: {result.stderr.strip()}"
        )

    devices: list[DiscoveredDevice] = []
    for line in result.stdout.splitlines()[1:]:   # 跳过 "List of devices attached"
        line = line.strip()
        if not line or "\t" not in line:
            continue
        serial, state = line.split("\t", 1)
        state = state.strip()
        if state != "device":
            # unauthorized / offline 等状态不计入
            logger.debug(f"[设备发现] 跳过 {serial}（状态: {state}）")
            continue
        # 无 ":" 视为 USB（序列号）
        devices.append(DiscoveredDevice(serial=serial.strip(), is_usb=":" not in serial))

    return devices


def select_default(devices: list[DiscoveredDevice]) -> DiscoveredDevice:
    """严格模式选择：1 台直接用，其余报错"""
    if len(devices) == 0:
        raise DeviceDiscoveryError(
            "未检测到设备。请检查：\n"
            "  1. USB 线已连接\n"
            "  2. 手机上已点击「允许 USB 调试」\n"
            "  3. adb devices 能看到设备"
        )

    if len(devices) == 1:
        d = devices[0]
        logger.info(f"[设备发现] 使用唯一设备: {d.serial} ({d.kind})")
        return d

    lines = [f"  - {d.serial} ({d.kind})" for d in devices]
    raise DeviceDiscoveryError(
        f"检测到 {len(devices)} 台设备，请用 -D 指定：\n"
        + "\n".join(lines)
        + "\n\n提示：如果这些是同一台设备的 USB 和无线连接，"
        + "请先 `adb disconnect <ip>` 断开无线后重试。"
    )