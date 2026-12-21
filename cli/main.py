# cli/main.py
import argparse
import os
import sys
import logging

from core.config import get_config
from core.task_runner import get_runner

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


# ============================================================
#  任务与按次数循环
# ============================================================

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

# ============================================================
#  设备管理
# ============================================================

def cmd_device_list(args):
    """设备列表：当前设备 → 未注册设备 → 已注册设备"""
    from core.device_config import (
        load_devices, get_default_device_name, _normalize_address,
        DeviceConfigError,
    )
    from core.device_discovery import detect_devices, DeviceDiscoveryError
    from core.config import get_config

    cfg = load_devices()
    devices = cfg.get("devices", {})
    default_name = get_default_device_name()

    # 扫描在线设备（adb 不可用时降级）
    online_serials: set[str] = set()
    online_devices = []
    adb_ok = True
    adb_error = None
    try:
        online_devices = detect_devices(get_config().adb_path)
        online_serials = {d.serial for d in online_devices}
    except DeviceDiscoveryError as e:
        adb_ok = False
        adb_error = str(e)

    def _format(name: str, d: dict, is_default: bool = False) -> str:
        try:
            addr = _normalize_address(d.get("adb_address", ""))
        except DeviceConfigError:
            addr = str(d.get("adb_address", "?"))
        if not adb_ok:
            status = "[?]"
        elif addr in online_serials:
            status = "[在线]"
        else:
            status = "[离线]"
        mark = "*" if is_default else " "
        line = f"  {mark} {name}  →  {addr}  {status}"
        desc = d.get("description", "")
        if desc:
            line += f"  {desc}"
        return line

    # ---------- 1. 当前设备 ----------
    print("【默认设备】")
    if default_name and default_name in devices:
        print(_format(default_name, devices[default_name], is_default=True))
    else:
        print("  （未配置默认设备。运行时将自动发现，或用 -D 指定）")

    # ---------- 2. 未注册设备 ----------
    registered_addrs: set[str] = set()
    for d in devices.values():
        try:
            registered_addrs.add(_normalize_address(d.get("adb_address", "")))
        except DeviceConfigError:
            pass

    unregistered = [d for d in online_devices if d.serial not in registered_addrs]

    print()
    print("【未注册设备】")
    if not adb_ok:
        print(f"  ⚠️  无法扫描: {adb_error}")
    elif unregistered:
        for d in unregistered:
            print(f"  {d.serial} ({d.kind})")
        print(f"\n  注册: mdf.py device add <名称> --adb <地址>")
        print(f"  示例: mdf.py device add my_phone --adb {unregistered[0].serial}")
    else:
        print("  （无）")

    # ---------- 3. 已注册设备（不含当前） ----------
    others = {n: d for n, d in devices.items() if n != default_name}
    print()
    print(f"【已注册设备】（{len(others)} 台，不含当前设备）")
    if others:
        for name, d in others.items():
            print(_format(name, d))
    else:
        print("  （无）")

    return 0


def cmd_device_show(args):
    from core.device_config import get_device, DeviceConfigError
    try:
        d = get_device(args.name)
    except DeviceConfigError as e:
        print(f"错误: {e}")
        return 1
    print(f"设备: {args.name}")
    for k, v in d.items():
        print(f"  {k}: {v}")
    return 0


def cmd_device_use(args):
    from core.device_config import set_default_device, DeviceConfigError
    try:
        set_default_device(args.name)
    except DeviceConfigError as e:
        print(f"错误: {e}")
        return 1
    print(f"已切换默认设备为: {args.name}")
    return 0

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


def _validate_device_name(name: str) -> str | None:
    """
    宽松校验设备别名。返回错误信息，None 表示通过。
    禁止：
      - 空字符串
      - IPv4 格式（如 192.168.1.1），会和地址解析冲突
      - IPv4:端口格式（如 192.168.1.1:5555）
      - 包含冒号（:），会和地址解析冲突
    """
    import re

    if not name:
        return "设备名不能为空"
    if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?", name):
        return (
            f"设备名不能是 IP 格式（{name}），会和地址解析冲突。"
            f"建议用英文或拼音，如 my_phone"
        )
    if ":" in name:
        return "设备名不能包含冒号（:），会和地址解析冲突"
    return None

