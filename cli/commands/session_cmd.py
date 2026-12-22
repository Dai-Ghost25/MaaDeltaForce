
from core import session_config
from core.config import get_config
from core.task_runner import get_runner

# ============================================================
#  时间盒：一次启动 → 多次 body → 一次关闭
# ============================================================

def tc():
    return session_config

def register_subparser(subparsers):
    p_sess = subparsers.add_parser(
        "session",
        help="会话：一次启动 → 多次 body → 一次关闭",
    )
    sess_sub = p_sess.add_subparsers(dest="session_cmd", required=True)

    sess_sub.add_parser("list", help="列出 session.yaml 里的档案").set_defaults(
        func=cmd_session_list
    )

    p_sess_show = sess_sub.add_parser("show", help="显示某个档案的完整约束")
    p_sess_show.add_argument("name", help="档案名")
    p_sess_show.set_defaults(func=cmd_session_show)

    p_sess_run = sess_sub.add_parser("run", help="运行会话（可省略档案名）")
    p_sess_run.add_argument("name", nargs="?", help="session.yaml 里的档案名（可省略）")
    p_sess_run.add_argument("task", nargs="*", help="任务名（覆盖档案里的 body）")
    p_sess_run.add_argument("--all", action="store_true", help="用全部启用的任务作为 body")
    p_sess_run.add_argument("--dry-run", action="store_true", help="只试算，不连设备")
    _add_body_repeat_arg(p_sess_run)
    p_sess_run.set_defaults(func=cmd_session_run)

    p_sess_run.add_argument(
        "-S", "--startup", action="append", default=[], metavar="任务",
        help="启动阶段任务（只跑一次），可重复；出现 -S/-B/-E 即视为临时会话"
    )
    p_sess_run.add_argument(
        "-B", "--body", action="append", default=[], metavar="任务",
        help="循环阶段任务，可重复"
    )
    p_sess_run.add_argument(
        "-E", "--shutdown", action="append", default=[], metavar="任务",
        help="关闭阶段任务（只跑一次），可重复"
    )

def tc_finalize(cfg):
    """把已合并的配置 dict 转成 Session（含 --wait-until 的顺延处理）。"""
    from core.session import Clock, Session, parse_hhmm
    cfg = dict(cfg)

    until = cfg.get("until")
    if cfg.get("wait_until") and until is not None and not isinstance(until, Clock):
        # 时刻已过则顺延到明天（例如现在 20:00，--until 07:30 --wait-until）
        until = Clock(parse_hhmm(until, "截止时刻"), wait_passed=True)
    elif isinstance(until, str):
        until = Clock(parse_hhmm(until, "截止时刻"))
    cfg["until"] = until

    max_wait = cfg.get("max_wait")
    if max_wait in ("", None):
        cfg["max_wait"] = None

    cfg.setdefault("tasks", [])
    return Session(
        name=cfg.get("name", "session"),
        startup=list(cfg.get("startup") or []),
        body=list(cfg.get("body") or cfg.get("tasks") or []),
        shutdown=list(cfg.get("shutdown") or []),
        tasks=list(cfg.get("tasks") or []),
        repeat=cfg.get("repeat"),
        body_repeat=cfg.get("body_repeat"),
        duration=cfg.get("duration"),
        until=cfg.get("until"),
        window=cfg.get("active"),
        quiet=cfg.get("quiet"),
        wait_quiet=bool(cfg.get("wait_quiet", False)),
        force_cut=bool(cfg.get("force_cut", False)),
        interval=float(cfg.get("interval") or 0),
        max_wait=cfg.get("max_wait"),
        notify=cfg.get("notify"),
        keep_open=bool(cfg.get("keep_open", False)),
        skip_if_missed=bool(cfg.get("skip_if_missed", False)),
        skip_if_until_passed=bool(cfg.get("skip_if_until_passed", False)),
    )

def _build_session(name, overrides, profile):
    """合并 defaults / profile / overrides → 配置 dict"""
    from core.session_config import merge, get_defaults

    try:
        defaults = get_defaults()
    except Exception as e:
        print(f"警告: 读取 session.yaml defaults 失败: {e}")
        defaults = {}

    cfg = merge(profile=profile, overrides=overrides, defaults=defaults)
    cfg["name"] = name or cfg.get("name") or "session"
    return cfg

