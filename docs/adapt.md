# 跨分辨率自适应与安全边距

MDF 的核心设计：**Pipeline JSON 永远按 1280×720 基准书写**，设备差异由 `core/coords.py` 在运行时处理。

---

## 1. 图像空间

MaaFramework 把设备截图按「短边对齐 720」缩放：

| 设备宽高比 | 原始分辨率 | 图像空间 | sx |
| :--- | :--- | :--- | :--- |
| 16:9 | 2560×1440 | 1280×720 | 1.0 |
| 16:10 | 2560×1600 | 1152×720 | 0.9 |
| 3:2 | 2400×1600 | 1080×720 | 0.84375 |

图像空间宽度 `img_w = 720 × max(w,h) / min(w,h)`，`sx = img_w / 1280`。

---

## 2. 两个独立维度

Pipeline 里的坐标变换分两个**正交**维度，不要混用：

| 维度 | 字段 | 作用 | 取值 |
| :--- | :--- | :--- | :--- |
| **y 轴** | `_adapt.y`（旧 `_anchor`） | 宽高比变化时的纵向锚定 | `none`（默认）/ `top` / `bottom` / `center` |
| **x 轴** | `_adapt.x`（旧 `_safe`） | 安全边距的横向偏移 | `auto`（默认）/ `none` / `left` / `right` / `center` |

- `y` **没有 `auto`**。默认 `none`，需要缩放就显式标。
- `x` 默认 `auto`，由 `_auto_align` 按 ROI 中心判 left / right / none，适合大多数贴边 UI。
- `x: none` 是显式豁免，适合场景浮字、全屏背景、实测不随安全区移动的居中弹窗。
- `x: center` 用于“在安全区可用区域内居中”的元素（左右边距不对称时补偿 `(safe_left - safe_right) / 2`）。实测游戏里“放弃 / 呼救”等居中模态是画在全屏中心、不随安全区动，这种情况应用 `x: none`。

### y 轴公式（sx = 图像宽 / 1280）

| anchor | y |
| :--- | :--- |
| `none` | y 不变 |
| `top` | `y × sx` |
| `bottom` | `720 - (720 - y) × sx` |
| `center` | `360 + (y + h/2 - 360) × sx - h/2` |

---

## 3. safe_area 与分段模型

`devices.yaml` 里每个设备记录 `safe_area`：

```yaml
iQOO:
  adb_address: 192.168.1.163:5555
  safe_area: {left: 50, right: 51}
```

旧的 `margin` 字段仍兼容（优先读 `safe_area`，回退 `margin`）。

**变换是分段（不是整体线性缩放）**：

```text
x = gx_b + rect[0] * sx
align = left   → x += safe_left
align = right  → x -= safe_right
align = center → x += (safe_left - safe_right) / 2
align = none   → x 不变
```

`game_rect` 恒为 `(0, 0, img_w, 720)`，**不吸收 safe_area**。`safe_area` 只在 x 方向做平移，不参与 `sx` 计算；y 方向的 `_anchor` 也仍用 `sx = img_w / 1280`，不会被安全区宽度误缩。

### 为什么是分段而不是线性

安全边距是“系统 cutout 压缩了可用宽度，UI 整体向内移”，不是“游戏画面整体缩放”。全屏背景仍铺满 `[0, 0, 1280, 720]`，只有贴边 UI 向内收。线性模型会让背景也缩、中间元素偏移错，实测已否决。

---

## 4. `_adapt` 字段

节点可以同时有 `_adapt` 的节点级和字段级规则：

```jsonc
{
    "识别烟雾后扎针2": {
        "recognition": "OCR",
        "expected": "烟雾",
        "roi": [862, 692, 43, 24],
        "action": "LongPress",
        "target": [1221, 245, 20, 20],

        "_adapt": {
            "roi":    { "x": "none",   "y": "bottom" },
            "target": { "x": "auto",   "y": "top" }
        }
    }
}
```

- 节点级 `x / y` 作为**未单独声明字段**的默认值；`roi` 和 `target` 都写全时顶层可省略。
- `roi` 使用 `_adapt.roi`；`target` / `begin` / `end` 使用 `_adapt.target`。
- 嵌套 `all_of / any_of / swipes` 的子节点**独立解析，不自动继承父级 `_adapt`**。子节点需要各自标注，或在子节点里写相同的 `_adapt`。
- 支持旧字段兼容：`_anchor` ≡ `_adapt.y`，`_safe` ≡ `_adapt.x`，以及 `_anchor_roi / _anchor_target / _safe_roi / _safe_target`。

优先级：

```text
_adapt.roi / _adapt.target
  > _adapt.x / _adapt.y
  > 旧字段 _safe_roi / _anchor_roi 等
  > 旧字段 _safe / _anchor
  > 系统默认 x=auto, y=none
```

### 典型用法

