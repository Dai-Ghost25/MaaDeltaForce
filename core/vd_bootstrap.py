# core/vd_bootstrap.py
"""
虚拟屏引导：确保指定设备的 scrcpy 虚拟屏存在，并把 sf_id/mdisplay_id 同步到 devices.yaml。

对外主入口：
    ensure_virtual_display(device_name, device_cfg, app=None, res=None,
                           timeout=15, force_restart=False, log_fn=print)
        -> (sf_id, mdisplay_id)

设计：
  - 只杀/启目标 serial 的 scrcpy（psutil 匹配 cmdline），不影响其他投屏
  - 屏蔽音频串流（--no-audio-playback）
  - 分辨率从 devices.yaml 的 virtual_display.resolution 读，默认 [1280, 720]（Maa 标准）
  - 虚拟屏已在跑且 ID 有效 -> 直接复用，不重启
"""
from __future__ import annotations

import logging
import re
import subprocess
import sys
import time
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEVICES_FILE = PROJECT_ROOT / "config" / "devices.yaml"

DEFAULT_RESOLUTION = (1280, 720)


# ---------- adb ----------

def adb(serial: str, *args) -> str:
    r = subprocess.run(
        ["adb", "-s", serial] + list(args),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return r.stdout


def find_virtual_display(serial: str) -> tuple[int, int] | None:
    """返回 (sf_id, mdisplay_id)，找不到返回 None"""
    sf_out = adb(serial, "shell", "dumpsys", "SurfaceFlinger", "--displays")
    sf_id = None
    for m in re.finditer(r"Virtual Display (\d+)", sf_out):
        nearby = sf_out[m.end():m.end() + 200]
        if 'name="scrcpy"' in nearby:
            sf_id = int(m.group(1))
    if sf_id is None:
        return None

    disp_out = adb(serial, "shell", "dumpsys", "display")
    m = re.search(r'"scrcpy",\s*displayId\s+(\d+)', disp_out)
    if not m:
        return None
    return sf_id, int(m.group(1))


def wait_virtual_display(serial: str, timeout: float = 15.0) -> tuple[int, int]:
    start = time.time()
    while time.time() - start < timeout:
        ids = find_virtual_display(serial)
        if ids:
            return ids
        time.sleep(1)
    raise RuntimeError(f"等待虚拟屏超时（{timeout:.0f} 秒）: {serial}")


# ---------- scrcpy 进程管理 ----------

def _iter_scrcpy_procs():
    """yield (pid, cmdline_str)"""
    import psutil
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            name = (p.info.get("name") or "").lower()
            if "scrcpy" not in name:
                continue
            cmd = " ".join(p.info.get("cmdline") or [])
            yield p.info["pid"], cmd
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue


def kill_scrcpy_for_serial(serial: str, log_fn=print) -> list[int]:
    """只杀 cmdline 含该 serial 的 scrcpy 进程；psutil 不可用时退化为粗杀"""
    try:
        import psutil
    except ImportError:
        log_fn(f"  ⚠️ psutil 未安装，退化为粗杀所有 scrcpy（可能误伤其他投屏）")
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/IM", "scrcpy.exe"], capture_output=True)
        else:
            subprocess.run(["pkill", "-f", "scrcpy"], capture_output=True)
        return []

    killed = []
    for pid, cmd in _iter_scrcpy_procs():
        if serial in cmd:
            try:
                psutil.Process(pid).kill()
                killed.append(pid)
            except Exception:
                pass
    if killed:
        log_fn(f"  已结束 {len(killed)} 个 scrcpy 进程 (serial={serial}): {killed}")
    else:
        log_fn(f"  无匹配 scrcpy 进程 (serial={serial})")
    return killed


def launch_scrcpy(serial: str, app: str, res: str, log_fn=print):
    cmd = [
        "scrcpy", "-s", serial,
        f"--new-display={res}",
        f"--start-app={app}",
        "--no-audio-playback",
    ]
    flags = subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0
    subprocess.Popen(cmd, creationflags=flags)
    log_fn(f"  启动: {' '.join(cmd)}")


# ---------- 分辨率 / app 解析 ----------

def resolve_resolution(device_cfg: dict, override: str | None = None) -> tuple[int, int]:
    """优先级: override > yaml.virtual_display.resolution > 默认 [1280,720]"""
    if override:
        w, h = [int(v) for v in override.lower().split("x")]
        return w, h
    vd = device_cfg.get("virtual_display") or {}
    res = vd.get("resolution")
    if isinstance(res, (list, tuple)) and len(res) == 2:
        return int(res[0]), int(res[1])
    return DEFAULT_RESOLUTION


def resolve_app(device_cfg: dict, override: str | None = None, device_name: str = "?") -> str:
    if override:
        return override
    vd = device_cfg.get("virtual_display") or {}
    app = vd.get("app")
    if app:
        return app
    raise RuntimeError(
        f"设备 {device_name} 未配置 virtual_display.app，"
        "请用 --app 指定或写入 devices.yaml"
    )


# ---------- devices.yaml ----------

def _load_devices() -> dict:
    with open(DEVICES_FILE, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _save_devices(cfg: dict):
    bak = DEVICES_FILE.with_suffix(".yaml.bak")
    if DEVICES_FILE.is_file():
        bak.write_bytes(DEVICES_FILE.read_bytes())
    with open(DEVICES_FILE, "w", encoding="utf-8") as f:
        yaml.dump(cfg, f, allow_unicode=True, sort_keys=False)


def update_devices_yaml(device_name: str, sf_id: int, mdisplay_id: int,
                        resolution: tuple[int, int]):
    cfg = _load_devices()
    devices = cfg.setdefault("devices", {})
    if device_name not in devices:
        raise KeyError(f"devices.yaml 里没有设备 {device_name}")
    vd = devices[device_name].setdefault("virtual_display", {})
    vd["resolution"] = [int(resolution[0]), int(resolution[1])]
    vd["sf_id"] = sf_id
    vd["mdisplay_id"] = mdisplay_id
    _save_devices(cfg)


# ---------- 主入口 ----------

def ensure_virtual_display(
    device_name: str,
    device_cfg: dict,
    app: str | None = None,
    res: str | None = None,
    timeout: float = 15.0,
    force_restart: bool = False,
    log_fn=print,
) -> tuple[int, int]:
    vd = device_cfg.get("virtual_display") or {}
    if not vd:
        raise RuntimeError(f"设备 {device_name} 没有 virtual_display 配置，不是虚拟屏设备")

    serial = device_cfg["adb_address"]
    w, h = resolve_resolution(device_cfg, res)
    res_str = f"{w}x{h}"

    # 1. 已在跑且 ID 有效 -> 复用
    if not force_restart:
        ids = find_virtual_display(serial)
        if ids:
            sf_id, mdisplay_id = ids
            yaml_sf = vd.get("sf_id")
            yaml_md = vd.get("mdisplay_id")
            if sf_id == yaml_sf and mdisplay_id == yaml_md:
                log_fn(f"  [{device_name}] 虚拟屏已在运行，ID 一致，复用 "
                       f"(sf_id={sf_id}, mdisplay_id={mdisplay_id})")
            else:
                log_fn(f"  [{device_name}] 虚拟屏在运行但 ID 变化，同步 yaml: "
                       f"sf={yaml_sf}->{sf_id}, md={yaml_md}->{mdisplay_id}")
                update_devices_yaml(device_name, sf_id, mdisplay_id, (w, h))
            return sf_id, mdisplay_id

    # 2. 需要重启
    log_fn(f"  [{device_name}] 准备重启 scrcpy (serial={serial}, res={res_str})")
    kill_scrcpy_for_serial(serial, log_fn=log_fn)
    time.sleep(0.5)

    app_name = resolve_app(device_cfg, app, device_name=device_name)
    log_fn(f"  [{device_name}] 启动 scrcpy app={app_name} res={res_str}")
    launch_scrcpy(serial, app_name, res_str, log_fn=log_fn)

    sf_id, mdisplay_id = wait_virtual_display(serial, timeout)
    log_fn(f"  [{device_name}] 虚拟屏就绪: sf_id={sf_id}, mdisplay_id={mdisplay_id}")

    update_devices_yaml(device_name, sf_id, mdisplay_id, (w, h))
    return sf_id, mdisplay_id