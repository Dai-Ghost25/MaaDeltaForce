# Session 与调度

## 1. 概念

一个 Session 把一个完整流程拆成三段：

```text
startup（只跑一次） → body（循环 N 次 / 到时间上限） → shutdown（只跑一次）
```

典型例子：`启动游戏 → 切换到全面战场 → 蜂医挂机 × 3 → 关闭游戏`。

- `body_repeat`：body 跑几次；`-1` 或 `0` 表示不限（由时间约束决定何时停）。
- `repeat`：整个会话重复几轮；`-1` 或 `0` 表示不限。
- 老写法 `tasks: [...]`：整轮重复，兼容旧配置。

---

## 2. 档案配置（`config/session.yaml`）

```yaml
defaults:
  body_repeat: 1

sessiones:
  - name: 挂三局
    description: 启动一次，挂 3 局后关闭
    startup: [启动游戏, 切换到全面战场]
    body: [蜂医挂机]
    shutdown: [关闭游戏]
    body_repeat: 3

  - name: 夜间挂机
    startup: [启动游戏]
    body: [蜂医挂机]
    shutdown: [关闭游戏]
    body_repeat: -1
    active: "22:00~08:00"   # 允许运行的时间窗，支持跨午夜
    quiet: "08:00~22:00"    # 安静时段
```

> 顶层列表键兼容 `sessiones` 与 `boxes`，按现有文件保持一致即可。

常用字段：

| 字段 | 说明 |
| :--- | :--- |
| `startup / body / shutdown` | 三段任务列表 |
| `body_repeat` | body 次数；`-1` 或 `0` 不限 |
| `repeat` | 会话轮数；`-1` 或 `0` 不限 |
| `duration` | 总时长，如 `8h`、`1h30m` |
| `until` | 绝对截止时刻，如 `"07:30"` |
| `active` | 允许运行的时间窗，如 `"07:30~23:00"`，跨午夜 `"23:00~07:30"` |
| `quiet` | 安静时段，到点不再开始新 body |
| `wait_quiet` | 命中安静时段时是否等待到时段结束 |
| `skip_if_missed` | 未进入时间窗时跳过而非等待 |
| `force_cut` | 到点是否立即中断当前任务 |
| `interval` | body 之间间隔秒数 |
| `keep_open` | 结束时保持游戏运行，留给下一个会话 |
| `notify` | 覆盖任务通知设置：`none / simple / report` |
| `max_wait` | 等待时间窗打开的上限秒数 |
| `shutdown_after_interrupt` | Ctrl+C 后是否补一次 shutdown，默认 `true` |

### 时间约束判定

- 时间窗、安静时段、截止时间都在**每次开始新 body 之前**判定，避免把一次 body 切成两半。
- `force_cut: true` 时，任务执行过程中到点也会尝试中断当前任务；默认是跑完当前一次再退出。
- `active` 支持跨午夜；如果启动时已经错过本轮窗口且下一轮超过一个周期，会按 `missed` 处理，不无限干等。
- `--dry-run` 会打印最终生效的约束、预计结束时间以及当前是否会立即等待或结束。

---

## 3. 临时会话（不写 yaml）

```bash
python mdf.py session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 3
python mdf.py session run -S 启动游戏 -S 切换到全面战场 -B 蜂医挂机 -E 关闭游戏 -r 3
```

临时参数：

| 参数 | 说明 |
| :--- | :--- |
| `-S, --startup <任务>` | 启动阶段（只跑一次），可重复 |
| `-B, --body <任务>` | 循环阶段，可重复 |
| `-E, --shutdown <任务>` | 关闭阶段（只跑一次），可重复 |
| `-r, --repeat <次数>` | body 重复次数；`-1` 或 `0` 表示不限 |

规则：

- 每个参数只传一个任务名；多个任务重复传参数，**不支持逗号分隔**。
- 出现 `-S / -B / -E` 任一即视为临时会话，此时不能再传位置参数任务名。
- 临时会话的 `name` 取位置参数（如果有），否则为“临时会话”。
- `--dry-run` 只打印计划，不连接设备、不执行任务。

示例：

```bash
# 只试算
python mdf.py -D iQOO session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 3 --dry-run

# 实际运行
python mdf.py -D iQOO session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 3
```

---

## 4. 多账号 session

```bash
python mdf.py -D iQOO -q daily session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 3
```

规则：

- 每个账号完整跑一遍 `startup → body × r → shutdown`。
- 非最后一个账号跳过 `关闭游戏`；最后一个账号正常关闭。
- `-q` 时校验 `startup` 必须包含 `启动游戏`，缺失直接报错终止。
- `body_repeat=-1` 是无限循环，不会切到下一个账号；多账号需有限次数或时间上限。

详见 [accounts.md](accounts.md)。

---

## 5. `run` 与 `session` 的边界

- `run -r` 只允许单任务；多任务 + `-r` 报错并引导用 session。
- `run` 多任务按顺序各执行一次，不做启动/循环/关闭三段编排。
- `session` 承担所有“启动一次 → 循环 → 关闭一次”的场景。
- `run` 单任务已登录状态可直接跑，例如手动进主页后 `run 蜂医挂机 -r -1`。
- `run` 多账号必须任务列表含 `启动游戏`，否则切号不生效；多账号优先用 session。

---

## 6. `schedules.yaml`

目前保持旧格式，暂未统一到 session 引用。支持两种写法：

```yaml
- name: 每晚自动大战场
  enabled: false
  trigger:
    type: cron
    expr: "0 2 * * *"
  tasks: [启动游戏, 切换到全面战场, 蜂医挂机, 关闭游戏]

- name: 测试会话
  enabled: false
  trigger:
    type: interval
    seconds: 600
  startup: [启动游戏]
  body: [邮件检查]
  shutdown: [关闭游戏]
  body_repeat: 1
```

命令：

```bash
python mdf.py schedule list
python mdf.py schedule run 每晚自动大战场
python mdf.py schedule daemon
```

说明：

- `tasks` 写法为整轮重复（旧模式）。
- `startup / body / shutdown` 写法与 session 语义一致，但目前在 `schedules.yaml` 内联配置。
- 定时守护进程依赖 APScheduler，长时间运行前确认环境依赖已安装。
- `schedules.yaml` 后续可能增加 `session: <档案名>` 引用；当前以旧格式为准，不做强制迁移。

---

## 7. 常见问题

**Q: `-r -1` 跑多账号不切账号？**

`-1` 是无限，第一个账号永远不会结束。多账号用有限次数，或加 `duration` / `until` 时间上限。

**Q: 会话没有上限，会一直跑？**

`body_repeat`、`repeat`、`duration`、`until`、`active`、`quiet` 都没设置时会提示“没有上限”。加一个时间上限或次数。

**Q: 想启动一次、挂机无限？**

```bash
python mdf.py session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r -1
```

**Q: `--dry-run` 说会立即结束或等待？**

检查 `active` / `quiet` / `until` 是否落在当前时间之前，或 `body_repeat` / `repeat` 是否已耗尽。`--dry-run` 会打印具体原因和等待秒数。