| 场景 | 写法 |
| :--- | :--- |
| 右上 HUD 按钮 | `"_adapt": { "x": "auto", "y": "top" }` 或 `_anchor: top` |
| 左下 / 底部菜单 | `"_adapt": { "x": "auto", "y": "bottom" }` |
| 场景浮字（烟雾、MARTELO） | `"_adapt": { "x": "none", "y": "bottom" }` |
| 全屏背景 | `"_adapt": { "x": "none", "y": "none" }` |
| 居中模态（放弃 / 呼救 / 退出确认） | `"_adapt": { "x": "none", "y": "center" }` |
| 识别浮字 + 点击右上按钮 | 字段级 `roi: {x: none, y: bottom}`，`target: {x: auto, y: top}` |

### 自动判定的坑

`_auto_align` 阈值：`center < 576` → left，`center > 704` → right，其他 none。

- `切换账号` `[547, 622, 55, 18]` 中心 574.5，靠近 576，**容易误判 left** → 显式 `x: none`。
- “放弃 / 呼救”中心 535 / 742，会被判 left / right，但实测居中模态不随安全区动 → 显式 `x: none`。
- 场景浮字 `烟雾` `[862, 692, 43, 24]` 中心 883 → 会被判 right，但实际不动 → `x: none`。

---

## 5. 实测边距数据

| 设备 | 逻辑分辨率 | 系统 cutout | 实测 safe_area（图像空间） |
| :--- | :--- | :--- | :--- |
| S9（游戏安全边距 0%） | 2560×1440 | 无 | 0, 0 |
| S9（游戏安全边距 100%） | 2560×1440 | 无 | 50, 50 |
| iQOO | 2560×1440 | 120 逻辑像素 | 50, 51 |
| S20 | 2560×1440 | 104 逻辑像素 | 32, 34 |
| S20 | 1920×1080 | 104 逻辑像素 | 32, 34 |

观察：

- 同一设备 16:9 下，1920×1080 与 2560×1440 的 `safe_area` 在图像空间一致（S20 都是约 33）。
- 不同设备的系统 cutout 和游戏对 cutout 的处理系数不同，`safe_area` 不是统一值，只能实测校准。
- `density` 不影响边距（同一分辨率不同 density 实测一致）；`wm size` 改到非 16:9（如 2660×1440）会导致布局不可预期，**不推荐**。

---

## 6. 校准工具 `device calibrate`

前提：

- 设备停在烽火地带主页
- 最好先把分辨率调到 16:9（1920×1080 / 2560×1440），使 `img_w = 1280`

```bash
python mdf.py -D iQOO device calibrate --dry-run   # 先看建议值
python mdf.py -D iQOO device calibrate             # 确认后写回
```

流程：

1. 检测图像空间宽度；不等于 1280 时警告并询问是否继续
2. 全屏 OCR
3. 读取 `config/calibration_anchors.yaml`（默认内置“仓库”左锚、“设置”右锚）
4. 反推 `safe_left = actual_x - base_x × sx`、`safe_right = base_right × sx - actual_right`
5. 打印当前值 → 建议值，确认后写回 `devices.yaml` 的 `safe_area`

锚点文本可在 `config/calibration_anchors.yaml` 里调整：

```yaml
anchors:
  - text: "仓库"
    base_roi: [54, 652, 46, 26]
    align: "left"
  - text: "设置"
    base_roi: [1229, 45, 37, 19]
    align: "right"
```

如果 OCR 找不到锚点，检查文本是否与当前主页一致。

---

## 7. 调试与验证

```bash
# 静态查看某节点的原始 / adapt / 转换后坐标
python mdf.py -D iQOO debug show 识别烟雾后扎针2

# 实机验证单节点识别，画图保存
python mdf.py -D iQOO debug run 识别烟雾后扎针2 --draw

# 导出给 MaaDebugger 的已转换 pipeline
python mdf.py -D iQOO debug dump 识别烟雾后扎针2
```

详见 [cli.md](cli.md)。

---

## 8. 常见问题

**Q: 为什么我 iQOO 上的 HUD 元素都偏了？**

检查 `devices.yaml` 里该设备是否有 `safe_area`。没有的话所有 `x: auto` 元素都不会偏移；有的话确认数值来自 `device calibrate`。

**Q: 为什么居中弹窗也被偏移了？**

`_auto_align` 只看 x 中心，不看“是否居中”。居中模态（放弃 / 呼救 / 退出确认 / 其他设备登录）需要显式 `_adapt: { x: "none", y: "center" }`。

**Q: 切换了分辨率后 safe_area 变了？**

如果保持在 16:9（1920×1080 ↔ 2560×1440），图像空间不变，`safe_area` 一般不用改；改到非 16:9 或改 density，需要重新校准。跨设备或跨宽高比的 `safe_area` 不能直接复用。

**Q: 全屏背景 / 场景浮字被误偏移？**

显式 `x: none`。Pipeline 里全屏 `TemplateMatch`、场景飘字（烟雾、MARTELO）都要标。