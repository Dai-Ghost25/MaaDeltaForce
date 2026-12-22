# cli/main.py
import argparse
import os
import sys

from cli.common import setup_logging, _apply_maa_log_level


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mdf",
        description="MaaDeltaForce 任务调度工具",
    )
    # ---- 日志控制 ----
    parser.add_argument(
        "-v", "--verbose", action="count", default=0,
        help="快捷开启 Python DEBUG 日志（等价于 --log-level debug）；可叠加 -v -v"
    )
    parser.add_argument(
        "--log-level",
        choices=["debug", "info", "warning", "error", "off"],
        default="info",
        help="控制台 Python 日志等级，默认 info；详细日志始终写入 --log-file"
    )
    parser.add_argument(
        "--log-file",
        default="logs/runtime.log",
        help="DEBUG 级完整日志写入路径，默认 logs/runtime.log；传空字符串禁用"
    )
    parser.add_argument(
        "--maa-log-level",
        type=int,
        choices=[0, 1, 2, 3, 4],
        default=None,
        help="MaaFramework C++ 日志等级：0=关闭 1=Error 2=Warning(默认) 3=Info 4=Debug；"
             "写入 maa_option.json，下次启动生效"
    )
    parser.add_argument(
        "-D", "--device", default=None, metavar="设备",
        help="设备别名 / IP:端口 / USB 序列号。"
            "不指定则按 settings.default_device → devices.yaml default → adb 自动发现 的顺序确定"
    )
    parser.add_argument(
        "-q", "--account", default=None, metavar="账号/列表",
        help="accounts.yaml 里的账号别名或列表别名；"
             "不是 quiet。不指定时：已登录直接用当前，未登录用 settings.default_account"
    )
    parser.add_argument(
        "--vd", action="store_true",
        help="使用虚拟屏（需配合 -D 指定物理设备）"
    )
    parser.add_argument(
        "--vd-res", default="1280x720", metavar="WxH",
        help="虚拟屏分辨率，默认 1280x720"
    )
    parser.add_argument(
        "--vd-app", default=None, metavar="包名",
        help="虚拟屏启动的应用包名，默认 com.tencent.tmgp.dfm"
    )
    
    sub = parser.add_subparsers(dest="command", required=True)

    from cli.commands import (
        task_cmd, device_cmd, session_cmd,
        schedule_cmd, trade_cmd, debug_cmd,
    )
    for mod in (
        task_cmd, device_cmd, session_cmd,
        schedule_cmd, trade_cmd, debug_cmd,
    ):
        mod.register_subparser(sub)

    return parser

def main():
    parser = build_parser()
    args = parser.parse_args()

    # Python 日志：-v 优先于 --log-level
    python_level = "debug" if args.verbose > 0 else args.log_level
    setup_logging(python_level, args.log_file or None)

    # Maa C++ 日志覆盖（写入 maa_option.json + 环境变量 + 运行时尝试）
    if args.maa_log_level is not None:
        _apply_maa_log_level(args.maa_log_level)

    if args.device:
        os.environ["MDF_DEVICE"] = args.device

    sys.exit(args.func(args))

if __name__ == "__main__":
    main()