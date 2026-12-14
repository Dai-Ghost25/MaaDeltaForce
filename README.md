# MaaDeltaForce (MDF)

基于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 的三角洲行动自动化辅助工具。

纯 Python 上层驱动，多设备并发，跨分辨率自适应，支持时间盒调度与钉钉通知。

---

## 核心特性

- **多设备并发**：同一台机器控制多台 Android 设备，各设备独立运行
- **跨分辨率自适应**：一套 Pipeline JSON，自动适配 16:9 / 16:10 / 3:2 等不同宽高比
- **时间盒调度**（实验性）：APScheduler 支持 cron / interval / 时间窗 / 安静时段
- **钉钉异步通知**：任务结果推送到手机，通知栏两行摘要 + 应用内完整详情
- **虚拟屏挂机**（实验性）：通过 scrcpy 虚拟屏在后台挂机，主屏可自由使用
- **纯 Python 驱动**：摒弃 MaaFramework 的 Agent 模式，所有逻辑集中在 Python 层

---

## 功能列表

| 任务           | 说明                            | 状态   |
| :------------- | :------------------------------ | :----- |
| 邮件检查       | 检查补偿邮件，捕获过期时间      | 已完成 |
| 一键收菜       | 特勤处自动收取与建造            | 已完成 |
| 蜂医挂机       | 全面战场自动挂机                | 已完成 |
| 切换到全面战场 | 从烽火地带切到全面战场          | 已完成 |
| 切换到烽火地带 | 从全面战场切回烽火地带          | 已完成 |
| 交易行         | 自动购买物品（含 OCR 价格识别） | 开发中 |
| 启动游戏       | 拉起游戏并进入主界面            | 已完成 |
| 关闭游戏       | 关闭游戏，释放资源              | 已完成 |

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
git clone https://github.com/Dai-Ghost25/MaaDeltaForce.git
cd MaaDeltaForce
```

### 2. 运行初始化脚本

```bash
python init.py
```

初始化脚本会检查并引导你完成：

1. Python 版本（推荐 3.10+）
2. 虚拟环境（Linux/macOS 建议创建 `.venv`）
3. Python 依赖（`pip install -r requirements.txt`）
4. MaaFramework 二进制（通过 GitHub API 自动下载对应平台版本到 `deps/`）
5. 资源文件（OCR 模型、Pipeline、配置目录）

每一步都可跳过（第一选项为「跳过」），已配好环境的用户可以连续回车跳过。

### 3. 配置设备

编辑 `config/devices.yaml`：

```yaml
devices:
  my_phone:
    adb_address: "192.168.1.100:5555"
    description: "我的手机"
    profile: pad_16_9          # 对应 config/coords/coords_pad_16_9.yaml
```

先确保设备已连接：

```bash
adb connect 192.168.1.100:5555
adb devices
```

### 4. 配置钉钉通知（可选）

编辑 `config/settings.txt`：

```ini
dingtalk_webhook = https://oapi.dingtalk.com/robot/send?access_token=xxx
dingtalk_secret = SECxxx
adb_path = adb
```

不需要通知可以跳过。`settings.txt` 里 webhook 是必填项，填个假地址也行（不会影响任务执行）。

### 5. 运行任务

```bash
# 列出所有任务
python mdf.py list

# 跑一次
python mdf.py -D my_phone run 邮件检查 -r 1

# 无限循环
python mdf.py -D my_phone run 蜂医挂机 -r -1

# 详细日志
python mdf.py -D my_phone run 蜂医挂机 -v
```

---

## 使用说明

### CLI 结构

```
mdf.py [全局选项] <子命令> [子命令选项]

全局选项:
  -D, --device <名称>     指定设备（覆盖 devices.yaml 的 default）
  -v, --verbose           开启 DEBUG 日志
  --log-level <级别>      控制台日志等级（debug/info/warning/error/off）
  --log-file <路径>       完整日志写入路径（默认 logs/runtime.log）
  --maa-log-level <0-4>   Maa C++ 日志等级

