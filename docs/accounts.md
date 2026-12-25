# 多账号

## 1. 配置文件

### `config/accounts.yaml`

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
  test: [alt]
```

- `accounts`：别名 → 账号信息；`qq` 必填，`description` 可选。别名支持中文。
- `lists`：列表别名 → 账号别名数组；成员只能是 `accounts` 里的别名，不支持嵌套。
- `accounts` 与 `lists` 的 key 不允许重名，加载时会校验。

### `config/settings.txt`

```ini
default_account = main
login_max_attempts = 2
login_retry_delay = 5
```

- `default_account` 可以写别名，也可以写 QQ 号（按 QQ 反查别名）。
- `login_max_attempts`：登录失败后的重试次数（不含首次）。
- `login_retry_delay`：每次重试前的等待秒数。

---

## 2. `-q / --account` 语义

- 传入值按顺序解析：**列表别名 > 账号别名 > QQ 号反查**。
- 只接受单值：`-q main` 或 `-q daily`；**不支持逗号分隔**。
- 不传 `-q`：
  - 已登录：直接用当前账号（不保证是 `default_account`）
  - 未登录：用 `settings.default_account` 登录
- 传 `-q`：**无条件切到目标账号**（因为游戏主页不显示 QQ，无法判断当前是否就是目标）

### 全局参数位置

`-q` 是全局参数，必须写在子命令之前：

```bash
python mdf.py -D iQOO -q main run 邮件检查 -r 1
python mdf.py -D iQOO -q daily session run -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 3
```

---

## 3. 登录流程与锚点

因为游戏主页不显示账号，指定 `-q` 时只能无条件“退出 → 登录目标”。这个切换在 Pipeline 里通过**锚点**完成，Python 只注入两样东西：

```jsonc
{
    "启动游戏": {
        "anchor": { "打开游戏锚点": "退出当前账号" }
    },
    "选择目标QQ账号": {
        "expected": "目标QQ"
    }
}
```

### 锚点机制

`[Anchor]xxx` 是运行时占位符，最终跳到哪里由任务执行过程中某个节点的 `anchor` 字段决定：

```jsonc
"识别改枪台为主页": {
    "recognition": "OCR",
    "expected": "改枪台",
    "next": ["[Anchor]打开游戏锚点", "Done"]
}
```

- 注入 `"启动游戏": {"anchor": {"打开游戏锚点": "退出当前账号"}}` → 到达主页时 `[Anchor]打开游戏锚点` 解析为“退出当前账号”；
- 登录流程中的 `登录授权完成` 节点把 `打开游戏锚点` 清空（设为 `""`），所以登录成功后再次到达主页时锚点为空，走 `Done`，不会重复退出；
- 未指定 `-q` 时不注入锚点，基础 JSON 里默认空锚点，不会触发退出。

### 登录路径

```text
启动游戏 → StartApp → QQ登录 → 切换账号 → 选择目标QQ账号
  → QQ点击同意 / QQ再次同意 → 登录授权完成（清空锚点）→ 进入烽火地带 → 识别改枪台为主页 → Done
```

`QQ登录` 的 next 里 `切换账号` 排在 `QQ点击同意` 之前，保证进入登录页时优先切换到目标账号，不先登缓存账号。

### 清空锚点的位置

清空放在 `登录授权完成`（虚拟 `DirectHit` 节点），位于第二次同意之后、进入烽火地带之前：

```jsonc
"登录授权完成": {
    "recognition": "DirectHit",
    "action": "DoNothing",
    "anchor": { "打开游戏锚点": "" },
    "next": ["进入烽火地带"]
}
```

不建议把清空放在“同意”节点或 `识别改枪台为主页` 上：

- “同意”文本在其他弹窗里也会出现，会误清；
- `识别改枪台为主页` 同时是“已在主页”和“登录完成”的汇合点，放那里会导致首次主页就清空、锚点不触发。

### 登录失败重试

`run` 和 `session` 都通过 `account_flow.build_login_override` 注入登录参数，登录失败按 `login_max_attempts` / `login_retry_delay` 处理，仍失败则：

- 发送登录失败通知（带账号和 QQ）
- 跳过该账号，继续下一个

### 注意

- `run` 多账号时，任务列表必须包含 `启动游戏`，否则 `-q` 的锚点注入不会被消费，账号不会切换。多账号建议用 `session`。
- 每个账号的 `启动游戏` 都会注入该账号的锚点；账号任务结束后如果仍在主页，下一个账号的 `启动游戏` 会触发退出重登。

---

## 4. 多账号 × Session

```bash
# 每个账号完整跑一遍：startup → body × r → shutdown
python mdf.py -D iQOO -q daily session run \
    -S 启动游戏 -B 蜂医挂机 -E 关闭游戏 -r 3
```

执行顺序：

```text
账号 main：startup → body × 3 → （跳过关闭游戏）
账号 alt ：startup → body × 3 → shutdown（关闭游戏）
```

- **非最后一个账号跳过 `关闭游戏`**：通过 `dataclasses.replace` 从 `shutdown` 中移除 `关闭游戏`，其他 shutdown 任务保留。下一个账号的 `启动游戏` 会走“已在主页 → 锚点退出 → 重新登录”，比“关闭游戏 → 启动游戏”快。
- **最后一个账号正常关闭**。
- `-q` 时校验 startup 必须包含 `启动游戏`，缺失直接报错终止：

  ```text
  错误: 指定了账号，但 startup 缺少“启动游戏”，账号切换不会生效。
  请改为: python mdf.py -q <账号> session run -S 启动游戏 -B ... -E ... -r ...
  ```

- 如果 `启动游戏` 在 `body` 且 `body_repeat=1`，会警告但放行；`body_repeat>1` 时报错。
- `body_repeat=-1` 是无限循环，不会切到下一个账号；多账号场景请用有限次数或时间上限。

---

## 5. 通知

- 任务通知标题带 `[账号别名]` 和 `QQ:xxxx`（完整 QQ，方便钉钉查看）。
- 登录失败单独发一条通知，不混入任务通知。
- `session` / `schedule` 中，账号上下文由账号循环设置，任务通知自动携带。

---

## 6. 常见问题

**Q: 指定 `-q` 后账号没切？**

检查：

1. 任务 / session 的 startup 是否包含 `启动游戏`
2. `启动游戏` 是否经过了 `识别改枪台为主页`，并且 `[Anchor]打开游戏锚点` 是否被注入（可用 `debug run 识别改枪台为主页` 看）
3. `accounts.yaml` 里目标 QQ 是否正确；`选择目标QQ账号.expected` 是否被注入（日志中可看识别到的文本）

**Q: 每次登录都先登了缓存账号再退出？**

`QQ登录` 的 next 里 `切换账号` 必须在 `QQ点击同意` 之前。确认 Pipeline 顺序；如果登录页没有“切换账号”文本，只能先登缓存账号再退出，无法避免。

**Q: 不传 `-q` 时为什么没切到 `default_account`？**

不传 `-q` 且已登录时，按设计直接用当前账号，不退出。只有未登录时才会用 `default_account` 登录。如果想强制切到默认账号，显式传 `-q <别名>`。

**Q: 多账号时为什么第一个账号一直在跑，没切到第二个？**

检查 `body_repeat` 或 `-r` 是否为 `-1`（无限）。多账号场景需要有限次数或时间上限。