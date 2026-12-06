# core/coords.py
from __future__ import annotations

from core import jsonc
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

BASE_W = 1280
BASE_H = 720

COORD_FIELDS = ("roi", "target", "begin", "end")
RECOGNITION_TYPES = {"OCR", "TemplateMatch", "Or", "And", "FeatureMatch", "ColorMatch"}
NESTED_LISTS = ("any_of", "all_of", "swipes")


@dataclass
class DeviceProfile:
    name: str = "default"
    resolution: tuple[int, int] = (BASE_W, BASE_H)
    game_rect: tuple[int, int, int, int] = (0, 0, BASE_W, BASE_H)
    margin_left: int = 0
    margin_right: int = 0


class CoordStore:
    def __init__(self, device_name: str, virtual: bool = False):
        self.device_name = device_name
        self.virtual = virtual
        self.profile = DeviceProfile()
        self.template_map: dict[str, str] = {}
        self.base_tolerance = 5
        self._load()

    def _load(self) -> None:
        from core.device_config import get_device, DeviceConfigError
        from core.config import get_config

        try:
            device_cfg = get_device(self.device_name)
        except DeviceConfigError:
            device_cfg = {}

        margin = device_cfg.get("margin") or {}
        m_left = int(margin.get("left", 0))
        m_right = int(margin.get("right", 0))

        if self.virtual:
            # 虚拟屏：内置 1280×720，恒等映射
            self.profile = DeviceProfile(
                name=f"{self.device_name} 虚拟屏",
                resolution=(1280, 720),
                game_rect=(0, 0, 1280, 720),
                margin_left=0,
                margin_right=0,
            )
        else:
            # 非虚拟屏：占位 profile，resolution 由 set_image_width 覆盖
            self.profile = DeviceProfile(
                name=str(device_cfg.get("description", "default")),
                resolution=(BASE_W, BASE_H),
                game_rect=(0, 0, BASE_W, BASE_H),
                margin_left=m_left,
                margin_right=m_right,
            )

        self.base_tolerance = get_config().base_tolerance
    
    @staticmethod
    def _parse_profile(device_cfg: dict) -> DeviceProfile:
        res = device_cfg.get("resolution")
        if not res:
            logger.warning(
                f"[coords] 设备 {device_cfg.get('description', '?')} 未配置 resolution，"
                f"按 1280×720 处理。请运行 "
                f"`adb -s <地址> shell wm size` 并在 devices.yaml 里补上"
            )
            res = [BASE_W, BASE_H]

        rect = device_cfg.get("game_rect") or [0, 0, int(res[0]), int(res[1])]
        margin = device_cfg.get("margin") or {}
        return DeviceProfile(
            name=str(device_cfg.get("description", "default")),
            resolution=(int(res[0]), int(res[1])),
            game_rect=tuple(int(v) for v in rect),
            margin_left=int(margin.get("left", 0)),
            margin_right=int(margin.get("right", 0)),
        )

    def set_image_width(self, img_w: int):
        """
        用 Maa 截图的图像空间宽度设置 profile。
        非虚拟屏必须在 _init_coords 里调用。
        逻辑：resolution=(img_w, 720)，base_scale = 720/min(img_w,720) = 1.0
        game_rect 默认铺满 (0,0,img_w,720)；如用户填了自定义 game_rect（图像空间），保留。
        """
        self.profile.resolution = (img_w, 720)

        # 占位默认值是 (0,0,1280,720)，视为"未自定义"
        if self.profile.game_rect == (0, 0, BASE_W, BASE_H):
            self.profile.game_rect = (0, 0, img_w, 720)

        logger.info(f"[coords] 设备 {self.device_name} 图像空间: {img_w}x720")
    
    # ---- 坐标变换（保持不变） ----

    def _base_scale(self) -> float:
        w, h = self.profile.resolution
        return BASE_H / min(w, h)

    def _game_rect_in_base(self) -> tuple[float, float, float, float]:
        s = self._base_scale()
        gx, gy, gw, gh = self.profile.game_rect
        return gx * s, gy * s, gw * s, gh * s

    def transform_rect(self, rect: list[int], align: str = "none", anchor: str = "none") -> list[int]:
        if len(rect) < 2:
            return list(rect)
        gx_b, gy_b, gw_b, gh_b = self._game_rect_in_base()
        sx = gw_b / BASE_W
        sy = gh_b / BASE_H

        x = gx_b + rect[0] * sx
        if align == "left":
            x += self.profile.margin_left
        elif align == "right":
            x -= self.profile.margin_right

        if len(rect) < 4:
            if anchor == "top":
                y = gy_b + rect[1] * sx
            elif anchor == "bottom":
                y = gy_b + BASE_H - (BASE_H - rect[1]) * sx
            elif anchor == "center":
                y = gy_b + BASE_H / 2 + (rect[1] - BASE_H / 2) * sx
            else:
                y = gy_b + rect[1] * sy
            return [round(x), round(y)]

        y, w, h = rect[1], rect[2], rect[3]
        new_w = w * sx

        if anchor == "top":
            new_y = gy_b + y * sx
            new_h = h * sx
        elif anchor == "bottom":
            new_y = gy_b + BASE_H - (BASE_H - y) * sx
            new_h = h * sx
        elif anchor == "center":
            cy = y + h / 2
            new_cy = gy_b + BASE_H / 2 + (cy - BASE_H / 2) * sx
            new_y = new_cy - h / 2
            new_h = h
        else:
            new_y = gy_b + y * sy
            new_h = h * sy

        return [round(x), round(new_y), round(new_w), round(new_h)]

    def _auto_align(self, roi: list[int]) -> str:
        center = roi[0] + roi[2] / 2
        if center < BASE_W * 0.45:
            return "left"
        elif center > BASE_W * 0.55:
            return "right"
        return "none"

    def _expand_roi(self, mapped: list[int], pad: int | None = None) -> list[int]:
        if len(mapped) < 4:
            return mapped
        if pad is None:
            pad = self.base_tolerance
        if pad <= 0:
            return mapped

        gx_b, gy_b, gw_b, gh_b = self._game_rect_in_base()
        scale = gw_b / BASE_W
        pad_px = round(pad * scale)
        x_min, x_max = round(gx_b), round(gx_b + gw_b)
        y_min, y_max = round(gy_b), round(gy_b + gh_b)
        x, y, w, h = mapped

        x2 = max(x_min, x - pad_px)
        w2 = min(x_max, x + w + pad_px) - x2
        y2 = max(y_min, y - pad_px)
        h2 = min(y_max, y + h + pad_px) - y2
        return [x2, y2, w2, h2]

    def _remap_template(self, t):
        if not self.template_map:
            return t
        if isinstance(t, list):
            return [self.template_map.get(x, x) for x in t]
        return self.template_map.get(t, t)

    def build_override(self, pipeline_dir: Path) -> dict[str, dict]:
        override: dict[str, dict] = {}

        for json_file in sorted(pipeline_dir.glob("*.json")):
            try:
                with open(json_file, "r", encoding="utf-8") as f:
                    data = jsonc.load(f)
            except Exception as e:
                logger.warning(f"读取 {json_file} 失败: {e}")
                continue
            for node, spec in data.items():
                if not isinstance(spec, dict):
                    continue
                node_ov = self._collect_coord_fields(spec)
                if node_ov:
                    override[node] = node_ov

        return override

    def _collect_coord_fields(self, spec: dict) -> dict:
        out: dict = {}
        is_reco = spec.get("recognition") in RECOGNITION_TYPES
        node_pad = spec.get("_pad")
        node_align = spec.get("_align")
        node_anchor = spec.get("_anchor") or "none"

        for field in COORD_FIELDS:
            value = spec.get(field)
            if not isinstance(value, list) or len(value) < 2:
                continue

            if field == "roi" and is_reco:
                align = node_align or self._auto_align(value)
                mapped = self.transform_rect(value, align, node_anchor)
                mapped = self._expand_roi(mapped, node_pad)
            else:
                mapped = self.transform_rect(value, "none", node_anchor)

            out[field] = mapped

        if "template" in spec:
            out["template"] = self._remap_template(spec["template"])

        for sub in NESTED_LISTS:
            children = spec.get(sub)
            if not isinstance(children, list):
                continue
            new_children = []
            changed = False
            for child in children:
                if not isinstance(child, dict):
                    new_children.append(child)
                    continue
                child_ov = self._collect_coord_fields(child)
                if child_ov:
                    new_children.append({**child, **child_ov})
                    changed = True
                else:
                    new_children.append(child)
            if changed:
                out[sub] = new_children

        return out


_store_cache: dict[str, CoordStore] = {}


def get_coord_store(device_name: str, virtual: bool = False) -> CoordStore:
    key = f"{device_name}@vd" if virtual else device_name
    if key not in _store_cache:
        _store_cache[key] = CoordStore(device_name, virtual=virtual)
    return _store_cache[key]