def _session_overrides(args) -> dict:
    """
    把命令行参数转成时间盒覆盖项（None = 未指定，不覆盖档案）。

    -r 在所有命令里都表示「body 跑几次」，覆盖档案的 body_repeat。
    """
    return {
        "body_repeat": getattr(args, "repeat", None),
        "duration": getattr(args, "duration", None),
        "until": getattr(args, "until", None),
        "wait_until": True if getattr(args, "wait_until", False) else None,
        "active": getattr(args, "active", None),
        "quiet": getattr(args, "quiet", None),
        "wait_quiet": True if getattr(args, "wait_quiet", False) else None,
        "force_cut": True if getattr(args, "force_cut", False) else None,
        "interval": getattr(args, "interval", None),
        "max_wait": getattr(args, "max_wait", None),
        "notify": getattr(args, "notify", None),
        "keep_open": True if getattr(args, "keep_open", False) else None,
        "skip_if_missed": True if getattr(args, "skip_if_missed", False) else None,
    }

def _validate_tasks(box, cfg) -> int:
    unknown = [t for t in box.all_tasks if t not in cfg.tasks]
    if unknown:
        print(f"错误: 未知任务 {', '.join(unknown)}")
        print(f"可用任务: {', '.join(cfg.tasks.keys())}")
        return 1
    if not box.all_tasks:
        print("错误: 时间盒里没有任务（用 --all、指定任务名，或在档案里写 body）")
        return 1
    return 0

def _print_box(box, title="时间盒"):
    print(f"{title}: {box.name}")
    for line in box.describe_lines():
        print(f"  {line}")

