# core/node_debug.py
from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any
from datetime import datetime
import re

from maa.context import Context, ContextEventSink

from core import jsonc
from core.coords import BASE_W, CoordStore, _normalize_adapt
from core.config import DEBUG_DIR, PIPELINE_DIR

logger = logging.getLogger(__name__)

# ===== 绘图颜色（如需调整，改这里） =====
COLOR_RAW_ROI = (255, 0, 0)       # 原始 roi：虚线，红
COLOR_ROI = (255, 0, 0)           # 转换后 roi：实线，红
COLOR_RAW_TARGET = (0, 120, 255)  # 原始 target：虚线，蓝
COLOR_TARGET = (0, 120, 255)      # 转换后 target：实线，蓝
COLOR_HIT = (0, 255, 0)           # 识别 hit box：实线，绿
COLOR_LABEL_TEXT = (255, 255, 255)
COLOR_LABEL_BG = (0, 0, 0)
COLOR_TITLE = (255, 255, 0)


def _resolve_img_w(device_name: str, img_w: int | None) -> int:
    if img_w:
        return int(img_w)
    try:
        from core.device_config import get_device
        dev = get_device(device_name)
        res = dev.get("resolution")
        if res and len(res) >= 2:
            w, h = int(res[0]), int(res[1])
            short = min(w, h)
            if short > 0:
                return round(720 * max(w, h) / short)
    except Exception:
        pass
    return 1280


def _find_node_spec(node_name: str) -> tuple[Path | None, dict | None]:
    for f in sorted(PIPELINE_DIR.glob("*.json")):
        try:
            with open(f, "r", encoding="utf-8") as fp:
                data = jsonc.load(fp)
        except Exception:
            continue
        if isinstance(data, dict) and node_name in data and isinstance(data[node_name], dict):
            return f, data[node_name]
    return None, None


def _fmt_rect(r: Any) -> str:
    if isinstance(r, (list, tuple)) and len(r) >= 4:
        return f"[{r[0]},{r[1]},{r[2]},{r[3]}]"
    return str(r)


def _print_device_offline(device_name: str, store: CoordStore):
    res = store.profile.resolution
    gx_b, gy_b, gw_b, gh_b = store._game_rect_in_base()
    sx = gw_b / BASE_W
    print(f"[设备] device={device_name} img_w={res[0]} sx={sx:.3f} "
          f"safe_left={store.profile.safe_left} safe_right={store.profile.safe_right}")


def _print_device_runner(device_name: str, runner):
    store = runner._coord_store
    res = store.profile.resolution
    gx_b, gy_b, gw_b, gh_b = store._game_rect_in_base()
    sx = gw_b / BASE_W
    print(f"[设备] device={device_name} img_w={res[0]} sx={sx:.3f} "
          f"safe_left={store.profile.safe_left} safe_right={store.profile.safe_right}")


def _print_spec_section(raw_spec: dict, ov: dict):
    print("[原始]")
    for k in (
        "roi", "target", "begin", "end", "template",
        "_adapt", "_anchor", "_safe",
        "_anchor_roi", "_safe_roi", "_anchor_target", "_safe_target",
        "_pad",
    ):
        if k in raw_spec:
            print(f"  {k}: {json.dumps(raw_spec[k], ensure_ascii=False)}")

    adapt = _normalize_adapt(raw_spec)
    print("[解析 adapt]")
    print(f"  roi:    x={adapt['roi']['x']} y={adapt['roi']['y']}")
    print(f"  target: x={adapt['target']['x']} y={adapt['target']['y']}")

    print("[转换后]")
    for k in ("roi", "target", "begin", "end", "template"):
        if k in ov:
            print(f"  {k}: {json.dumps(ov[k], ensure_ascii=False)}")


