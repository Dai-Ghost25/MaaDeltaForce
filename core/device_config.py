# core/device_config.py
import os
import re
import yaml
import logging

from core.config import DEVICES_FILE

logger = logging.getLogger(__name__)


class DeviceConfigError(Exception):
    pass


# ---------- 底层读写 ----------

def _empty_cfg() -> dict:
    return {"default": None, "devices": {}}


def load_devices() -> dict:
    """文件不存在时返回空结构，不报错"""
    if not DEVICES_FILE.is_file():
        return _empty_cfg()

    try:
        with open(DEVICES_FILE, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
    except Exception as e:
        raise DeviceConfigError(f"解析 {DEVICES_FILE} 失败: {e}")

    cfg.setdefault("devices", {})
    cfg.setdefault("default", None)
    return cfg


def save_devices(cfg: dict):
    with open(DEVICES_FILE, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)


# ---------- 设备解析（核心） ----------

def _make_device_name(address: str) -> str:
    """根据地址生成一个可用的别名，如 auto_192_168_1_169"""
    if ":" in address:
        ip = address.split(":")[0].replace(".", "_")
        return f"auto_{ip}"
    return f"auto_{address}"


def _normalize_address(addr) -> str:
    """确保 adb_address 是字符串（YAML 可能误解析成 dict）"""
    if isinstance(addr, str):
        return addr.strip()
    if isinstance(addr, dict) and len(addr) == 1:
        # YAML 把 192.168.1.169:5555 解析成了 dict: {"192.168.1.169": 5555}
        k, v = next(iter(addr.items()))
        return f"{k}:{v}"
    raise DeviceConfigError(f"adb_address 格式错误: {addr!r}")

def _looks_like_ipv4(s: str) -> bool:
    return bool(re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", s))

def resolve_device(value: str) -> dict:
    """
    解析 -D 参数：别名 / IP:port / USB 序列号
    返回设备 dict，包含至少:
        name, adb_address
    如果是 devices.yaml 中已有的别名，返回原字段（含 profile/margin/virtual_display 等）
    如果是不存在的新地址，自动注册到 devices.yaml 并返回
    """
    if not value or not value.strip():
        raise DeviceConfigError("设备参数为空")

    value = value.strip()
    cfg = load_devices()
    devices = cfg["devices"]

    if _looks_like_ipv4(value):
        value = value + ":5555"

    # 1. 别名命中
    if value in devices:
        dev = dict(devices[value])
        dev["name"] = value
        dev["adb_address"] = _normalize_address(dev.get("adb_address", ""))
        return dev

    # 2. 地址：检查是否已被某个别名使用
    for name, dev in devices.items():
        try:
            addr = _normalize_address(dev.get("adb_address", ""))
        except DeviceConfigError:
            continue
        if addr == value:
            result = dict(dev)
            result["name"] = name
            result["adb_address"] = addr
            return result

    # 3. 全新地址：自动注册
    new_name = _make_device_name(value)
    # 避免名字冲突
    base_name = new_name
    i = 2
    while new_name in devices:
        new_name = f"{base_name}_{i}"
        i += 1

    devices[new_name] = {"adb_address": value}
    save_devices(cfg)
    logger.info(f"[设备] 自动注册新设备: {new_name} → {value}")
    return {"name": new_name, "adb_address": value, "resolution": None}


# ---------- 查询（兼容旧接口） ----------

def list_devices() -> list[str]:
    return list(load_devices()["devices"].keys())


def get_device(name: str) -> dict:
    """旧接口：按别名查，不存在则报错"""
    cfg = load_devices()
    devices = cfg["devices"]
    if name not in devices:
        raise DeviceConfigError(
            f"未知设备: {name}，可用: {list(devices.keys()) or '（无）'}"
        )
    dev = dict(devices[name])
    dev["name"] = name
    dev["adb_address"] = _normalize_address(dev.get("adb_address", ""))
    return dev


def get_default_device_name() -> str | None:
    """返回 devices.yaml 的 default，没配置返回 None"""
    cfg = load_devices()
    default = cfg.get("default")
    if not default:
        return None
    if default not in cfg["devices"]:
        logger.warning(f"[设备] devices.yaml 的 default 指向不存在的设备: {default}")
        return None
    return default


def get_active_device_name(cli_arg: str | None = None) -> str | None:
    """
    仅读配置，不触发 adb 扫描。
    优先级: CLI -D > 环境变量 MDF_DEVICE > devices.yaml default
    都没有返回 None。
    """
    if cli_arg:
        return cli_arg
    env = os.environ.get("MDF_DEVICE")
    if env:
        return env
    return get_default_device_name()


# ---------- 修改 ----------

def set_default_device(name: str):
    cfg = load_devices()
    if name not in cfg["devices"]:
        raise DeviceConfigError(f"未知设备: {name}")
    cfg["default"] = name
    save_devices(cfg)


def add_device(
    name: str,
    adb_address: str,
    profile: str = "",
    description: str = "",
    resolution: str = "",
    margin: dict | None = None,
):
    cfg = load_devices()
    devices = cfg["devices"]
    if name in devices:
        raise DeviceConfigError(f"设备已存在: {name}")

    entry = {
        "adb_address": adb_address,
        "profile": profile,
        "description": description,
        "resolution": resolution,
    }
    if margin:
        entry["margin"] = margin

    devices[name] = entry
    save_devices(cfg)


def remove_device(name: str):
    cfg = load_devices()
    devices = cfg["devices"]
    if name not in devices:
        raise DeviceConfigError(f"未知设备: {name}")
    if cfg.get("default") == name:
        raise DeviceConfigError(f"不能删除默认设备 {name}，先切换 default")
    del devices[name]
    save_devices(cfg)