# core/account_config.py
from __future__ import annotations

import yaml

from core.config import CONFIG_DIR

ACCOUNTS_FILE = CONFIG_DIR / "accounts.yaml"


class AccountConfigError(Exception):
    pass


def _load_raw() -> dict:
    if not ACCOUNTS_FILE.is_file():
        return {"accounts": {}, "lists": {}}

    try:
        with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
    except Exception as e:
        raise AccountConfigError(f"解析 {ACCOUNTS_FILE} 失败: {e}")

    accounts = cfg.get("accounts") or {}
    lists = cfg.get("lists") or {}

    if not isinstance(accounts, dict):
        raise AccountConfigError("accounts.yaml 的 accounts 必须是映射")
    if not isinstance(lists, dict):
        raise AccountConfigError("accounts.yaml 的 lists 必须是映射")

    overlap = set(accounts) & set(lists)
    if overlap:
        raise AccountConfigError(
            f"accounts 与 lists 别名冲突: {', '.join(sorted(overlap))}"
        )

    for alias, info in accounts.items():
        if not isinstance(info, dict):
            raise AccountConfigError(f"账号 {alias} 配置必须是对象")
        qq = str(info.get("qq", "")).strip()
        if not qq:
            raise AccountConfigError(f"账号 {alias} 缺少 qq")

    for lname, members in lists.items():
        if not isinstance(members, list):
            raise AccountConfigError(f"列表 {lname} 必须是数组")
        for m in members:
            if m not in accounts:
                raise AccountConfigError(f"列表 {lname} 引用了不存在的账号: {m}")

    return {"accounts": accounts, "lists": lists}


def load_accounts() -> dict:
    return _load_raw()


def _find_alias_by_qq(qq: str) -> str | None:
    cfg = load_accounts()
    for alias, info in cfg["accounts"].items():
        if str(info.get("qq", "")).strip() == qq:
            return alias
    return None


def resolve_accounts(arg: str | None) -> tuple[list[str], bool]:
    """
    解析 -q/--account。
    返回 (alias 列表, 是否显式指定)。
    优先级：列表别名 > 账号别名 > QQ 号反查。
    """
    if not arg:
        return [], False

    cfg = load_accounts()
    arg = arg.strip()

    if arg in cfg["lists"]:
        return list(cfg["lists"][arg]), True

    if arg in cfg["accounts"]:
        return [arg], True

    alias = _find_alias_by_qq(arg)
    if alias:
        return [alias], True

    raise AccountConfigError(
        f"未知账号/列表/QQ: {arg}。"
        f"可用账号: {', '.join(cfg['accounts'].keys()) or '（无）'}；"
        f"可用列表: {', '.join(cfg['lists'].keys()) or '（无）'}"
    )


def get_account(alias: str) -> dict:
    cfg = load_accounts()
    if alias not in cfg["accounts"]:
        raise AccountConfigError(f"未知账号: {alias}")
    return cfg["accounts"][alias]


def get_qq(alias: str) -> str:
    return str(get_account(alias).get("qq", "")).strip()