def _get_address(args, existing: dict, registered_map: dict) -> str | None:
    """
    循环获取有效地址。返回 None 表示用户取消。
    只处理地址：检测设备 → 选择 → 重复检查。
    名字校验失败不影响这里。
    """
    from core.device_config import (
        _normalize_address, _looks_like_ipv4, DeviceConfigError,
    )
    from core.device_discovery import detect_devices, DeviceDiscoveryError
    from core.config import get_config

    while True:
        # ---- 1. 获取地址字符串 ----
        address = args.adb
        if not address:
            print("\n正在检测设备...")
            try:
                online = detect_devices(get_config().adb_path)
            except DeviceDiscoveryError as e:
                print(f"检测失败: {e}")
                online = []

            if online:
                print("检测到以下设备:")
                for i, d in enumerate(online, 1):
                    tag = (f" (已注册为 \"{registered_map[d.serial]}\")"
                           if d.serial in registered_map else "")
                    print(f"  [{i}] {d.serial} ({d.kind}){tag}")
                print(f"  [0] 手动输入地址")
                print(f"  [q] 退出")

                choice = _ask("\n选择: ")
                if choice is None:
                    return None
                if choice.lower() == "q":
                    return None

                if choice == "0":
                    address = _ask("ADB 地址: ")
                    if address is None:
                        return None
                else:
                    try:
                        idx = int(choice) - 1
                        if idx < 0 or idx >= len(online):
                            print("  无效选择，请重新输入")
                            continue
                        address = online[idx].serial
                    except ValueError:
                        print("  无效选择，请重新输入")
                        continue
            else:
                print("未检测到在线设备")
                address = _ask("请手动输入 ADB 地址: ")
                if address is None:
                    return None

        if not address:
            print("错误: 地址不能为空")
            if args.adb:
                return None    # 非交互模式，参数无效，直接放弃
            continue

        # ---- 2. 归一化 ----
        address = address.strip()
        if _looks_like_ipv4(address):
            address = address + ":5555"

        # ---- 3. 重复地址检查 ----
        duplicate_name: str | None = None
        for n, d in existing.items():
            try:
                if _normalize_address(d.get("adb_address", "")) == address:
                    duplicate_name = n
                    break
            except DeviceConfigError:
                continue

        if duplicate_name:
            print(f"\n⚠️  地址 {address} 已注册为 \"{duplicate_name}\"")
            ans = _ask("仍要为此地址添加新别名？[y/N]: ", allow_empty=True)
            if ans is None:
                return None
            if ans.lower() not in ("y", "yes", "是"):
                if args.adb:
                    # 非交互模式，地址是用户明确给的，拒绝就放弃
                    return None
                print("已取消选择，重新选择地址\n")
                continue   # 只重新选地址

        return address


def _get_name(args) -> str | None:
    """
    循环获取有效名字。返回 None 表示用户取消。
    只处理名字：询问 → 校验。地址不变。
    """
    while True:
        name = args.name
        if not name:
            name = _ask("设备名称（-D 参数用）: ")
            if name is None:
                return None

        err = _validate_device_name(name)
        if err:
            print(f"  错误: {err}")
            if args.name:
                # 非交互模式，参数无效，直接放弃
                return None
            name = None
            continue   # 只重新问名字

        return name


def cmd_device_add(args):
    from core.device_config import (
        add_device, load_devices, _normalize_address, DeviceConfigError,
    )

    try:
        existing = load_devices()["devices"]
    except Exception:
        existing = {}

    def _addr_of(n: str) -> str:
        try:
            return _normalize_address(existing[n].get("adb_address", ""))
        except Exception:
            return "?"

    registered_map = {_addr_of(n): n for n in existing}

    # ---- 步骤 1：地址 ----
    address = _get_address(args, existing, registered_map)
    if address is None:
        print("已取消")
        return 130

    # ---- 步骤 2：名字 ----
    name = _get_name(args)
    if name is None:
        print("已取消")
        return 130

    # ---- 步骤 3：描述 ----
    description = args.desc or ""
    if not description and not args.adb:
        d = _ask("设备描述（可留空，直接回车跳过）: ", allow_empty=True)
        if d is None:
            print("已取消")
            return 130
        description = d

    # ---- 步骤 4：写入 ----
    try:
        add_device(
            name=name,
            adb_address=address,
            description=description,
        )
    except DeviceConfigError as e:
        print(f"错误: {e}")
        return 1

    print(f"\n✅ 已添加设备: {name} → {address}")
    if description:
        print(f"   描述: {description}")
    print(f"\n用法: python mdf.py -D {name} run <任务>")
    return 0

def cmd_device_remove(args):
    from core.device_config import remove_device, DeviceConfigError
    try:
        remove_device(args.name)
    except DeviceConfigError as e:
        print(f"错误: {e}")
        return 1
    print(f"已删除设备: {args.name}")
    return 0

