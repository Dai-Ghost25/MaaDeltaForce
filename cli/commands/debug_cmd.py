# cli/debug_cmd.py
import sys

from core.device_config import get_active_device_name


def register_subparser(subparsers):
    p = subparsers.add_parser(
        "debug",
        help="单节点调试：静态坐标 / 实机识别 / 导出 MaaDebugger pipeline",
    )
    sub = p.add_subparsers(dest="debug_cmd", required=True)

    p_show = sub.add_parser("show", help="静态打印原始 / adapt / 转换后坐标")
    p_show.add_argument("node", help="节点名")
    p_show.add_argument("--img-w", type=int, default=None, help="图像空间宽度，默认按设备 resolution 推算或 1280")
    p_show.add_argument("--parent", default=None, help="从父节点的 all_of/any_of 取子节点")
    p_show.add_argument("--index", type=int, default=0, help="子节点索引，默认 0")
    p_show.set_defaults(func=cmd_debug_show)

    p_run = sub.add_parser("run", help="实机跑单个节点（默认只识别、清空 next）")
    p_run.add_argument("node", help="节点名；用 --parent 时可作为显示标签")
    p_run.add_argument("--action", action="store_true", help="保留原 action（默认 DoNothing）")
    p_run.add_argument("--draw", action="store_true", help="截图并画框，保存 debug/test_node_<node>.png")
    p_run.add_argument("--parent", default=None, help="从父节点的 all_of/any_of 取子节点")
    p_run.add_argument("--index", type=int, default=0, help="子节点索引，默认 0")
    p_run.set_defaults(func=cmd_debug_run)

    p_dump = sub.add_parser("dump", help="导出转换后坐标的 pipeline JSON，供 MaaDebugger 使用")
    p_dump.add_argument("nodes", nargs="+", help="节点名列表")
    p_dump.add_argument("--no-cut-next", action="store_true", help="不清空 next")
    p_dump.add_argument("--out", default=None, help="输出路径，默认 debug/debug_pipeline_<device>.json")
    p_dump.add_argument("--img-w", type=int, default=None, help="离线回退时的图像宽度")
    p_dump.set_defaults(func=cmd_debug_dump)

def _device_or_err(args) -> str | None:
    device = getattr(args, "device", None) or get_active_device_name()
    if not device:
        print("错误: 请用 -D 指定设备，或在 devices.yaml 设置 default")
        return None
    return device


def cmd_debug_show(args):
    device = _device_or_err(args)
    if not device:
        return 1
    from core.node_debug import show_node
    return show_node(
        device,
        args.node,
        img_w=args.img_w,
        parent=args.parent,
        index=args.index,
    )


def cmd_debug_run(args):
    device = _device_or_err(args)
    if not device:
        return 1
    from core.node_debug import run_node
    return run_node(
        device,
        args.node,
        action=args.action,
        draw=args.draw,
        parent=args.parent,
        index=args.index,
    )


def cmd_debug_dump(args):
    device = _device_or_err(args)
    if not device:
        return 1
    from core.node_debug import dump_debug_pipeline
    return dump_debug_pipeline(
        device,
        args.nodes,
        cut_next=not args.no_cut_next,
        out=args.out,
        img_w=args.img_w,
    )


