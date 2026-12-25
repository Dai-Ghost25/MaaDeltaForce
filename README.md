# MaaDeltaForce (MDF)

基于 [MaaFramework](github.com/MaaXYZ/MaaFramework) 的三角洲行动自动化辅助工具。

纯 Python 上层驱动，多设备并发，跨分辨率自适应，支持多账号、时间盒调度、钉钉通知。

---

## 核心特性

- **多设备并发**：同一台机器控制多台 Android 设备，各设备独立运行
- **跨分辨率自适应**：Pipeline 永远按 1280×720 书写，Python 层处理宽高比与安全边距
- **安全边距自适应**：通过 `safe_area` + `_adapt` 统一处理挖孔/刘海设备
- **多账号支持**：`accounts.yaml` 管理账号别名与列表，`-q` 指定账号，支持多账号顺序执行
- **时间盒会话**：一次启动 → 多次 body → 一次关闭；支持档案、临时参数、时间约束
- **钉钉异步通知**：任务结果推送到手机，通知携带账号与 QQ 号
- **调试工具**：`debug` 单节点实机验证、`device calibrate` 边距校准
- **虚拟屏挂机（实验性）**：通过 scrcpy 虚拟屏在后台挂机（见分支说明）

---

## 功能列表

| 任务           | 说明                            | 状态   |
| :------------- | :------------------------------ | :----- |
| 启动游戏       | 拉起游戏并进入主界面            | 已完成 |
| 关闭游戏       | 关闭游戏，释放资源              | 已完成 |
| 邮件检查       | 检查补偿邮件，捕获过期时间      | 已完成 |
| 一键收菜       | 特勤处自动收取与建造            | 已完成 |
| 蜂医挂机       | 全面战场自动挂机                | 已完成 |
| 切换到全面战场 | 从烽火地带切到全面战场          | 已完成 |
| 切换到烽火地带 | 从全面战场切回烽火地带          | 已完成 |
| 交易行         | 自动购买物品（含 OCR 价格识别） | 开发中 |
| 卡邮件         | 通过大退将装备卡在邮件中        | 已完成 |

---

## 环境要求

| 项目         | 要求                                      |
| :----------- | :---------------------------------------- |
| Python       | 3.10 或更高                               |
| 操作系统     | Windows / Linux / macOS（部署推荐 Linux） |
| Android 设备 | Android 7.0+，开启 ADB 无线调试           |
| 网络         | 设备与开发机同一局域网                    |

---

## 快速开始

### 1. 克隆项目

```bash
git clone github.com/Dai-Ghost25/MaaDeltaForce.git
cd MaaDeltaForce
```

### 2. 运行初始化脚本

```bash
python init.py
```

初始化脚本会检查并引导完成：

1. Python 版本（推荐 3.10+）

2. 虚拟环境（Linux/macOS 建议创建 .venv）

3. Python 依赖（pip install -r requirements.txt）

4. MaaFramework 二进制（自动下载到 deps/）

5. 资源文件（OCR 模型、Pipeline、配置目录）

每一步都可跳过（第一选项为「跳过」）。

### 3. 配置设备

编辑 `config/devices.yaml`：

```yaml
default: my_phone
devices:
  my_phone:
    adb_address: "192.168.1.100:5555"
    description: "我的手机"
    safe_area: {left: 0, right: 0}   # 16:9 无边距设备留 0，有挖孔设备按校准结果填
```

先确保设备已连接：

```bash
adb connect 192.168.1.100:5555
adb devices
```

有挖孔/安全边距的设备，可在烽火地带主页运行校准：

```bash
python mdf.py -D my_phone device calibrate --dry-run   # 只计算
python mdf.py -D my_phone device calibrate             # 确认后写回
```

### 4. 配置账号（可选）

编辑 `config/accounts.yaml`：

```yaml
accounts:
  main:
    qq: "123456789"
    description: "大号，主用"
  alt:
    qq: "987654321"
    description: "小号"

lists:
  daily: [main, alt]
```

编辑 `config/settings.txt`，设置默认账号与登录重试：

```ini
default_account = main
login_max_attempts = 2
login_retry_delay = 5
```

不需要多账号时可以跳过，直接用当前已登录账号。

### 5. 配置钉钉通知（可选）

编辑 `config/settings.txt`：

```ini
dingtalk_webhook = oapi.dingtalk.com/robot/send?access_token=xxx
dingtalk_secret = SECxxx
adb_path = adb
```

留空则跳过通知，不影响任务执行。

### 6. 运行任务

**列出所有任务**

```bash
python mdf.py list
```

**单任务跑一次**

```bash
python mdf.py -D my_phone run 邮件检查 -r 1
```

**单任务无限循环（仅单任务可用 -r）**

```bash
python mdf.py -D my_phone run 蜂医挂机 -r -1
```

**指定账号**

```bash
python mdf.py -D my_phone -q main run 邮件检查 -r 1
```

**多账号 session：每个账号完整跑一遍（有限次数）**

```bash
python mdf.py -D my_phone -q daily session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 3
```

**详细日志（全局参数写在子命令前）**

```bash
python mdf.py -v -D my_phone run 蜂医挂机
```