def cmd_device_calibrate(args):
    from core.calibrate import calibrate_device, CalibrationError
    from core.device_config import get_active_device_name

    device_name = args.device or get_active_device_name()
    if not device_name:
        print("错误: 请用 -D 指定设备，或在 devices.yaml 中设置 default")
        return 1

    try:
        result = calibrate_device(
            device_name,
            dry_run=args.dry_run,
            interactive=True,
        )
    except CalibrationError as e:
        print(f"校准失败: {e}")
        return 1

    if result["changed"]:
        print(f"\n✅ 校准完成: safe_area = left={result['safe_left']}, right={result['safe_right']}")
    else:
        print("\n校准完成，无需更改。")
    return 0

# ============================================================
#  时间盒：一次启动 → 多次 body → 一次关闭
# ============================================================

def tc():
    from core import session_config
    return session_config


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

# ---------- session 子命令 ----------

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

# ---------- 定时任务 ----------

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


# ---------- 交易 ----------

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


def _add_body_repeat_arg(p):
    p.add_argument(
        "-r", "--repeat", type=int, default=None, metavar="次数",
        help="body 跑的次数，-1 或 0 = 不限；默认用档案里的配置"
    )



# ============================================================
#  参数定义
# ============================================================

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

    # ---- debug ----
    from cli.debug_cmd import register_subparser as register_debug_subparser
    register_debug_subparser(sub)

    # ---- list / show ----
    sub.add_parser("list", help="列出所有启用的任务").set_defaults(func=cmd_list)

    p_show = sub.add_parser("show", help="显示单个任务详情")
    p_show.add_argument("task", help="任务名")
    p_show.set_defaults(func=cmd_show)

    # ---- run ----
    p_run = sub.add_parser("run", help="执行任务")
    p_run.add_argument("task", nargs="*", help="任务名（可多个）")
    p_run.add_argument("--all", action="store_true", help="执行全部启用的任务")
    p_run.add_argument(
        "-r", "--repeat", type=int, default=1,
        help="重复次数，-1=无限循环，默认 1"
    )
    p_run.add_argument(
        "--interval", type=float, default=10.0,
        help="每次循环之间的等待秒数，默认 10"
    )
    p_run.set_defaults(func=cmd_run)

    # ---- device ----
    p_dev = sub.add_parser("device", help="设备管理")
    dev_sub = p_dev.add_subparsers(dest="device_cmd", required=True)

    dev_sub.add_parser("list", help="列出所有设备").set_defaults(func=cmd_device_list)

    p_dshow = dev_sub.add_parser("show", help="显示设备详情")
    p_dshow.add_argument("name", help="设备名")
    p_dshow.set_defaults(func=cmd_device_show)

    p_duse = dev_sub.add_parser("use", help="设置默认设备")
    p_duse.add_argument("name", help="设备名")
    p_duse.set_defaults(func=cmd_device_use)

    p_dadd = dev_sub.add_parser("add", help="添加新设备（交互式，或指定 --adb）")
    p_dadd.add_argument("name", nargs="?", default=None,
                        help="设备名（省略则交互式询问）")
    p_dadd.add_argument("--adb", default=None,
                        help="ADB 地址（省略则自动检测并交互式选择）")
    p_dadd.add_argument("--desc", default=None, help="设备描述（可选）")
    p_dadd.set_defaults(func=cmd_device_add)

    p_drm = dev_sub.add_parser("remove", help="删除设备")
    p_drm.add_argument("name", help="设备名")
    p_drm.set_defaults(func=cmd_device_remove)

    p_dcal = dev_sub.add_parser(
        "calibrate",
        help="校准设备左右安全边距（要求分辨率已调为 16:9）",
    )
    p_dcal.add_argument(
        "--dry-run", action="store_true",
        help="只计算建议值，不写回 devices.yaml",
    )
    p_dcal.set_defaults(func=cmd_device_calibrate)

    # ---- schedule ----
    p_sched = sub.add_parser("schedule", help="定时任务管理")
    sched_sub = p_sched.add_subparsers(dest="sched_cmd", required=True)
    sched_sub.add_parser("list").set_defaults(func=cmd_schedule_list)

    p_sr = sched_sub.add_parser("run", help="立即触发一次")
    p_sr.add_argument("name")
    p_sr.set_defaults(func=cmd_schedule_run)

    sched_sub.add_parser("daemon").set_defaults(func=cmd_schedule_daemon)

    # ---- trade ----
    p_trade = sub.add_parser("trade", help="交易相关")
    trade_sub = p_trade.add_subparsers(dest="trade_cmd", required=True)

    p_scan = trade_sub.add_parser("scan", help="扫描并购买商品")
    p_scan.add_argument("items", nargs="*", help="指定商品（留空则用配置）")
    p_scan.add_argument("--list", dest="list_name", help="使用预定义清单")
    p_scan.set_defaults(func=cmd_trade_scan)

    trade_sub.add_parser("log", help="查看购买记录").set_defaults(func=cmd_trade_log)

    # ---- session ----
    p_sess = sub.add_parser(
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

    return parser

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