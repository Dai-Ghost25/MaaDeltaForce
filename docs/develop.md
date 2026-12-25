# 开发指南

## 1. 项目结构

```text
mdf.py                       # 程序入口
cli/
├── main.py                  # 全局参数、注册子命令、日志初始化、分发
├── common.py                # setup_logging、_apply_maa_log_level、_parse_vd_res、_ask 等
└── commands/
    ├── task_cmd.py          # list / show / run
    ├── device_cmd.py        # device list/show/use/add/remove/calibrate
    ├── session_cmd.py       # session list/show/run + 临时会话 + 多账号循环
    ├── schedule_cmd.py      # schedule list/run/daemon
    ├── trade_cmd.py         # trade scan/log
    └── debug_cmd.py         # debug show/run/dump
core/
├── config.py                # 路径常量、settings、TASKS、get_config
├── device_config.py         # devices.yaml 读写与解析
├── device_discovery.py      # adb 设备发现
├── coords.py                # 坐标变换（safe_area / _adapt / _anchor）
├── task_runner.py           # TaskRunner：控制器/资源/任务执行/通知/账号上下文
├── account_config.py        # accounts.yaml 解析、别名/列表/QQ 解析
├── account_flow.py          # 登录 override 构造、登录失败通知
├── calibrate.py             # device calibrate 逻辑
├── node_debug.py            # debug show/run/dump 逻辑与绘图
├── session.py               # Session 模型、时间约束、run_session
├── session_config.py        # session.yaml 读取/合并/校验
├── scheduler.py             # schedules.yaml + APScheduler
├── notify.py                # 钉钉通知
├── formatter.py             # 通知格式
├── trade_flow.py            # 交易行流程
└── purchase_log.py          # 购买记录
assets/resource/
├── pipeline/                # Pipeline JSON
├── image/                   # 模板图片
└── model/ocr/               # OCR 模型
config/
├── settings.txt             # 全局设置
├── devices.yaml             # 设备配置（含 safe_area）
├── accounts.yaml            # 账号配置
├── session.yaml             # 会话档案
├── schedules.yaml           # 定时任务
├── trade_config.yaml        # 交易配置
├── maa_option.json          # Maa 选项
└── calibration_anchors.yaml # 校准锚点
debug/
├── on_error/                # 识别失败截图
├── test_node/               # debug run --draw 输出
└── templates/               # 模板缩放缓存
logs/
└── runtime.log
```

> `config/coords/` 目录已废弃，不再使用 `coords_<device>.yaml`；设备相关配置统一写在 `devices.yaml`。

---

## 2. 分层职责

### CLI 层

- `mdf.py` 只调用 `cli.main.main()`。
- `cli/main.py` 负责：
  - 定义全局参数：`-v`、`--log-level`、`--log-file`、`--maa-log-level`、`-D`、`-q`、`--vd`、`--vd-res`、`--vd-app`
  - 调用各 `cli.commands.*_cmd.register_subparser(sub)` 注册子命令
  - 初始化日志、设置 `MDF_DEVICE`、分发 `args.func(args)`
- `cli/commands/*_cmd.py` 负责具体子命令的参数定义与业务入口，每个模块暴露 `register_subparser(subparsers)`。

### Core 层

- `config.py`：路径常量、settings 读取、任务清单 `TASKS`、`get_config()`。
- `device_config.py` / `device_discovery.py`：设备配置与 adb 设备发现。
- `coords.py`：运行前把 Pipeline 的 1280×720 基准坐标转换为当前设备图像空间坐标；处理 `_adapt` / `_anchor` / `_safe` / `safe_area` / 模板缩放。
- `task_runner.py`：初始化 Maa 控制器、资源、Tasker；执行任务；事件捕获；通知；账号上下文与登录 override。
- `account_config.py` / `account_flow.py`：多账号配置解析、登录 override 构造。
- `session.py` / `session_config.py`：时间盒模型、时间约束、会话执行、session.yaml 解析。
- `calibrate.py` / `node_debug.py`：校准与节点调试工具。

### 资源与配置