子命令:
  list                    列出任务
  run                     执行任务
  device                  设备管理（list / show / use / add / remove）
  schedule                定时任务（list / run / daemon）
  session                 时间盒（list / show / run）
  trade                   交易行（scan / log）
```

### 常用示例

```bash
# 查看任务详情
python mdf.py show 蜂医挂机

# 查看设备列表
python mdf.py device list

# 切换默认设备
python mdf.py device use my_phone

# 运行时间盒
python mdf.py session run 夜间挂机 --dry-run    # 只试算
python mdf.py session run 夜间挂机              # 实际运行

# 启动定时守护进程
python mdf.py schedule daemon
```

### 后台运行（Linux）

```bash
# 方式 1：nohup（简单）
nohup .venv/bin/python mdf.py -D my_phone run 蜂医挂机 -r -1 \
    > mdf_run.log 2>&1 &
echo $! > mdf.pid
kill $(cat mdf.pid)                              # 停止

# 方式 2：tmux（推荐，可交互）
tmux new -s mdf
python mdf.py -D my_phone run 蜂医挂机 -r -1
# Ctrl+B 然后按 D 分离会话
tmux attach -t mdf                               # 重新连接
```

推荐用 tmux——可随时重连查看日志，也可中途 Ctrl+C 停止。

### 查看日志

```
logs/runtime.log      # Python 层完整 DEBUG 日志（由 --log-file 控制）
debug/maafw.log       # MaaFramework C++ 日志（由 --maa-log-level 控制）
debug/on_error/       # 识别失败时的截图
```

反馈问题时，打包 `debug/` 和 `logs/runtime.log` 即可。

---

## 跨分辨率自适应

MDF 的核心设计：**Pipeline JSON 永远按 1280×720 书写**，设备实测差异由 Python 层处理。

### 原理

MaaFramework 把设备截图按「短边对齐 720」缩放：

| 设备  | 原始分辨率 | 图像空间 |
| :---- | :--------- | :------- |
| 16:9  | 2560×1440  | 1280×720 |
| 16:10 | 2560×1600  | 1152×720 |
| 3:2   | 2400×1600  | 1080×720 |

同一 UI 元素在不同图像空间里的 y 坐标不同，需要按锚定规则换算：

| 锚定     | 用途           | y 公式                       |
| :------- | :------------- | :--------------------------- |
| `none`   | 全屏背景       | y 不变                       |
| `top`    | 顶栏、返回按钮 | y × sx                       |
| `bottom` | 底栏、HUD      | 720 - (720-y) × sx           |
| `center` | 居中弹窗       | 360 + (y+h/2-360) × sx - h/2 |

其中 `sx = 图像宽度 / 1280`。

### 配置

每个设备一份 `config/coords/coords_<device>.yaml`：

```yaml
profile: pad_16_9
resolution: [2560, 1440]
game_rect: [0, 0, 2560, 1440]    # 游戏画面在屏幕上的矩形
margin: {left: 0, right: 0}      # 左右安全区
base_tolerance: 5                 # ROI 扩展容差
```

### 节点标注

Pipeline JSON 里给节点加字段：

```json
{
    "点击历史战绩": {
        "recognition": "OCR",
        "expected": "历史战绩",
        "roi": [22, 190, 75, 29],
        "_anchor": "top",
        "action": "Click"
    }
}
```

- `_anchor`：none / top / bottom / center
- `_align`：left / right / none（左右边距修正）
- `_pad`：覆盖节点级 `base_tolerance`

### 调试工具

```bash
# 换算 box（1080 空间 → 1280 基准）
python tools/box_to_roi.py "[20, 163, 59, 19]" 3:2

# 打印某设备的 override 值
python tools/show_overrides.py S9 邮件