def _get_raw_spec_and_ov(
    device_name: str,
    node_name: str,
    *,
    parent: str | None = None,
    index: int = 0,
    runner=None,
) -> tuple[dict | None, dict | None, str, Path | None]:
    """
    返回 (raw_spec, ov, label, file_path)
    普通节点：raw_spec 来自 pipeline 文件，ov 来自 coord override
    子节点：raw_spec 来自父节点 all_of/any_of[index]，ov 来自 runner._coord_override[parent]...
    """
    if parent:
        pf, parent_raw = _find_node_spec(parent)
        if not parent_raw:
            return None, None, f"{parent}[{index}]", pf
        children = parent_raw.get("all_of")
        list_key = "all_of"
        if not isinstance(children, list) or not children:
            children = parent_raw.get("any_of")
            list_key = "any_of"
        if not isinstance(children, list) or index >= len(children):
            return None, None, f"{parent}[{index}]", pf
        raw_child = children[index]
        ov_child = None
        if runner is not None:
            parent_ov = runner._coord_override.get(parent, {})
            ov_children = parent_ov.get(list_key) or []
            if index < len(ov_children):
                ov_child = ov_children[index]
        if ov_child is None:
            # 离线：直接对子节点 spec 算
            store = CoordStore(device_name)
            store.set_image_width(_resolve_img_w(device_name, None))
            ov_child = store._collect_coord_fields(raw_child)
        return raw_child, ov_child, f"{parent}[{index}]", pf

    f, raw = _find_node_spec(node_name)
    if raw is None:
        return None, None, node_name, f

    if runner is not None:
        ov = runner._coord_override.get(node_name, {})
    else:
        store = CoordStore(device_name)
        store.set_image_width(_resolve_img_w(device_name, None))
        ov = store._collect_coord_fields(raw)
    return raw, ov, node_name, f


def show_node(
    device_name: str,
    node_name: str,
    *,
    img_w: int | None = None,
    parent: str | None = None,
    index: int = 0,
) -> int:
    store = CoordStore(device_name)
    store.set_image_width(_resolve_img_w(device_name, img_w))

    raw, ov, label, f = _get_raw_spec_and_ov(
        device_name, node_name, parent=parent, index=index, runner=None,
    )
    if raw is None:
        print(f"[show] 未找到节点: {label}")
        return 1

    print("=" * 60)
    _print_device_offline(device_name, store)
    if f:
        print(f"[文件] {f.name}")
    print(f"[节点] {label}")
    _print_spec_section(raw, ov or {})
    return 0

# ---------- 时间 ----------

_INVALID_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

def _safe_filename_part(s: str, max_len: int = 60) -> str:
    s = _INVALID_FILENAME_RE.sub("_", str(s)).strip()
    s = re.sub(r"\s+", "_", s)
    if len(s) > max_len:
        s = s[:max_len]
    return s or "unnamed"


def _build_test_node_path(device_name: str, label: str) -> Path:
    ts = datetime.now().strftime("%Y.%m.%d-%H.%M.%S")
    dev = _safe_filename_part(device_name, 30)
    node = _safe_filename_part(label, 60)
    base = DEBUG_DIR / "test_node" / f"test_node_{ts}_{dev}_{node}.png"
    if not base.exists():
        return base
    i = 1
    while True:
        p = base.with_name(f"{base.stem}_{i}{base.suffix}")
        if not p.exists():
            return p
        i += 1


# ---------- 绘图 ----------

