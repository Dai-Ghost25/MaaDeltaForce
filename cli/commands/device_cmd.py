
# from cli.common import _ask 

# ============================================================
#  设备管理
# ============================================================

def register_subparser(subparsers):
    p_dev = subparsers.add_parser("device", help="设备管理")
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

