# CLI 命令参考

## 全局选项

```bash
mdf.py [全局选项] <子命令> [子命令选项]
```

| 选项                        | 说明                                                         |
| :-------------------------- | :----------------------------------------------------------- |
| `-D, --device <名称>`       | 设备别名 / IP:端口 / USB 序列号；不指定时按 `settings.default_device` → `devices.yaml default` → adb 自动发现顺序确定 |
| `-q, --account <账号/列表>` | `accounts.yaml` 的账号别名、列表别名或 QQ 号；**不是 quiet**。不指定时：已登录直接用当前，未登录用 `settings.default_account` |
| `-v, --verbose`             | 开启 DEBUG 日志（等价 `--log-level debug`），可叠加          |
| `--log-level <级别>`        | 控制台日志等级：`debug/info/warning/error/off`               |
| `--log-file <路径>`         | 完整 DEBUG 日志写入路径，默认 `logs/runtime.log`；传空字符串禁用 |
| `--maa-log-level <0-4>`     | MaaFramework C++ 日志等级，写入 `maa_option.json`            |
| `--vd`                      | 使用虚拟屏（需配合 `-D`）                                    |
| `--vd-res WxH`              | 虚拟屏分辨率，默认 1280×720                                  |
| `--vd-app <包名>`           | 虚拟屏启动应用，默认 `com.tencent.tmgp.dfm`；虚拟屏相关限制详见 [virtual-display.md](virtual-display.md)。 |

全局选项必须写在子命令之前，例如 `python mdf.py -D S9 -q main run ...`。写在子命令后面会报错 `unrecognized arguments`。

## list / show

```
python mdf.py list                  # 列出所有启用的任务
python mdf.py show 蜂医挂机          # 查看单个任务完整配置
```

## run

执行任务。

```
python mdf.py -D iQOO run 邮件检查 -r 1
python mdf.py -D iQOO run 蜂医挂机 -r -1
python mdf.py -D iQOO run 启动游戏 一键收菜
python mdf.py -D iQOO run --all -r 1
```

| 参数           | 说明                            |
| :------------- | :------------------------------ |
| `task...`      | 任务名（可多个），或 `--all`    |
| `-r, --repeat` | 重复次数，默认 1，`-1` 表示无限 |
| `--interval`   | 每次循环之间的等待秒数，默认 10 |

**`-r` 只允许单任务使用。** 多任务 + `-r` 会直接报错并引导使用 session：

```
错误: -r 只能用于单任务。多任务循环请用:
  python mdf.py -q main session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r -1
```

多账号时，`run` 会按账号外层循环、任务内层循环。指定 `-q` 时 Python 会注入“启动游戏”的登录锚点和目标 QQ，实际账号切换发生在任务内部的 `启动游戏`。如果任务列表里没有 `启动游戏`，`-q` 不会生效——多账号场景建议使用 `session`。

## device

```
python mdf.py device list                                  # 列出设备（含在线状态）
python mdf.py device show iQOO                             # 查看设备详情
python mdf.py device use S9                                # 切换默认设备
python mdf.py device add iQOO --adb 192.168.1.163:5555 --desc "iQOO手机"
python mdf.py device remove iQOO                           # 删除设备（不能删默认设备）
python mdf.py device calibrate                             # 校准边距
python mdf.py device calibrate --dry-run                   # 只计算，不写回
```

### device calibrate

在**烽火地带主页**运行，通过 OCR 反推 `safe_area` 并写回 `devices.yaml`。

前提：

- 游戏停在主页（能看到“仓库”“设置”等锚点）
- 建议先把设备分辨率调到 16:9（1920×1080 或 2560×1440），使 Maa 图像空间宽度为 1280

如果当前图像宽度不是 1280，校准会提示是否继续（继续则按 `sx` 换算）。`--dry-run` 只打印建议值不写回。详见 [adapt.md](adapt.md/)。

## session

时间盒会话，详见 [session.md](session.md/)。

```
python mdf.py session list
python mdf.py session show 挂三局
python mdf.py session run 挂三局 --dry-run
python mdf.py session run 挂三局

# 临时会话（不写 yaml）
python mdf.py session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 3
python mdf.py session run -S 启动游戏 -S 切换到全面战场 -B 蜂医挂机 -E 关闭游戏 -r 3
```

临时参数：

| 参数                    | 说明                                |
| :---------------------- | :---------------------------------- |
| `-S, --startup <任务>`  | 启动阶段（只跑一次），可重复        |
| `-B, --body <任务>`     | 循环阶段，可重复                    |
| `-E, --shutdown <任务>` | 关闭阶段（只跑一次），可重复        |
| `-r, --repeat <次数>`   | body 重复次数；`-1` 或 `0` 表示不限 |

出现 `-S / -B / -E` 任一即视为临时会话，此时不能同时传位置参数任务名。不支持逗号分隔多任务，必须重复传参数。

## schedule

```
python mdf.py schedule list
python mdf.py schedule run <名称>
python mdf.py schedule daemon
```

`schedules.yaml` 目前保持旧格式（`tasks` 列表或 `startup/body/shutdown`），暂未统一到 session 引用。详见 [session.md](session.md/)。

## trade

```
python mdf.py trade scan                # 按配置扫描并购买
python mdf.py trade scan 商品名 ...      # 指定商品
python mdf.py trade scan --list <清单名>
python mdf.py trade log                 # 查看购买记录
```

## debug

单节点调试，不经过 `config.TASKS`，不依赖 `next` 流程。

```
python mdf.py -D iQOO debug show 识别烟雾后扎针2
python mdf.py -D iQOO debug run 识别烟雾后扎针2 --draw
python mdf.py -D iQOO debug run 识别烟雾后扎针2 --action --draw
python mdf.py -D iQOO debug dump 识别烟雾后扎针2 识别设置
```

### debug show

只实例化 `CoordStore`，不连设备。打印：

- 当前设备、`img_w`、`sx`、`safe_left` / `safe_right`
- 节点原始字段（`roi / target / _adapt / _anchor / _safe / _pad` 等）
- 解析后的 adapt（`roi` 与 `target` 的 `x/y`）
- 转换后的 `roi / target`

支持 `--img-w` 指定图像空间宽度（默认按设备 `resolution` 推算，否则 1280）。

### debug run

实机跑单节点：

- 默认 `action` 被覆写为 `DoNothing`，只识别不点击
- `next` 被清空，避免后续流程
- `--action` 保留原 `action`
- `--draw` 截图并画出原始（虚线）/转换后（实线）/识别结果（绿）的框，保存到 `debug/test_node/test_node_<设备>_<节点>_<时间戳>.png`

嵌套子节点（`all_of / any_of`）用 `--parent` + `--index`：

```
python mdf.py -D iQOO debug run 其他设备登录[1] --parent 其他设备登录 --index 1 --draw
```

### debug dump

把已转换坐标的 pipeline 导出为 JSON，供 MaaDebugger 使用：

```
debug/debug_pipeline_<设备>.json
```

导出的节点默认清空 `next`；加 `--no-cut-next` 保留。