# 输入控制分层与能力边界

| 职责 | 归属 |
| --- | --- |
| 连接游戏：MuMu 实例、蓝叠实例和端口、ADB serial、断线重连、Win32 窗口 | [`module/automation/input_handlers/simulator/`](../../module/automation/input_handlers/simulator)（连接层，按品牌） |
| 发送触点：窗口消息、`pyautogui`、移动窗口、nemu IPC、minitouch、adb shell | [`module/controller/`](../../module/controller)（设备层，按输入技术） |
| 游戏手感：点击按住时长、连线每段速度、滚动起步快速离开长按区、末段减速或静止触点 | [`module/automation/gestures.py`](../../module/automation/gestures.py)（`Gestures` 子类） |
| 发送时机：输入锁、手动暂停、监控挂起、连点、重选后端 | [`module/automation/interactions.py`](../../module/automation/interactions.py)（`Interactions`） |
| 组装后端：按配置组合 `device`、`gestures` 和后端专属参数 | [`module/automation/input_backend.py`](../../module/automation/input_backend.py)（`select_input()`） |

## 边界与依赖

- **`module/controller/` 不依赖业务层，也不识别模拟器品牌。** 目前只导入 `module.controller` 与 `module.logger`，禁止导入 `module.config`、`module.game_and_screen`、`module.automation` 或 `tasks`。设备所需配置由 `select_input()` 传入；Win32 窗口和鼠标按下时长必须以函数传入并在每次发送时读取，因为游戏重启后窗口对象会变，运行期间设置也可能修改。

- **游戏手感只留在 [`gestures.py`](../../module/automation/gestures.py)。** 设备不知道编队列表或技能连线，不要在设备代码里加“如果是滚动……”的逻辑。`Gestures` 只返回纯数据 `Stroke`，不接触设备。

- **品牌特判只能作为 `InputBackend` 的参数放进 `select_input()`。** 每条特判必须附注释写明来源 commit、现有换算无法解决的原因以及移除条件。
  - **当前唯一特判（蓝叠列表滚动）：** 通过 `InputBackend.native_swipe` 走 Android 原生 `input swipe`（来源上游 `4a827f51` `fix(bluestacks): prevent team list swipe reordering`）。蓝叠用 minitouch 滚动编队列表会触发队伍拖拽排序；`#1110` 的 `TouchGeometry` 无法解决，因为 `4a827f51` 之前坐标、快速起步轨迹和批量发送方式已与现在相同。代价是 `input swipe` 匀速滑动、没有快速起步；仅在蓝叠游戏内确认 minitouch 滚动不再触发排序后才可移除。

## 坐标、手势与设备合约

- **`Point` 是截图像素，时间单位是秒。** Windows 上即客户区坐标；例外：`Cursor.move_cursor` 接收屏幕坐标而非截图坐标。

- **不要按品牌或按手势各自换算坐标。** ADB `input tap` / `input swipe` 和 MuMu IPC 直接接收 `Point`，只有 minitouch 经由 [`TouchGeometry`](../../module/controller/adb/touch_geometry.py) 换算，且每次发送都从 `dumpsys input` 读当前方向、从 minitouch 读触控范围。蓝叠曾因各自换算把技能连线起点与同一点拖拽旋转到不同像素（已有测试）。

- **滚动轨迹必须严格朝终点推进。** Windows 端滚动末段减速曾在短距离滚动时折返（已有测试）。

- **`Device`（`perform` / `press` / `type_text`，见 [`module/controller/input.py`](../../module/controller/input.py)）必须同步返回、出错抬起、失败抛异常。** `perform` 等设备执行完成后再返回（任务随后立刻截图）；出错时也必须释放触点（[`RealtimeTouch`](../../module/controller/playback.py) 在 `finally` 中抬起）；失败必须抛异常，不能只打日志。ADB 按键和文本失败曾被吞掉，导致任务以为已经按下而继续执行。

- **`instant_tap` 轨迹走快速单击路径。** ADB 走 `input tap`，Win32 前台走 `pyautogui.click`。

- **可选能力用独立协议按类型检查。** `Wheel` 和 `Cursor` 独立于 `Device`，由 `InputBackend` 按类型判定；设备不支持时返回 `False`，由调用方自行决定后续处理（触控设备没有滚轮，列表滚动用 `auto.mouse_swipe_for_scroll`）。

- **保留 [`Key`](../../module/controller/input.py) 的全部成员，不要裁剪为当前用到的子集。** 新增按键必须同步加入三张码表（ADB、MuMu、Win32 后台/移动窗口），漏加会在按下时抛出 `KeyError`；枚举值必须是 `pyautogui` 识别的键名，因为 Win32 前台直接传给 `pyautogui`。

## 调度、重连与容错

- **所有任务输入必须走 `Interactions._interaction()`，不要在别处缓存 `InputBackend` 或设备。** 该入口等待监控放行、获取输入锁，并在整次操作（生成 `Stroke`、发送、复位）期间固定同一个 `InputBackend`。`RetryMonitor` 点击走 `monitor_mouse_click` 绕过监控挂起；手动暂停独立管理，同样留在 `Interactions` 上。

- **`select_input()` 每次构建新的 `InputBackend`，不做单例。** 正在执行的操作继续用进锁时拿到的实例，下一次操作切到新实例；手动暂停、监控挂起和输入锁留在 `Interactions` 上，重选后端不会丢失。

- **模拟器已配置但未连接时直接报错，绝不退回 Windows 输入。** 此时 `select_input()` 返回 `None`，发送输入抛出 `ConnectionError`；旧实现退回 Windows 输入会把模拟器点击误发到桌面。

- **ADB 发送必须走 `AdbTransport.run_input(action, send)`，且 `send` 只用传入的连接。** `run_input` 在断线时重连并重试一次；禁止在 `send` 里复用外部保存的连接，因为重连后分辨率、方向和触控设备都可能变化。

## 新增后端

1. 在 `module/controller/<backend>/` 下实现 `Device`：实时触控设备继承 [`RealtimeTouch`](../../module/controller/playback.py) 只实现 `down` / `move` / `up`；批量或协议设备可调用 `sample(stroke)` 并处理 `instant_tap`。
2. 仅在实际支持时实现 `Wheel` 或 `Cursor`。
3. 通过小型 `Protocol` 从外部注入连接与传输（参考 `AdbTransport`、`MumuIPC`、`Window`）。
4. 在 [`select_input()`](../../module/automation/input_backend.py) 增加一个分支。
5. 仅当该后端需要调整游戏手感时，再在 [`gestures.py`](../../module/automation/gestures.py) 新增 `Gestures` 子类。

## 测试

- **用真实采集快照检查模拟器坐标。** [`tests/test_game_input.py`](../../tests/test_game_input.py) 读取 [`tests/unit/module/controller/adb/data/`](../../tests/unit/module/controller/adb/data) 中录制的 `dumpsys input` 数据，无真机即可验证坐标换算。

- **提交的测试应对应真实故障。**
