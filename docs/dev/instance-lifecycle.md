# 多开实例转发与运行锁

多开窗口、Windows 本地子会话和运行锁由 [`instance_ipc.py`](../../module/system/instance_ipc.py)、[`game_control_lock.py`](../../module/system/game_control_lock.py) 和 [`start_command.py`](../../module/start_command.py) 一起维护。修改启动入口、加锁逻辑或命令行排队前，先核对下面这些约束。对应的单元测试在 [`test_instance_ipc.py`](../../tests/unit/module/system/test_instance_ipc.py)、[`test_game_control_lock.py`](../../tests/unit/module/system/test_game_control_lock.py) 和 [`test_start_command.py`](../../tests/unit/module/test_start_command.py)。

## 参数转发按目录和 Windows 会话分开

[`module/system/instance_ipc.py`](../../module/system/instance_ipc.py) 先把安装目录转成绝对路径并在 Windows 下统一大小写，再用结果算管道名。打包版在 `sys.frozen` 为真时取 `sys.executable` 所在目录，源码运行时取 `main.py` 所在目录。`main_dev.py` 在仓库根目录生成 `__main_dev_temp__.py`，算出来的目录和 `main.py` 一致。

Windows 命名管道 `\\.\pipe\*` 在整台机器上共用一个命名空间，不按会话隔离。因此管道名必须带入 `ProcessIdToSessionId` 返回的会话 ID，格式是 `\\.\pipe\aalc-instance-s<sid>-<hash>`。如果漏掉会话 ID，同目录启动的 Windows Child Session 桌面分身会把启动参数转给主桌面实例，然后立刻退出。

两端通信把 `authkey` 设为 `None`，只收发原始 UTF-8 JSON 字节帧，单条消息上限 64 KiB，服务端处理完后回复 `OK`。不要改成 `conn.recv()`。`conn.recv()` 会用 `pickle` 反序列化字节流，有安全风险。客户端在握手阶段突然断开，还会打断监听循环，留下一个再也没人 `accept` 的管道。

[`main.py`](../../main.py) 在创建 `MainWindow` 之前就绑定监听，并启动 `serve_instance_listener` 后台线程。窗口建好前收到的参数先放进 `InstanceArgsBuffer`，等 `MainWindow` 就绪后调用 `attach()` 按顺序补发。空参数列表 `[]` 也会转发，用来把最小化或藏到托盘里的窗口拉回前台。

## 运行锁放在跨会话共享目录，先锁目录再锁目标