**注意**：`-r -1` 是无限循环，多账号场景不会切到下一个账号；多账号请使用有限次数或时间上限。

## CLI 概览

### 全局选项（必须写在子命令之前）：

```text
-D, --device <名称>       设备别名 / IP:端口 / USB 序列号
-q, --account <账号/列表>  accounts.yaml 的账号别名、列表别名或 QQ 号（不是 quiet）
-v, --verbose             开启 DEBUG 日志（可叠加）
--log-level <级别>         控制台日志等级（debug/info/warning/error/off）
--log-file <路径>          完整日志写入路径（默认 logs/runtime.log）
--maa-log-level <0-4>     Maa C++ 日志等级
--vd                       使用虚拟屏（需配合 -D 指定物理设备）
--vd-res / --vd-app        虚拟屏分辨率和启动应用
```

### 子命令：

| 子命令          | 用途                                           | 详见                                       |
| --------------- | ---------------------------------------------- | ------------------------------------------ |
| `list` / `show` | 列出 / 查看任务                                | [docs/cli.md](docs/cli.md)         |
| `run`           | 执行任务（`-r` 仅单任务可用；多任务不带 `-r`） | [docs/cli.md](docs/cli.md)         |
| `device`        | 设备管理、`calibrate` 边距校准                 | [docs/cli.md](docs/cli.md)         |
| `session`       | 时间盒会话（档案 / 临时参数 `-S/-B/-E`）       | [docs/session.md](docs/session.md) |
| `schedule`      | 定时任务                                       | [docs/session.md](docs/session.md) |
| `trade`         | 交易行                                         | [docs/cli.md](docs/cli.md)         |
| `debug`         | 单节点实机验证、坐标导出                       | [docs/cli.md](docs/cli.md)         |

### 关键规则

- `-r / --repeat` 只能用于单任务；多任务带 -r 会报错并引导使用 `session`。
- `-q / --account` 只接受单个账号别名或列表别名，不支持逗号分隔。

- `-q` 的账号切换依赖 启动游戏 里的登录锚点：

- `session` 使用 `-q` 时，`startup` 必须包含 启动游戏，否则报错终止；

- `run` 多账号时，任务列表必须包含 启动游戏，否则切号不生效；多账号建议用 `session`。

- `session` 临时参数 `-S / -B / -E` 可重复，每个参数只传一个任务名；出现任一即视为临时会话，不能再传位置参数任务名。

- 不指定 `-q`：已登录直接用当前账号；未登录时用 `settings.default_account` 登录。

- 指定 `-q`：无条件切到目标账号（游戏主页不显示 QQ，无法判断当前是否目标）。


## 后台运行（Linux）

```bash
# 方式 1：nohup（多账号注意用有限次数，不要用 -r -1）
nohup .venv/bin/python mdf.py -D my_phone -q daily \
    session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 3 \
    > mdf_run.log 2>&1 &
echo $! > mdf.pid
kill $(cat mdf.pid)

# 方式 2：tmux（推荐，可交互）
tmux new -s mdf
python mdf.py -D my_phone -q daily session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 3
# Ctrl+B 然后按 D 分离；Ctrl+C 可停止当前任务
tmux attach -t mdf
```

推荐 tmux：可随时重连查看日志，也可中途 `Ctrl+C` 停止。`Ctrl+C` 会调用 `tasker.post_stop()` 停止当前任务，而不是只打印提示。

#### 日志与调试

```text
logs/runtime.log      # Python 层完整 DEBUG 日志
debug/maafw.log       # MaaFramework C++ 日志
debug/on_error/       # 识别失败时的截图
debug/test_node/      # debug run --draw 输出的调试图
```

反馈问题时，打包 `debug/` 和 `logs/runtime.log` 即可。

常用调试命令：

```bash
# 静态查看节点原始 / adapt / 转换后坐标
python mdf.py -D my_phone debug show 识别烟雾后扎针2

# 实机跑单节点，画框保存截图
python mdf.py -D my_phone debug run 识别烟雾后扎针2 --draw

# 导出已转换坐标的 pipeline，供 MaaDebugger 使用
python mdf.py -D my_phone debug dump 识别烟雾后扎针2
```

## 文档索引

- [docs/cli.md](docs/cli.md) — 命令参考（含 `debug` / `calibrate` / `run` 语义）
- [docs/adapt.md](docs/adapt.md) — 跨分辨率自适应、`safe_area`、`_adapt` 字段
- [docs/accounts.md](docs/accounts.md) — 多账号配置、登录流程锚点、`session` 集成
- [docs/session.md](docs/session.md) — Session 概念、临时参数、时间约束、`schedules`
- [docs/develop.md](docs/develop.md) — 项目结构、CLI 拆分、添加任务/设备、常见问题
- [docs/virtual-display.md](docs/virtual-display.md) — 虚拟屏挂机（实验性）与已知限制

## 许可证

本项目仅供学习交流，请勿用于商业用途。
使用本项目造成的任何后果由使用者自行承担。

## 致谢

[MaaFramework](github.com/MaaXYZ/MaaFramework)— 底层自动化框架

[scrcpy](github.com/Genymobile/scrcpy) — 虚拟屏方案依赖

[DeepSeek](www.deepseek.com/) — AI 智能体