def _confirm_if_unlimited(box) -> bool:
    """完全没有上限时提醒一下（避免以为在跑 8 小时，结果跑到天亮）。"""
    if not box.infinite:
        return True
    if not (sys.stdin and sys.stdin.isatty()):
        return True
    print("\n⚠️ 这个时间盒没有轮数上限，也没有时间上限，会一直跑到 Ctrl+C。")
    if box.all_tasks:
        print(f"   任务: {' → '.join(box.all_tasks)}")
    try:
        answer = input("   确认继续？[y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer not in ("y", "yes", "是"):
        print("已取消。提示: 加 -d 8h / -u 12:00 / -r 3 之类的上限。")
        return False
    return True

def _session_loop(box, notify=None, args=None):
    from core.session import run_session
    from core.account_config import (
        resolve_accounts, AccountConfigError, get_qq,
    )
    from core.account_flow import build_login_override
    from dataclasses import replace

    if not _confirm_if_unlimited(box):
        return 1

    try:
        aliases, explicit = resolve_accounts(args.account if args else None)
    except AccountConfigError as e:
        print(f"错误: {e}")
        return 1

    if explicit:
        if not aliases:
            print("错误: 账号列表为空")
            return 1
        if not _check_account_startup(box):
            return 1
        accounts = aliases
    else:
        accounts = [None]

    vd_res = _parse_vd_res(args.vd_res) if (args and args.vd) else None
    runner = get_runner(
        args.device if args else None,
        virtual=args.vd if args else False,
        vd_res=vd_res,
        vd_app=args.vd_app if args else None,
    )

    overall_ok = True
    for idx, alias in enumerate(accounts):
        is_last = (idx == len(accounts) - 1)
        current_box = box

        if alias is not None:
            qq = get_qq(alias)
            print(f"\n===== 账号: {alias} (QQ:{qq}) =====")
            runner.set_account_context(alias, qq)
            runner.set_account_login_override(
                build_login_override(alias, force_switch=True)
            )
        else:
            runner.set_account_context(None, None)
            runner.clear_account_login_override()

        if not is_last and current_box.shutdown:
            new_shutdown = [t for t in current_box.shutdown if t != "关闭游戏"]
            if len(new_shutdown) != len(current_box.shutdown):
                current_box = replace(current_box, shutdown=new_shutdown)
                print("（非最后一个账号，跳过关闭游戏）")

        result = run_session(runner, current_box, notify=notify)

        if result.stop_reason == "error":
            overall_ok = False
        if result.interrupted:
            overall_ok = False
            runner.clear_account_login_override()
            runner.clear_account_context()
            break
        if not result.ok:
            overall_ok = False

        runner.clear_account_login_override()
        runner.clear_account_context()

    if overall_ok:
        return 0
    return 1

def _build_temp_session(args) -> "Session":
    from core.session import Session

    name = args.name if args.name else "临时会话"
    return Session(
        name=name,
        startup=list(args.startup or []),
        body=list(args.body or []),
        shutdown=list(args.shutdown or []),
        body_repeat=args.repeat,
        notify=getattr(args, "notify", None),
    )

def _check_account_startup(box) -> bool:
    """-q 指定账号时，校验 startup 是否包含启动游戏。"""
    startup = list(box.startup or [])
    body = list(box.body or [])

    if "启动游戏" in startup:
        return True

    if "启动游戏" in body:
        if box.body_repeat == 1:
            print("警告: 启动游戏在 body 中且 body_repeat=1，建议放到 startup")
            return True
        print("错误: 指定了账号，但 startup 缺少“启动游戏”，且启动游戏在 body 中会重复执行。")
        print("请改为: python mdf.py -q <账号> session run -S 启动游戏 -B ... -E ... -r ...")
        return False

    print("错误: 指定了账号，但 startup 缺少“启动游戏”，账号切换不会生效。")
    print("请改为: python mdf.py -q <账号> session run -S 启动游戏 -B ... -E ... -r ...")
    return False

def _add_body_repeat_arg(p):
    p.add_argument(
        "-r", "--repeat", type=int, default=None, metavar="次数",
        help="body 跑的次数，-1 或 0 = 不限；默认用档案里的配置"
    )

def cmd_session_list(args):
    tcc = tc()
    try:
        profiles = tcc.load_profiles()
    except tcc.SessionConfigError as e:
        print(f"错误: {e}")
        return 1
    if not profiles:
        print(f"session.yaml 里还没有时间盒档案（文件: {tcc.TIMEBOX_FILE}）")
        return 0

    cfg = get_config()
    defaults = tcc.get_defaults()
    errors = tcc.validate_all(cfg.tasks.keys())
    if errors:
        print("⚠️ session.yaml 校验发现问题:")
        for e in errors:
            print(f"  - {e}")
        print()

    print(f"{'名称':<20} {'body':<7} {'关闭':<7} {'时间约束':<26} 任务")
    print("-" * 108)
    for p in profiles:
        merged = tcc.merge(profile=p, defaults=defaults)
        body_n = merged.get("body_repeat")
        body_txt = "不限" if body_n in (None, -1, 0) else str(body_n)
        close = "保持" if merged.get("keep_open") else ("关闭" if merged.get("shutdown") else "-")
        limits = []
        if merged.get("duration") is not None:
            limits.append(f"时长{merged['duration']}")
        if merged.get("until") is not None:
            limits.append(f"到{merged['until']}")
        if merged.get("active") is not None:
            limits.append(f"窗口{merged['active']}")
        if merged.get("quiet") is not None:
            limits.append(f"安静{merged['quiet']}")
        body_tasks = merged.get("body") or merged.get("tasks") or []
        print(
            f"{merged.get('name', ''):<20} {body_txt:<7} {close:<7} "
            f"{('、'.join(limits) or '无'):<26} {' → '.join(body_tasks)}"
        )
    print(f"\n共 {len(profiles)} 个档案。运行: python mdf.py session run <名称>")

    return 0

def cmd_session_show(args):
    tcc = tc()
    try:
        profile = tcc.get_profile(args.name)
    except KeyError:
        print(f"错误: 未找到时间盒档案: {args.name}")
        print(f"可用档案: {', '.join(tcc.list_names()) or '（无）'}")
        return 1
    except tcc.SessionConfigError as e:
        print(f"错误: {e}")
        return 1

    errors = tcc.validate(profile, get_config().tasks.keys())
    print(f"档案: {args.name}")
    for line in tcc.describe(profile):
        print(f"  {line}")

    print("\n实际生效的约束:")
    try:
        box = tc_finalize(dict(profile, name=args.name))
        for line in box.describe_lines():
            print(f"  {line}")
        for w in tcc.warnings(profile):
            print(f"  ⚠️ {w}")
    except Exception as e:
        print(f"  ⚠️ 构造失败: {e}")

    if errors:
        print("\n⚠️ 校验发现问题:")
        for e in errors:
            print(f"  - {e}")
    return 0 if not errors else 1

def _load_profile_or_tasks(args, cfg, tcc):
    """
    解析位置参数：
      session run <档案名> [更多任务] ...
      session run <任务名> [任务名...] -d 8h
    返回 (name, profile, task_names, 错误信息)
    """
    profile = {}
    positional = [t for t in [args.name] + list(args.task or []) if t]

    if args.name:
        try:
            profile = tcc.get_profile(args.name)
            return args.name, profile, list(args.task or []), None
        except KeyError:
            if args.task:
                return "临时时间盒", {}, positional, None
            return None, {}, None, (
                f"错误: 未找到时间盒档案: {args.name}\n"
                f"可用档案: {', '.join(tcc.list_names()) or '（无）'}\n"
                "（想临时跑任务可以写: python mdf.py session run <任务名> [更多任务] -d 8h）"
            )
        except tcc.SessionConfigError as e:
            return None, {}, None, f"错误: {e}"

    if not positional and not args.all:
        args.all = True
    return "临时时间盒", {}, positional, None

def cmd_session_run(args):
    tcc = tc()
    cfg = get_config()

    has_temp = bool(args.startup or args.body or args.shutdown)

    if has_temp:
        if args.task:
            print("错误: 使用 -S/-B/-E 临时会话时，不能再传位置参数任务")
            return 1
        try:
            box = _build_temp_session(args)
        except Exception as e:
            print(f"错误: 临时会话配置有误: {e}")
            return 1
        if not box.all_tasks:
            print("错误: 临时会话没有任务，请至少指定 -S/-B/-E 之一")
            return 1
    else:
        name, profile, task_names, err = _load_profile_or_tasks(args, cfg, tcc)
        if err:
            print(err)
            return 1

        override = _session_overrides(args)
        if not profile:
            if args.all:
                override["body"] = cfg.enabled_tasks()
            elif task_names:
                override["body"] = task_names
        elif task_names:
            override["body"] = task_names

        cfg_dict = _build_session(name, override, profile)

        errors = tcc.validate(cfg_dict, cfg.tasks.keys())
        if errors:
            print("错误: 时间盒配置有问题:")
            for e in errors:
                print(f"  - {e}")
            return 1

        try:
            box = tc_finalize(cfg_dict)
        except Exception as e:
            print(f"错误: {e}")
            return 1

    rc = _validate_tasks(box, cfg)
    if rc:
        return rc

    if args.dry_run:
        _print_box(box)
        end = box.deadline
        if end:
            print(f"\n预计结束: {end:%Y-%m-%d %H:%M:%S}")
        elif box.body_times() not in (None, -1):
            print(f"\n没有时间上限，跑满 {box.body_times()} 次 body 后结束")
        else:
            print("\n没有时间上限（只能靠轮数或 Ctrl+C 结束）")
        check = box.check(box.started_at, done_body=0, done_rounds=0)
        if check.not_ready:
            wait = check.wait_seconds or 0
            print(f"当前状态: {check.reason_label}，还需等待 {wait:.0f} 秒")
        elif check.finished:
            tail = f"（{check.detail}）" if check.detail else ""
            print(f"当前状态: 会立即结束：{check.reason_label}{tail}")
        else:
            print("当前状态: 可以立即开始")
        for w in tcc.warnings({**cfg.tasks, **{}}):
            pass
        print("\n（--dry-run：没有连接设备，也没有执行任何任务）")
        return 0

    return _session_loop(box, notify=box.notify, args=args)


