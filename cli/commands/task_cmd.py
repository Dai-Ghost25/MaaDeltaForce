
from core.config import get_config
from core.task_runner import get_runner
from cli.common import _parse_vd_res


# ============================================================
#  任务与按次数循环
# ============================================================

def register_subparser(subparsers):
    subparsers.add_parser("list", help="列出所有启用的任务").set_defaults(func=cmd_list)

    p_show = subparsers.add_parser("show", help="显示单个任务详情")
    p_show.add_argument("task", help="任务名")
    p_show.set_defaults(func=cmd_show)

    p_run = subparsers.add_parser("run", help="执行任务")
    p_run.add_argument("task", nargs="*", help="任务名（可多个）")
    p_run.add_argument("--all", action="store_true", help="执行全部启用的任务")
    p_run.add_argument("-r", "--repeat", type=int, default=1, help="重复次数，-1=无限，默认 1")
    p_run.add_argument("--interval", type=float, default=10.0, help="每次循环间隔秒数")
    p_run.set_defaults(func=cmd_run)

def cmd_list(args):
    """列出所有启用的任务"""
    cfg = get_config()
    print(f"{'名称':<12} {'显示名':<12} {'入口':<20} 说明")
    print("-" * 70)
    for name in cfg.enabled_tasks():
        t = cfg.get_task(name)
        label = str(t.get("label", name))
        entry = str(t.get("entry", ""))
        desc = str(t.get("description", ""))
        print(f"{name:<12} {label:<12} {entry:<20} {desc}")
    return 0

def cmd_show(args):
    """显示单个任务的完整配置"""
    cfg = get_config()
    try:
        t = cfg.get_task(args.task)
    except KeyError as e:
        print(f"错误: {e}")
        return 1
    print(f"名称: {args.task}")
    for k, v in t.items():
        print(f"  {k}: {v}")
    return 0

def cmd_run(args):
    """执行任务（多账号外层循环 + 任务重复循环）"""
    import time
    cfg = get_config()

    if args.all:
        task_names = cfg.enabled_tasks()
    elif args.task:
        task_names = args.task
    else:
        print("错误: 请指定任务名，或用 --all 执行全部")
        return 1

    for name in task_names:
        if name not in cfg.tasks:
            print(f"错误: 未知任务 '{name}'")
            print(f"可用任务: {', '.join(cfg.tasks.keys())}")
            return 1

    from core.account_config import (
        resolve_accounts, AccountConfigError, get_qq,
    )
    from core.account_flow import build_login_override, notify_login_failure

    try:
        account_aliases, explicit_account = resolve_accounts(args.account)
    except AccountConfigError as e:
        print(f"错误: {e}")
        return 1

    if explicit_account:
        if not account_aliases:
            print("错误: 账号列表为空")
            return 1
        force_switch = True
    else:
        if cfg.default_account:
            try:
                account_aliases, _ = resolve_accounts(cfg.default_account)
            except AccountConfigError as e:
                print(f"错误: settings.default_account 无效: {e}")
                return 1
            force_switch = False
        else:
            account_aliases = []
            force_switch = False

    repeat = args.repeat if args.repeat is not None else 1
    interval = args.interval if args.interval is not None else 5.0
    vd_res = _parse_vd_res(args.vd_res) if args.vd else None
    runner = get_runner(
        args.device,
        virtual=args.vd,
        vd_res=vd_res,
        vd_app=args.vd_app,
    )

    total_runs = 0
    total_success = 0
    total_fail = 0
    overall_ok = True

    try:
        if not account_aliases:
            print("\n===== 使用当前账号（未指定 -q，且无 default_account） =====")
            account_aliases = [None]
            force_switch = False

        for acc_idx, alias in enumerate(account_aliases):
            if alias is not None:
                print(f"\n===== 账号: {alias} =====")
                qq = get_qq(alias)
                override = build_login_override(alias, force_switch=force_switch)
                runner.set_account_context(alias, qq)

                ok_start = runner.run_task("启动游戏", pipeline_override=override)
                if not ok_start:
                    notify_login_failure(runner, alias, qq)
                    overall_ok = False
                    print(f"✗ 启动/登录失败，跳过账号: {alias}")
                    continue
            else:
                print("\n===== 使用当前账号 =====")
                runner.set_account_context(None, None)

            round_num = 0
            while repeat == -1 or round_num < repeat:
                round_num += 1
                label = f"第 {round_num} 轮" + ("（无限）" if repeat == -1 else f"/{repeat}")
                print(f"\n{'='*40}")
                print(f"  {label}")
                print(f"{'='*40}")

                for name in task_names:
                    try:
                        ok = runner.run_task(name)
                    except Exception as e:
                        logger.error(f"[{name}] 异常: {e}")
                        ok = False

                    total_runs += 1
                    if ok:
                        total_success += 1
                    else:
                        total_fail += 1

                    print(f"  {'✓' if ok else '✗'} {name}")

                if (repeat == -1 or round_num < repeat) and interval and interval > 0:
                    print(f"\n等待 {interval} 秒...")
                    time.sleep(interval)

    except KeyboardInterrupt:
        print("\n\n⚠️ 收到 Ctrl+C，停止循环")
        runner.stop()
        overall_ok = False
    finally:
        runner.flush_notifications()

    print(f"\n{'='*40}")
    print(f"  总计: {total_runs} 次执行，成功 {total_success}，失败 {total_fail}")
    print(f"{'='*40}")

    if not overall_ok:
        return 1
    return 0 if total_fail == 0 else 1

