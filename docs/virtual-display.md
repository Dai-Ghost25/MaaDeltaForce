# 虚拟屏挂机（实验性）

> 当前为实验性功能。三角洲行动在部分设备虚拟屏上运行约 2 分钟后手机和游戏会卡死，**不建议用于三角洲对局/挂机**。适合轻量应用（设置、明日方舟等）或开发测试。

---

## 1. 目标

通过 scrcpy 创建虚拟屏，让 Maa 控制虚拟屏，物理主屏可同时自由使用。

MDF 通过 Maa 控制器抽象接入虚拟屏，支持：

- 全局参数 `--vd` 启用虚拟屏模式
- 指定虚拟屏分辨率与启动应用
- 使用 `tools/vd_launch.py` 预启动虚拟屏并同步 display ID

---

## 2. 前提

| 项目 | 要求 |
| :--- | :--- |
| scrcpy | 可用，且版本支持虚拟屏 |
| adb | 可用，设备已连接 |
| MaaFramework | 支持 `VirtualDisplayController` 所需接口 |
| 设备 | Android 10+ 更稳妥，不同厂商虚拟屏支持差异较大 |

---

## 3. 使用

### 方式 A：直接通过 `--vd` 运行

```bash
python mdf.py -D <物理设备> --vd \
    --vd-res 1280x720 \
    --vd-app com.tencent.tmgp.dfm \
    run <任务名> -r 1
```

全局参数：

| 参数 | 说明 |
| :--- | :--- |
| `--vd` | 启用虚拟屏（需配合 `-D` 指定物理设备） |
| `--vd-res WxH` | 虚拟屏分辨率，默认 `1280x720` |
| `--vd-app <包名>` | 虚拟屏启动应用，默认 `com.tencent.tmgp.dfm` |

说明：

- 虚拟屏模式下，`TaskRunner` 会调用 `core.vd_bootstrap.ensure_virtual_display` 创建/连接虚拟屏，并使用 `core.vd_controller.VirtualDisplayController` 作为控制器。
- 当前 `--vd` 不再读取 `devices.yaml` 里的 `virtual_display` 配置，直接由 CLI 参数构造。
- 同一物理设备的主屏模式与虚拟屏模式在 runner 缓存中分别以 `<设备>` 和 `<设备>@vd` 区分。

### 方式 B：先用 `tools/vd_launch.py` 预启动

```bash
python tools/vd_launch.py \
    --serial 192.168.1.169:5555 \
    --device vivoPad_vd \
    --app com.android.settings
```

然后再运行：

```bash
python mdf.py -D vivoPad_vd run <任务名>
```

`vd_launch.py` 会启动 scrcpy 虚拟屏并同步相关 display ID，适合需要先确认虚拟屏状态的场景。

---

## 4. 已知限制

| 限制 | 说明 |
| :--- | :--- |
| 三角洲行动不支持 | 很多设备在虚拟屏上运行约 2 分钟后手机和游戏一起卡死 |
| 性能较慢 | AdbShell 级输入（约 50–100ms/操作），不如 MaaTouch |
| 需定期重启 | scrcpy 长时间运行可能卡死，重启后需重新同步 ID |
| 兼容性 | 不同厂商/Android 版本对虚拟屏和 `input -d` 支持不一致 |

适用场景：轻量应用挂机（设置、明日方舟等），主屏同时可用。

---

## 5. 排查

1. 先测 adb 输入：

   ```bash
   adb -s <serial> shell input -d <mdisplay_id> tap 640 360
   ```

2. 确认 scrcpy 窗口有触摸反馈。
3. 确认 Maa 日志里 `screencap -d <sf_id>` 生效，而不是普通 `screencap | gzip`。
4. 检查虚拟屏是否已经启动，必要时重新运行 `tools/vd_launch.py`。
5. 如果设备重启或 scrcpy 卡死，重新启动虚拟屏并重新同步 ID。

---

## 6. 与日常运行的关系

- 日常三角洲任务请不要加 `--vd`，直接用主屏模式。
- `--vd` 主要用于实验、轻量应用或验证虚拟屏链路。
- 多账号 / session 理论上可配合 `--vd`，但受性能和稳定性限制，不建议作为生产方案。