- `assets/resource/pipeline/*.json`：Pipeline 永远按 1280×720 书写。
- `assets/resource/image/`：模板图；非 1280 图像空间会缓存缩放到 `debug/templates/`。
- `config/`：用户私有配置，不要提交真实账号/设备信息。

---

## 3. CLI 拆分约定

- 子命令模块只 import `cli.common` 和 `core.*`，**不要反向 import `cli.main`**，避免循环导入。
- 通用辅助放在 `cli/common.py`：
  - `setup_logging`
  - `_apply_maa_log_level`
  - `_parse_vd_res`
  - `_ask`
- 各子命令特有的函数放在对应 `*_cmd.py`，不要放 `common.py`。
- `-r / --repeat` 在 `run` 和 `session` 中语义不同：
  - `run`：单任务重复次数
  - `session`：body 重复次数，使用 `_add_body_repeat_arg`
- 全局参数统一在 `cli/main.py` 定义；子命令只读取 `args.device` / `args.account`。

---

## 4. 添加新任务

1. 在 `assets/resource/pipeline/` 下创建或编辑 JSON，节点按 1280×720 书写。
2. 在 `core/config.py::TASKS` 注册：

```python
"新任务": {
    "label": "显示名",
    "description": "描述",
    "entry": "Pipeline 入口节点名",
    "enabled": True,
    "notify": "none",       # none / simple / report
    "watch_nodes": {...},   # 可选，用于通知捕获
},
```

3. 需要安全边距偏移的节点标 `_adapt`（见 [adapt.md](adapt.md)）。
4. 测试：

```bash
python mdf.py -D <device> debug show <节点名>
python mdf.py -D <device> debug run <节点名> --draw
python mdf.py -D <device> run 新任务 -r 1
```

5. 如果是登录/账号相关任务，注意节点名与锚点约定（见 [accounts.md](accounts.md)）。

---

## 5. 添加新设备

```bash
python mdf.py device add <名称> --adb <地址> --desc "描述"
```

然后编辑 `config/devices.yaml`，补 `safe_area`：

```yaml
<名称>:
  adb_address: "192.168.1.100:5555"
  description: "描述"
  safe_area: {left: 0, right: 0}
```

无边距 16:9 设备留 `{0, 0}`；有挖孔/安全边距的设备在烽火地带主页运行：

```bash
python mdf.py -D <名称> device calibrate --dry-run
python mdf.py -D <名称> device calibrate
```

校准会读取 `config/calibration_anchors.yaml`（默认“仓库”“设置”两个锚点），反推左右边距并写回 `devices.yaml`。

建议：
- 校准前把设备分辨率调到 16:9（1920×1080 / 2560×1440），使图像空间宽度为 1280。
- 同一设备 16:9 下不同分辨率通常可复用同一 `safe_area`；非 16:9 或改 density 需重新校准。
- 不确定分辨率时用 `debug show` 查看 `img_w` 和 `sx`。

---

## 6. 调试与测试流程

### 静态验证（不连设备）

```bash
python mdf.py -D <device> debug show <节点名>
python mdf.py -D <device> session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 3 --dry-run
```

`debug show` 会打印设备参数、原始字段、解析后的 adapt 和转换后的坐标。

### 实机单节点验证

```bash
python mdf.py -D <device> debug run <节点名> --draw
```

- 默认把 `action` 覆盖为 `DoNothing`，清空 `next`，只识别不点击。
- `--action` 保留原 action。
- `--draw` 保存图到 `debug/test_node/test_node_<设备>_<节点>_<时间戳>.png`：
  - 原始坐标：虚线
  - 转换后坐标：实线
  - 识别结果：绿色框
- `all_of / any_of` 子节点用 `--parent` + `--index`。

### 导出给 MaaDebugger

```bash
python mdf.py -D <device> debug dump <节点1> <节点2>
# 输出 debug/debug_pipeline_<device>.json
```

### 整体回归

```bash
python mdf.py -D <device> run 邮件检查 -r 1
python mdf.py -D <device> -q <账号> run 启动游戏 -r 1
python mdf.py -D <device> -q <账号> session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 1
```

---

## 7. 提交代码前检查