def _load_font(size: int = 16):
    from PIL import ImageFont
    candidates = [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in candidates:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default()
    except Exception:
        return None


def _draw_dashed_line(draw, p1, p2, fill, width=2, dash=8, gap=4):
    x1, y1 = p1
    x2, y2 = p2
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length <= 0:
        return
    ux, uy = dx / length, dy / length
    step = dash + gap
    n = int(length // step) + 1
    for i in range(n):
        s = i * step
        e = min(s + dash, length)
        if s >= length:
            break
        draw.line(
            [(x1 + ux * s, y1 + uy * s), (x1 + ux * e, y1 + uy * e)],
            fill=fill, width=width,
        )


def _draw_dashed_rect(draw, rect, color, width=2, dash=8, gap=4):
    if not rect or len(rect) < 4:
        return
    x, y, w, h = [float(v) for v in rect[:4]]
    _draw_dashed_line(draw, (x, y), (x + w, y), color, width, dash, gap)
    _draw_dashed_line(draw, (x + w, y), (x + w, y + h), color, width, dash, gap)
    _draw_dashed_line(draw, (x + w, y + h), (x, y + h), color, width, dash, gap)
    _draw_dashed_line(draw, (x, y + h), (x, y), color, width, dash, gap)


def _draw_rect(draw, rect, color, label, font, dashed=False):
    if not rect or len(rect) < 4:
        return
    x, y, w, h = [int(round(float(v))) for v in rect[:4]]
    if dashed:
        _draw_dashed_rect(draw, (x, y, w, h), color, width=2, dash=8, gap=4)
    else:
        draw.rectangle([x, y, x + w, y + h], outline=color, width=2)

    try:
        bbox = draw.textbbox((0, 0), label, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    except Exception:
        tw, th = draw.textsize(label, font=font)

    ly = y - th - 6
    if ly < 0:
        ly = y + h + 2
    lx = max(0, x)
    draw.rectangle([lx, ly, lx + tw + 4, ly + th + 4], fill=COLOR_LABEL_BG)
    draw.text((lx + 2, ly + 2), label, fill=color, font=font)


def _draw_debug_image(img_array, title: str, raw_spec: dict | None, ov: dict | None, hits: list[dict], out_path: Path):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("[draw] 未安装 Pillow，跳过绘制")
        return

    im = Image.fromarray(img_array[..., ::-1]).convert("RGB")
    draw = ImageDraw.Draw(im)
    font = _load_font(16)

    draw.rectangle([0, 0, min(im.size[0], 500), 26], fill=(0, 0, 0))
    draw.text((4, 3), title, fill=COLOR_TITLE, font=font)

    if raw_spec:
        rr = raw_spec.get("roi")
        rt = raw_spec.get("target")
        if rr:
            _draw_rect(draw, rr, COLOR_RAW_ROI, f"raw roi {_fmt_rect(rr)}", font, dashed=True)
        if rt:
            _draw_rect(draw, rt, COLOR_RAW_TARGET, f"raw target {_fmt_rect(rt)}", font, dashed=True)

    if ov:
        rr = ov.get("roi")
        rt = ov.get("target")
        if rr:
            _draw_rect(draw, rr, COLOR_ROI, f"roi {_fmt_rect(rr)}", font)
        if rt:
            _draw_rect(draw, rt, COLOR_TARGET, f"target {_fmt_rect(rt)}", font)

    for r in hits or []:
        box = r.get("box")
        text = r.get("text") or ""
        label = f"hit {_fmt_rect(box)} {text!r}"
        _draw_rect(draw, box, COLOR_HIT, label, font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)
    print(f"[draw] 已保存 {out_path}")


# ---------- 实机识别 sink ----------

class _ProbeSink(ContextEventSink):
    _instances: dict[int, "_ProbeSink"] = {}

    def __init__(self):
        super().__init__()
        self.enabled = False
        self.results: list[dict] = []

    @classmethod
    def get(cls, tasker) -> "_ProbeSink":
        key = id(tasker)
        if key not in cls._instances:
            sink = cls()
            tasker.add_context_sink(sink)
            cls._instances[key] = sink
        return cls._instances[key]

    def clear(self):
        self.results.clear()

    def _on_raw_notification(self, handle, msg, details):
        if not self.enabled:
            return
        if msg != "Node.Recognition.Succeeded":
            return
        reco_id = details.get("reco_id")
        if reco_id is None:
            return

        try:
            context = Context(handle)
            reco = context.tasker.get_recognition_detail(reco_id)
        except Exception:
            return
        if not reco or not reco.hit:
            return

        best = getattr(reco, "best_result", None)
        box = getattr(reco, "box", None)
        if box is None and best is not None:
            box = getattr(best, "box", None)

        text = getattr(best, "text", "") if best else ""
        score = getattr(best, "score", None) if best else None
        algo = getattr(reco, "algorithm", None)

        self.results.append({
            "node": details.get("name", "?"),
            "algo": algo,
            "box": list(box) if box else None,
            "text": str(text) if text else "",
            "score": score,
        })

def run_node(
    device_name: str,
    node_name: str,
    *,
    action: bool = False,
    draw: bool = False,
    parent: str | None = None,
    index: int = 0,
) -> int:
    from core.task_runner import get_runner

    try:
        runner = get_runner(device_name)
    except Exception as e:
        print(f"[run] 初始化设备失败: {e}")
        return 1

    _print_device_runner(device_name, runner)

    raw, ov, label, f = _get_raw_spec_and_ov(
        device_name, node_name, parent=parent, index=index, runner=runner,
    )
    if raw is None:
        print(f"[run] 未找到节点: {label}")
        return 1

    print("=" * 60)
    if f:
        print(f"[文件] {f.name}")
    print(f"[节点] {label}")
    _print_spec_section(raw, ov or {})

    if parent:
        entry = "__debug_node__"
    else:
        entry = node_name

    spec = dict(raw)
    if ov:
        spec.update(ov)
    spec["next"] = []
    if not action:
        spec["action"] = "DoNothing"

    pipeline_override = {entry: spec}

    img_before = None
    if draw:
        try:
            job_cap = runner.controller.post_screencap()
            job_cap.wait()
            img_before = job_cap.get()
        except Exception as e:
            print(f"[draw] 截图失败: {e}")

    sink = _ProbeSink.get(runner.tasker)
    sink.clear()
    sink.enabled = True
    try:
        job = runner.tasker.post_task(entry, pipeline_override=pipeline_override)
        job.wait()
        succeeded = bool(job.succeeded)
    except Exception as e:
        print(f"[run] post_task 异常: {e}")
        succeeded = False
    finally:
        sink.enabled = False

    print(f"[结果] job.succeeded={succeeded}")
    results = list(sink.results)
    if not results:
        print("[识别结果] 无")
    else:
        for r in results:
            print(f"[识别结果] node={r['node']} box={r['box']} "
                  f"text={r['text']!r} score={r['score']}")

    if draw and img_before is not None:
        out_path = _build_test_node_path(device_name, label)
        _draw_debug_image(img_before, f"{device_name} | {label}", raw, ov, results, out_path)

    return 0 if succeeded else 1


def dump_debug_pipeline(
    device_name: str,
    nodes: list[str],
    *,
    cut_next: bool = True,
    out: str | None = None,
    img_w: int | None = None,
) -> int:
    override_all = None
    try:
        from core.task_runner import get_runner
        runner = get_runner(device_name)
        override_all = runner._coord_override
    except Exception as e:
        print(f"[dump] 连接设备失败，回退离线 CoordStore: {e}")
        store = CoordStore(device_name)
        store.set_image_width(_resolve_img_w(device_name, img_w))
        override_all = store.build_override(PIPELINE_DIR)

    result = {}
    for node in nodes:
        f, raw = _find_node_spec(node)
        if raw is None:
            print(f"[dump] 未找到节点: {node}")
            continue
        spec = dict(raw)
        spec.update(override_all.get(node, {}))
        if cut_next:
            spec["next"] = []
        result[node] = spec

    out_path = Path(out) if out else DEBUG_DIR / f"debug_pipeline_{device_name}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fp:
        json.dump(result, fp, ensure_ascii=False, indent=2)
    print(f"[dump] 已写入 {out_path} ({len(result)} 个节点)")
    return 0