参数转发要按会话分开，运行锁正好相反，必须放在同一个用户在所有会话与启动入口下都能看到的固定目录：Windows 下放在 `%LOCALAPPDATA%\AALC\`，macOS 下放在 `~/Library/Caches/AALC/`，Linux 及其他 POSIX 系统放在 `$XDG_STATE_HOME/aalc/`（未设置或非绝对路径时回退到 `~/.local/state/aalc/`）。

不要把锁文件放进临时目录。Windows 远程桌面和 Child Session 开启 `PerSessionTempDir` 后会把 `%TEMP%` 重定向到 `%TEMP%\<SessionId>`；macOS 在 GUI、launchd 与 SSH 下 `$TMPDIR` 和 `/tmp` 可能不一致；Linux 在 systemd `PrivateTmp` 或独立挂载命名空间下 `/tmp` 也会拆成隔离视图，无桌面会话里 `$XDG_RUNTIME_DIR` 也可能未设置。一旦不同入口落到不同目录，互斥就会直接失效且不会报错。也不要把锁文件放进安装目录，`Program Files` 这类只读目录会写入失败。同一个 Windows 用户下，设置 `uac_admin=True` 的管理员权限 `AALC.exe` 和普通权限运行的 `main_dev.py` 都能打开并锁定 `%LOCALAPPDATA%\AALC\` 里的锁文件。

[`module/system/game_control_lock.py`](../../module/system/game_control_lock.py) 里的 `acquire_game_control_lock_for_config` 每次运行都会以非阻塞方式拿到两把锁。

| 顺序 | 锁文件 | 保护什么 |
| --- | --- | --- |
| 1 | `aalc_dir_run_<dir_hash>.lock` | 同一个安装目录共用的 `config.yaml` 和 `logs/`。即使主桌面和桌面分身分别跑 PC 和模拟器，或者分身在内存里把 `simulator` 改成了 `False`，两边依然互斥。 |
| 2 | `aalc_game_control.lock` 或 `aalc_game_control_emu_<key>.lock` | 目标游戏窗口或 ADB 地址。MuMu 默认端口 `0` 和 `16384` 会和通用 ADB 的 `localhost:16384` 算作同一台模拟器。不同的 MuMu 多开实例和不同的 BlueStacks `bluestacks_instance_name` 各自用独立的锁。 |

加锁顺序不能反，必须先拿安装目录锁，再拿游戏目标锁。如果反过来，本该被安装目录锁拦下的同目录桌面分身会短暂占住模拟器锁，拦住其他安装目录里的 AALC。如果拿第二把锁时发生冲突或抛出 `OSError`，代码必须立刻按逆序解锁并关闭第一把锁的文件描述符。少了这一步回滚，安装目录就会一直被锁住，用户没法改选别的目标。

AALC 选用操作系统文件锁，在 Windows 上用 `msvcrt.locking`，在 POSIX 上用 `fcntl.flock`。下面几种常见方案在这里都会出问题。

- Win32 Mutex 的归属绑在单个线程上，而任务在 UI 线程和 `QThread` 之间启停，容易跨线程解不开。
- 系统会复用已退出进程的 PID，僵尸进程也会让基于 PID 文件的存活检查失效。
- 心跳和超时机制在任务卡顿恢复后会放行第二个实例。游戏窗口没有 `fencing token`，两个实例就会一起点同一个窗口。

操作系统文件锁在进程崩溃或被强杀时由内核自动释放，不需要额外清理。

## 锁跟当次线程走，拿到锁再改配置

[`app/farming_interface.py`](../../app/farming_interface.py) 里的 `FarmingInterfaceLeft`，以及会操作游戏的四个工具入口（`InfiniteBattles`、`ProductionModule`、`SchemacraftTool` 与 [`app/tools_interface.py`](../../app/tools_interface.py) 管理的截图），统一通过各自持有的 [`app/workers/game_lock_runner.py`](../../app/workers/game_lock_runner.py)（`GameLockRunner`）在 UI 线程获取运行锁并绑定当次 `QThread` 生命周期。其中截图在 UI 线程先拿锁再启动纯工作线程 `ScreenshotGet`，不再经 `ToolManager` 转发或阻塞事件循环。

每次启动通过 `with runner.acquire(...) as ticket:` 获取独立的 `GameControlLock` 租约，未调用 `ticket.start(worker, on_finished=...)` 即提前返回或抛异常时会在 `finally` 自动回滚释放。线程启动后，锁释放回调与 UI 回调拆分为两条连接：独立于窗口的当轮状态对象强持有 `(worker, lease)`，即使工具窗口因 `WA_DeleteOnClose` 在停止超时后提前销毁，也会待线程真正退出并在锁内完成清理后再释放租约；UI 回调挂在以宿主为父对象的中继对象上，窗口销毁时自动断开，且仅当信号来自当前运行轮次时才触发 UI 收尾与 `mediator.script_finished`，防止停止后立即重开时旧轮迟到的 `finished` 重置新一轮状态。

不要把解锁挂到全局无参的 `mediator.script_finished` 信号上。调用 `terminate()` 后，在确认 `not worker.isRunning()` 之前也不能提前释放。

手动启动走 `start_and_stop_tasks()`，命令行和定时启动走 `start_tasks_from_command()`。两条路都必须先拿到锁，再去执行 `check_setting()`，或者应用 `--exit` 和 `autodaily` 的任务勾选。`check_setting()` 可能会重置每周困难镜牢周期、同步队伍启用状态并调用 `cfg.flush()`。如果在拿锁前执行，就会改写另一个正在运行实例共用的配置文件。

[`app/my_app.py`](../../app/my_app.py) 里的 `MainWindow` 在 3 秒倒计时和待执行队列里只保存 [`module/start_command.py`](../../module/start_command.py) 定义的不可变 `StartRequest`。如果 `check_setting()` 返回 `False` 或抛出异常，上下文管理器会立刻调用 `release()`。如果打开或锁定文件时抛出 `OSError`，`GameLockRunner` 会写错误日志并用 `InfoBar` 提示用户，调用方按需恢复按钮和设置控件状态。
