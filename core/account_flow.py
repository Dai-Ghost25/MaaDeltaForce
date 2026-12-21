# core/account_flow.py
from __future__ import annotations

import logging

from core import formatter
from core.account_config import get_qq

logger = logging.getLogger(__name__)

# Pipeline 节点名，按实际修改
NODE_START_GAME = "启动游戏"
NODE_SELECT_QQ = "选择目标QQ账号"
ANCHOR_KEY = "打开游戏锚点"
LOGOUT_NODE = "退出当前账号"


def build_login_override(alias: str, *, force_switch: bool) -> dict:
    """
    生成启动游戏时的 pipeline_override。

    force_switch=True（指定了 -q）：
      注入 anchor，使到达主页后触发「退出当前账号」，再登录目标账号。
    force_switch=False（未指定 -q，使用 default_account）：
      只注入目标 QQ，不注入 anchor；已在主页则直接 Done，不退出。
    """
    qq = get_qq(alias)
    override: dict = {
        NODE_SELECT_QQ: {"expected": qq},
    }
    if force_switch:
        override[NODE_START_GAME] = {
            "anchor": {ANCHOR_KEY: LOGOUT_NODE}
        }
    return override


def notify_login_failure(runner, alias: str, qq: str):
    title = f"登录失败 - {alias}\nQQ:{qq}"
    content = formatter.simple(
        title,
        f"- **账号**: {alias}\n- **QQ**: {qq}\n- **结果**: 启动/登录失败（已跳过）",
    )
    try:
        runner.notifier.send(title, content)
    except Exception as e:
        logger.warning(f"[账号] 发送登录失败通知异常: {e}")