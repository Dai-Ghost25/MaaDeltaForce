# core/calibrate.py
import logging

from core.coords import BASE_W

logger = logging.getLogger(__name__)


class CalibrationError(Exception):
    pass


_DEFAULT_ANCHORS = [
    {"text": "仓库", "base_roi": [54, 652, 46, 26], "align": "left"},
    {"text": "设置", "base_roi": [1229, 45, 37, 19], "align": "right"},
]


def _load_anchors() -> list[dict]:
    from core.config import CONFIG_DIR
    import yaml

    anchor_file = CONFIG_DIR / "calibration_anchors.yaml"
    if anchor_file.is_file():
        try:
            with open(anchor_file, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            anchors = data.get("anchors")
            if anchors:
                return anchors
        except Exception as e:
            logger.warning(f"读取 calibration_anchors.yaml 失败: {e}")
    return _DEFAULT_ANCHORS


class _CalibrationSink:
    """
    捕获一次 OCR 任务的所有识别结果。
    duck-type：提供 _on_raw_notification 即可被 MaaFramework 调用。
    使用 enabled 标志控制是否收集，避免多次校准累积 sink。
    """
    _instance = None

    def __init__(self):
        self.results: list[dict] = []
        self.enabled: bool = False

    @classmethod
    def get(cls, tasker):
        if cls._instance is None:
            cls._instance = cls()
            try:
                tasker.add_context_sink(cls._instance)
            except Exception as e:
                logger.debug(f"注册校准 sink 失败: {e}")
        return cls._instance

    def clear(self):
        self.results = []

    def _on_raw_notification(self, handle, msg, details):
        if not self.enabled:
            return
        if msg != "Node.Recognition.Succeeded":
            return

        reco_id = details.get("reco_id")
        if reco_id is None:
            return

        try:
            from maa.context import Context
            context = Context(handle)
            reco = context.tasker.get_recognition_detail(reco_id)
        except Exception as e:
            logger.debug(f"读取识别结果失败: {e}")
            return
        if not reco or not reco.hit:
            return

        all_results = getattr(reco, "all_results", None)
        if all_results:
            for res in all_results:
                text = getattr(res, "text", "")
                box = getattr(res, "box", None)
                if box and text:
                    self.results.append({"text": str(text), "box": list(box)})
            return

        best = getattr(reco, "best_result", None)
        if best:
            text = getattr(best, "text", "")
            box = getattr(best, "box", None)
            if box and text:
                self.results.append({"text": str(text), "box": list(box)})


def _run_fullscreen_ocr(runner, img_w: int, expected: str = "") -> list[dict]:
    """跑一次全屏 OCR，返回 text + box 列表。"""
    node_name = "__calibration_ocr__"
    pipeline_override = {
        node_name: {
            "recognition": "OCR",
            "roi": [0, 0, img_w, 720],
            "expected": expected,
            "action": "DoNothing",
        }
    }

    sink = _CalibrationSink.get(runner.tasker)
    sink.clear()
    sink.enabled = True
    try:
        runner.tasker.post_task(node_name, pipeline_override=pipeline_override).wait()
    finally:
        sink.enabled = False
    return list(sink.results)


def calibrate_margins(
    device_name: str,
    *,
    dry_run: bool = False,
    interactive: bool = True,
) -> dict:
    from core.task_runner import get_runner
    from core.device_config import load_devices, save_devices, get_device

    runner = get_runner(device_name)

    # 1. 检测图像空间宽度
    img_w = runner._detect_image_width()
    if not img_w:
        raise CalibrationError(
            "无法检测截图宽度。请确认游戏已横屏运行，且 ADB 截图正常。"
        )

    if img_w != BASE_W:
        msg = (
            f"当前图像空间宽度为 {img_w}，不是 1280。\n"
            f"请将设备分辨率调整为 16:9（如 1920×1080 或 2560×1440），\n"
            f"使 Maa 短边对齐 720 后图像宽度为 1280，再重新校准。"
        )
        if interactive:
            print(f"\n⚠️  {msg}")
            ans = input("是否仍要继续？[y/N]: ").strip().lower()
            if ans not in ("y", "yes", "是"):
                raise CalibrationError("用户取消校准")
        else:
            raise CalibrationError(msg)

    # 2. 全屏 OCR（不限制 expected，拿全量结果）
    ocr_results = _run_fullscreen_ocr(runner, img_w, expected="")
    if not ocr_results:
        raise CalibrationError("全屏 OCR 未返回任何结果")

    # 3. 匹配锚点反推 safe_area
    anchors = _load_anchors()
    left_vals: list[float] = []
    right_vals: list[float] = []
    sx = img_w / BASE_W

    for anchor in anchors:
        text = anchor["text"]
        base_roi = anchor["base_roi"]
        align = anchor.get("align", "none")

        matched = [r for r in ocr_results if text in r["text"]]
        if not matched:
            logger.warning(f"未在 OCR 结果中找到锚点文本: {text!r}")
            continue

        best = matched[0]
        box = best["box"]
        actual_x, actual_w = box[0], box[2]
        base_x, base_w = base_roi[0], base_roi[2]

        if align == "left":
            calc = actual_x - base_x * sx
            left_vals.append(calc)
            logger.info(
                f"[calibrate] left 锚点 {text!r}: actual_x={actual_x} "
                f"base_x={base_x} → safe_left={calc:.1f}"
            )
        elif align == "right":
            actual_right = actual_x + actual_w
            base_right = base_x + base_w
            calc = base_right * sx - actual_right
            right_vals.append(calc)
            logger.info(
                f"[calibrate] right 锚点 {text!r}: actual_right={actual_right} "
                f"base_right={base_right} → safe_right={calc:.1f}"
            )

    if not left_vals and not right_vals:
        raise CalibrationError(
            "没有匹配到任何可用锚点。请检查 calibration_anchors.yaml 中的文本是否与主页一致。"
        )

    new_left = round(sum(left_vals) / len(left_vals)) if left_vals else None
    new_right = round(sum(right_vals) / len(right_vals)) if right_vals else None

    # 4. 读取当前值
    device = get_device(device_name)
    safe = device.get("safe_area") or device.get("margin") or {}
    cur_left = int(safe.get("left", 0))
    cur_right = int(safe.get("right", 0))

    final_left = new_left if new_left is not None else cur_left
    final_right = new_right if new_right is not None else cur_right
    changed = (final_left != cur_left) or (final_right != cur_right)

    print(f"\n设备: {device_name}")
    print(f"  当前 safe_area: left={cur_left}, right={cur_right}")
    print(f"  建议 safe_area: left={final_left}, right={final_right}")
    if new_left is None:
        print("  （未找到 left 锚点，left 保持原值）")
    if new_right is None:
        print("  （未找到 right 锚点，right 保持原值）")

    if not changed:
        print("  无需更改。")
        return {"safe_left": final_left, "safe_right": final_right, "changed": False}

    if dry_run:
        print("  （--dry-run：未写回 devices.yaml）")
        return {"safe_left": final_left, "safe_right": final_right, "changed": True}

    if interactive:
        ans = input("\n是否写回 devices.yaml？[y/N]: ").strip().lower()
        if ans not in ("y", "yes", "是"):
            print("已取消写回。")
            return {"safe_left": cur_left, "safe_right": cur_right, "changed": False}

    cfg = load_devices()
    if device_name not in cfg["devices"]:
        raise CalibrationError(f"设备 {device_name} 不在 devices.yaml 中")
    cfg["devices"][device_name]["safe_area"] = {"left": final_left, "right": final_right}
    save_devices(cfg)
    print("已写回 devices.yaml（字段: safe_area）。")
    return {"safe_left": final_left, "safe_right": final_right, "changed": True}


def calibrate_device(device_name: str, *, dry_run: bool = False, interactive: bool = True) -> dict:
    return calibrate_margins(device_name, dry_run=dry_run, interactive=interactive)