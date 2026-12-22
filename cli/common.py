
import logging

logger = logging.getLogger(__name__)

def setup_logging(level_name: str = "info", log_file: str | None = None):
    """
    配置 Python logging：
      - 控制台按 level_name 过滤（debug/info/warning/error/off）
      - 文件固定 DEBUG 级别（记录完整信息）
      - 根 logger 保持 DEBUG，由 handler 分级过滤
    """
    levels = {
        "debug": logging.DEBUG,
        "info": logging.INFO,
        "warning": logging.WARNING,
        "error": logging.ERROR,
        "off": logging.CRITICAL + 1,
    }
    level = levels.get(level_name.lower(), logging.INFO)

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.handlers.clear()

    console = logging.StreamHandler()
    console.setLevel(level)
    console.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    root.addHandler(console)

    if log_file:
        from pathlib import Path
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(log_path, encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s - %(message)s"
        ))
        root.addHandler(fh)

def _apply_maa_log_level(level: int):
    """
    覆盖 Maa C++ 日志等级：
      1. 写入 maa_option.json（下次启动生效）
      2. 尝试运行时设置（如 Maa API 支持）
    """
    import json
    from core.config import MAA_OPTION_FILE

    try:
        option = {}
        if MAA_OPTION_FILE.is_file():
            with open(MAA_OPTION_FILE, "r", encoding="utf-8") as f:
                option = json.load(f)
        option["stdout_level"] = level
        with open(MAA_OPTION_FILE, "w", encoding="utf-8") as f:
            json.dump(option, f, ensure_ascii=False, indent=2)
        logger.info(f"[maa-log-level] 已写入 maa_option.json: stdout_level={level}")
    except Exception as e:
        print(f"[maa-log-level] 写入 maa_option.json 失败: {e}")

    # 环境变量兜底：让 config._init_maa_option 读到（如果还没初始化）
    os.environ["MAA_STDOUT_LEVEL"] = str(level)

    # 尝试运行时设置
    try:
        from maa.tasker import Tasker
        if hasattr(Tasker, "set_stdout_level"):
            Tasker.set_stdout_level(level)
            logger.info(f"[maa-log-level] 运行时已设置: {level}")
    except Exception:
        pass

def _parse_vd_res(s: str) -> tuple[int, int]:
    try:
        w, h = s.lower().split("x")
        return int(w), int(h)
    except (ValueError, AttributeError):
        print(f"错误: --vd-res 格式应为 WxH，如 1280x720，收到: {s}")
        return (1280, 720)

def _ask(prompt: str, allow_empty: bool = False) -> str | None:
    """
    循环询问直到用户输入有效值。
    返回 None 表示用户按了 Ctrl+C / Ctrl+D。
    """
    while True:
        try:
            val = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            print()          # 只换行，不打印
            return None
        if val or allow_empty:
            return val
        print("  不能为空，请重新输入（Ctrl+C 取消）")

