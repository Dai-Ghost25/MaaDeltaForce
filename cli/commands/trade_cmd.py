




# ---------- 交易 ----------

def register_subparser(subparsers):
    p_trade = subparsers.add_parser("trade", help="交易相关")
    trade_sub = p_trade.add_subparsers(dest="trade_cmd", required=True)

    p_scan = trade_sub.add_parser("scan", help="扫描并购买商品")
    p_scan.add_argument("items", nargs="*", help="指定商品（留空则用配置）")
    p_scan.add_argument("--list", dest="list_name", help="使用预定义清单")
    p_scan.set_defaults(func=cmd_trade_scan)

    trade_sub.add_parser("log", help="查看购买记录").set_defaults(func=cmd_trade_log)


def cmd_trade_scan(args):
    from core.trade_flow import run_scan_all

    results = run_scan_all(
        items=args.items if args.items else None,
        list_name=args.list_name,
    )

    print("\n===== 扫描结果 =====")
    for item, ok in results.items():
        print(f"  {'✓' if ok else '✗'} {item}")

    return 0 if results and all(results.values()) else 1

def cmd_trade_log(args):
    from core.purchase_log import format_summary
    print(format_summary())
    return 0


