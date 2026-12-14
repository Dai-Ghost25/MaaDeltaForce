# core/vd_controller.py
"""虚拟屏自定义控制器：绕过 AdbController 对虚拟屏的限制"""
from __future__ import annotations
import logging
import subprocess
import numpy as np
from maa.controller import CustomController
import time

logger = logging.getLogger(__name__)


class VirtualDisplayController(CustomController):
    """
    截图: screencap -d <sf_id> -p        (SurfaceFlinger ID)
    输入: input -d <mdisplay_id> tap x y (DisplayManager ID)
    """

    def __init__(self, adb_path: str, address: str, sf_id: int, mdisplay_id: int):
        super().__init__()
        self.adb_path = adb_path
        self.address = address
        self.sf_id = sf_id
        self.mdisplay_id = mdisplay_id
        self._touch_points: dict[int, list[tuple[int, int]]] = {}

    def _adb(self, *args, shell: bool = False) -> subprocess.CompletedProcess:
        cmd = [self.adb_path, "-s", self.address]
        if shell:
            cmd += ["shell"]
        cmd += [str(a) for a in args]
        return subprocess.run(cmd, capture_output=True)

    # ---- 核心方法（签名不带 notify） ----

    def connect(self) -> bool:
        r = self._adb("get-state")
        ok = r.returncode == 0 and b"device" in r.stdout
        logger.info(f"[VD] connect: {ok}")
        return ok

    def request_uuid(self) -> str:
        return f"vd-{self.address.replace(':', '_')}-{self.sf_id}"

    def screencap(self) -> np.ndarray | None:
        r = self._adb("exec-out", "screencap", "-d", self.sf_id, "-p")
        if r.returncode != 0 or len(r.stdout) < 100:
            logger.warning(
                f"[VD] screencap 失败 rc={r.returncode}, "
                f"stdout_len={len(r.stdout)}, stderr={r.stderr[:200]}"
            )
            return None

        try:
            import io
            from PIL import Image
            img = Image.open(io.BytesIO(r.stdout)).convert("RGB")
            arr = np.array(img)              # (H, W, 3) uint8, RGB
            arr = arr[:, :, ::-1].copy()     # RGB -> BGR，与 OpenCV 行为一致
            logger.debug(f"[VD] screencap ok: shape={arr.shape}")
            return arr
        except Exception as e:
            logger.warning(f"[VD] PNG 解码失败: {e}, size={len(r.stdout)}")
            return None

    def click(self, x: int, y: int) -> bool:
        r = self._adb("shell", "input", "-d", self.mdisplay_id, "tap", int(x), int(y))
        logger.debug(f"[VD] click ({x},{y}): rc={r.returncode}")
        return r.returncode == 0

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration: int) -> bool:
        r = self._adb("shell", "input", "-d", self.mdisplay_id,
                    "swipe", int(x1), int(y1), int(x2), int(y2), int(duration))
        logger.debug(f"[VD] swipe ({x1},{y1})->({x2},{y2}) {duration}ms: rc={r.returncode}")
        return r.returncode == 0

    # ---- 其余方法（同样不带 notify） ----

    def touch_down(self, contact: int, x: int, y: int, pressure: int) -> bool:
        self._touch_points[contact] = {
            "start": (int(x), int(y)),
            "start_time": time.time(),
            "points": [(int(x), int(y))],
        }
        return True

    def touch_move(self, contact: int, x: int, y: int, pressure: int) -> bool:
        if contact in self._touch_points:
            self._touch_points[contact]["points"].append((int(x), int(y)))
        return True

    def touch_up(self, contact: int) -> bool:
        data = self._touch_points.pop(contact, None)
        if not data:
            logger.warning(f"[VD] touch_up contact={contact} 没有 touch_down 记录")
            return False

        points = data["points"]
        x1, y1 = data["start"]
        x2, y2 = points[-1]
        elapsed_ms = max(50, int((time.time() - data["start_time"]) * 1000))

        if len(points) == 1:
            if elapsed_ms < 200:
                # Click
                r = self._adb("shell", "input", "-d", self.mdisplay_id,
                            "tap", x1, y1)
                logger.debug(f"[VD] tap ({x1},{y1}): rc={r.returncode}")
            else:
                # LongPress
                r = self._adb("shell", "input", "-d", self.mdisplay_id,
                            "swipe", x1, y1, x1, y1, elapsed_ms)
                logger.debug(f"[VD] longpress ({x1},{y1}) {elapsed_ms}ms: rc={r.returncode}")
        else:
            # Swipe
            r = self._adb("shell", "input", "-d", self.mdisplay_id,
                        "swipe", x1, y1, x2, y2, elapsed_ms)
            logger.debug(f"[VD] swipe ({x1},{y1})->({x2},{y2}) {elapsed_ms}ms: rc={r.returncode}")

        return r.returncode == 0

    def press_key(self, keycode) -> bool:
        r = self._adb("shell", "input", "-d", self.mdisplay_id, "keyevent", int(keycode))
        return r.returncode == 0

    def input_text(self, text) -> bool:
        r = self._adb("shell", "input", "-d", self.mdisplay_id, "text", text)
        return r.returncode == 0

    def start_app(self, intent) -> bool:
        r = self._adb("shell", "am", "start", intent)
        return r.returncode == 0

    def stop_app(self, intent) -> bool:
        r = self._adb("shell", "am", "force-stop", intent)
        return r.returncode == 0