# 诊断锚定
python tools/audit_anchor.py
```

---

## 虚拟屏挂机（实验性）

> 该功能在 `feature/virtual-display` 分支，尚未合并到 main。

### 目标

通过 scrcpy 创建虚拟屏，让 Maa 控制虚拟屏，主屏可自由使用。

### 使用

```bash
# 1. 启动虚拟屏 + 自动同步 ID
python tools/vd_launch.py \
    --serial 192.168.1.169:5555 \
    --device vivoPad_vd \
    --app com.android.settings

# 2. 运行任务
python mdf.py -D vivoPad_vd run <任务名>
```

### 已知限制

| 限制             | 说明                                         |
| :--------------- | :------------------------------------------- |
| 三角洲行动不支持 | 虚拟屏上运行 2 分钟后手机和游戏一起卡死      |
| 性能较慢         | AdbShell 级（50-100ms/操作），不如 MaaTouch  |
| 需定期重启       | scrcpy 长时间运行会卡死，重启后需重新同步 ID |

适用场景：轻量应用挂机（明日方舟、设置等），主屏同时可用。

---

## 常见问题

### Q: `ModuleNotFoundError: No module named 'maa'`

venv 没装 `MaaFw`，或者 nohup 启动时用了系统 python。

```bash
# 确认 venv 里的 python
.venv/bin/python -c "import maa; print('OK')"

# 启动时用绝对路径
nohup .venv/bin/python mdf.py ... &
```

### Q: `ModuleNotFoundError: No module named 'PIL'`

venv 缺 Pillow：

```bash
.venv/bin/python -m pip install Pillow
```

### Q: `deps/` 目录被 git 删了怎么办？

`deps/` 是平台相关二进制，已在 `.gitignore` 中。跑 `python init.py` 重新下载。

### Q: 识别不到 UI 元素

1. 看 `debug/on_error/` 里的截图，确认当前画面
2. 用 MaaDebugger 全屏 OCR 拿到目标真实 box
3. 检查 ROI 的 `_anchor` 是否标对（两设备实测反推）
4. 检查 `_pad` 是否过大导致框进相邻元素

### Q: 钉钉通知只有标题没有内容

钉钉的 `title` 字段是通知栏预览（支持 `\n` 两行），正文 `text` 才是完整内容。
如果通知栏只显示一行，检查 `_format_headline` 是否有输出
（需要 `watch_nodes` 里有 `headline: True` 的条目）。

### Q: 虚拟屏上跑不起来

1. 先测 adb 输入：`adb -s <serial> shell input -d <mdisplay_id> tap 640 360`
2. 确认 scrcpy 窗口有触摸反馈
3. 确认 Maa 日志里 `screencap -d <sf_id>` 生效（不是 `screencap | gzip`）

### Q: `git pull` 时报 deps 冲突

```bash
mv deps /tmp/deps.backup
git pull origin main
mv /tmp/deps.backup deps
```

---

## 开发

### 项目结构

详见 `docs/HANDOVER.md`（会话交接文档）。

### 提交代码前

```bash
# 1. 测试核心任务
python mdf.py -D <device> run 邮件检查 -r 1

# 2. 清 Python 缓存
find . -name __pycache__ -type d -exec rm -rf {} +

# 3. 确认 deps 未被追踪
git ls-files deps/    # 应无输出

# 4. 检查未提交的调试代码
git diff
```

### 添加新任务

1. 在 `assets/resource/pipeline/` 下创建 JSON
2. 在 `core/config.py::TASKS` 里注册
3. 测试：`python mdf.py -D <device> run <新任务> -r 1`

### 添加新设备

```bash
python mdf.py device add <名称> --adb <地址> --desc "描述"
```

然后在 `config/coords/coords_<名称>.yaml` 里配置
`resolution` / `game_rect` / `margin`。

---

## 许可证

本项目仅供学习交流，请勿用于商业用途。
使用本项目造成的任何后果由使用者自行承担。

---

## 致谢

- [MaaFramework](https://github.com/MaaXYZ/MaaFramework) — 底层自动化框架
- [scrcpy](https://github.com/Genymobile/scrcpy) — 虚拟屏方案依赖
- [DeepSeek](https://www.deepseek.com/) — AI智能体