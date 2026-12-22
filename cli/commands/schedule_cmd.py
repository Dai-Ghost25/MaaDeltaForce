



# ---------- 定时任务 ----------

def register_subparser(subparsers):
    p_sched = subparsers.add_parser("schedule", help="定时任务管理")
    sched_sub = p_sched.add_subparsers(dest="sched_cmd", required=True)
    sched_sub.add_parser("list").set_defaults(func=cmd_schedule_list)

    p_sr = sched_sub.add_parser("run", help="立即触发一次")
    p_sr.add_argument("name")
    p_sr.set_defaults(func=cmd_schedule_run)

    sched_sub.add_parser("daemon").set_defaults(func=cmd_schedule_daemon)


def cmd_schedule_list(args):
    from core.scheduler import ScheduleManager
    mgr = ScheduleManager()
    for s in mgr.schedules:
        run = mgr.run_counts.get(s["name"], 0)
        max_runs = s.get("max_runs", "-")
        mode = "时间盒" if (s.get("startup") or s.get("body") or s.get("shutdown")) else "任务列表"
        print(
            f"{s['name']:<16} enabled={str(s.get('enabled', True)):<5} "
            f"运行={run}/{max_runs}  {mode}"
        )
    return 0

def cmd_schedule_run(args):
    """手动触发一次定时任务（用于调试）"""
    from core.scheduler import ScheduleManager
    mgr = ScheduleManager()
    mgr._run_schedule(args.name)
    return 0

def cmd_schedule_daemon(args):
    """前台运行调度器"""
    from core.scheduler import ScheduleManager
    mgr = ScheduleManager()
    mgr.run_forever()
    return 0