```bash
# 1. 静态编译
python -m compileall cli core

# 2. 核心任务回归
python mdf.py -D <device> run 邮件检查 -r 1

# 3. 清理缓存
find . -name __pycache__ -type d -exec rm -rf {} +

# 4. 确认 deps 未被追踪
git ls-files deps/       # 应无输出

# 5. 检查未提交的调试代码
git diff
```

不要提交：
- `config/settings.txt`、`config/accounts.yaml` 中的真实密钥/QQ 号（按仓库约定处理）
- `logs/`、`debug/` 下的运行产物
- `deps/` 二进制

---

## 8. 常见问题

### `ModuleNotFoundError: No module named 'maa'`

venv 没装 `MaaFw`，或者 nohup 启动用了系统 python。

```bash
.venv/bin/python -c "import maa; print('OK')"
nohup .venv/bin/python mdf.py ... &
```

### `ModuleNotFoundError: No module named 'PIL'`

```bash
.venv/bin/python -m pip install Pillow
```

### `deps/` 目录被删

`deps/` 是平台相关二进制，已在 `.gitignore`。跑 `python init.py` 重新下载。

### 识别不到 UI 元素

1. 看 `debug/on_error/` 截图确认当前画面
2. 用 `debug run <节点> --draw` 看原始/转换后 ROI 是否框到目标
3. 检查 `_adapt` 是否标对（x/y 方向、`none` 豁免）
4. 检查 `_pad` / `base_tolerance` 是否过大框进相邻元素
5. 有边距设备确认 `devices.yaml` 的 `safe_area` 来自 `device calibrate`

### 钉钉通知只有标题没有内容

钉钉 `title` 是通知栏预览（支持 `\n` 两行），正文 `text` 才是完整内容。检查 `_format_headline` 是否有输出（`watch_nodes` 里 `headline: True` 的条目）。

### 切换账号没生效

1. `-q` 指定的任务 / session 是否包含 `启动游戏`（session 必须在 startup）
2. 登录流程是否经过 `登录授权完成` 清空锚点
3. 用 `debug show/run` 检查 `识别改枪台为主页`、`选择目标QQ账号`
4. 检查 `QQ登录` 的 next 中 `切换账号` 是否排在 `QQ点击同意` 之前

### Ctrl+C 无法停止任务

检查 `TaskRunner` 是否保留 `stop()` 并在 `run_task` / `run_entry` 捕获 `KeyboardInterrupt` 后调用 `tasker.post_stop()`；`cmd_run` / `_session_loop` 捕获后应调用 `runner.stop()`。

### `[Anchor]打开游戏锚点` 报 `node not exist`

未指定 `-q` 时也经过了 `识别改枪台为主页`，但基础 JSON 没有初始化空锚点。确认 `启动游戏` 或相关节点默认写了：

```jsonc
"anchor": { "打开游戏锚点": "" }
```

指定 `-q` 时由 `account_flow.build_login_override` 覆盖成 `"退出当前账号"`。

---

## 9. 后续拆分计划

当前已完成 CLI 拆分（`cli/main.py` → `cli/commands/*`）。后续计划：

1. 拆分 `core/task_runner.py`：
   - `core/runner/events.py`：TaskerSink、ContextSink
   - `core/runner/watch_format.py`：watch_nodes 解析与通知格式化
   - `task_runner.py` 保留 TaskRunner 主体与 `get_runner`
2. 拆分 `core/config.py`（可选）：
   - `core/tasks.py`：`TASKS` 清单
   - `core/maa_init.py`：`_init_maa_option`
   - `config.py` 保留路径常量、settings 解析、`Config`、`get_config`
3. `core/session.py` / `core/session_config.py` 可包化为 `core/session/`，但两者职责不同（运行模型 vs yaml 配置），**不合并成单文件**。
4. `node_debug.py` 的绘图部分可拆到 `core/debug_paint.py`（低优先级）。

拆分原则：
- 一次只拆一块，拆完立即跑静态编译和实机回归。
- 不改变对外 CLI 行为和配置格式。
- 保持旧 import 兼容或同步更新所有引用。