# 架构参考

AhabAssistantLimbusCompany（AALC）是基于 PySide6 与 qfluentwidgets 开发的 Limbus Company Windows 桌面自动化程序。仓库把 Qt 界面代码与无头核心代码分开存放，使核心模块可以不启动 Qt 事件循环直接导入和运行。

## 系统分层

```mermaid
flowchart TB
    main["main.py 启动与日志装配"]

    subgraph UI["app/（Qt 与界面层）"]
        screens["主界面\nmy_app / farming\ntools / setting"]
        common["app/common/\nfont_manager\nlog_dispatcher"]
        workers["app/workers/\nresource_sync\nupdate\nscript_task"]
        app_tools["app/tools/\nmanager\nui_style\n小工具窗口与线程"]
    end

    subgraph Tasks["tasks/（无头任务层）"]
        task_base["tasks/base/\nscript_task_scheme\ntask_hooks\n换饼模块"]
        task_tools["tasks/tools/\n4 个小工具执行器"]
    end

    subgraph Core["module/（无头核心层）"]
        mod_infra["基础设施\nconfig / logger\nscreen"]
        mod_svc["无头服务\nresource_sync\nupdate"]
    end

    main --> UI
    UI -->|"调用 / 注入 TaskHooks"| Tasks
    Tasks --> Core
    UI -.->|"注入 translator / stop_callback"| Core
```

各顶层目录的职责分工如下表所示。

| 目录或入口 | 职责 |
| --- | --- |
| `main.py` 与 `main_dev.py` | 设置 Windows DPI 感知，初始化日志与翻译桥接，检查单实例与管理员权限，随后创建 `QApplication` 与 `MainWindow`。 |
| `app/` | 承载主窗口、设置页、独立小工具窗口、后台 `QThread` 桥接，以及向无头层注入回调的接线代码。 |
| `tasks/` | 承载日常、领奖、狂气换体、镜牢与活动任务编排，以及 4 个小工具的无头执行器。 |
| `module/` | 承载配置、日志、窗口与截屏控制、OCR、图像识别、资源同步服务与更新检查逻辑。 |
| `utils/` | 承载无状态通用辅助类（例如 `SingletonMeta`）。 |

## 依赖规则

依赖关系严格从上往下单向流动：

- `app/` 可以导入 `tasks/`、`module/` 与 `utils/`。
- `tasks/` 可以导入 `module/` 与 `utils/`，不导入 `app/`。
- `module/`、`tasks/`、`utils/` 内的任意 Python 文件不得导入 `PySide6`、`qfluentwidgets` 或 `app`。

边界由 `tests/test_layer_boundaries.py` 通过静态 AST 扫描校验。运行 `uv run --frozen pytest tests/test_layer_boundaries.py -ra` 可随时复核全仓无违规导入。非 UI 模块需要通知界面、请求停止或翻译文案时，由 `app/` 在启动或初始化阶段通过回调函数注入。

## `app/` 目录

`app/` 负责界面展示、用户交互，以及把无头任务接入 Qt 事件循环与信号槽。

| 模块 | 职责 |
| --- | --- |
| `app/my_app.py` | `MainWindow` 主窗体、顶栏导航、系统托盘、主题与语言切换入口，以及窗口级回调接线。 |
| `app/farming_interface.py` | 主挂机页，管理任务勾选、配置页切换、右侧日志视图与主脚本启停。 |
| `app/tools_interface.py` | 小工具页卡片入口与按钮运行状态同步。 |
| `app/setting_interface.py` | 设置页，管理游戏设置、个性化、更新检查与手动资源同步入口。 |
| `app/mediator.py` | UI 内部跨组件通信的 Qt 信号中枢，仅供 `app/` 内部使用。 |
| `app/resource_sync_coordinator.py` | 启动与手动触发时的版本门禁、资源同步调度与确认弹窗状态机。 |
| `app/common/font_manager.py` | 通过 `QFontDatabase` 加载与卸载应用字体。 |
| `app/common/log_dispatcher.py` | 线程安全 `UILogDispatcher` 环形缓冲、`UILogHandler`、`attach_ui_logging()` 与 Qt 日志翻译函数。 |
| `app/workers/resource_sync.py` | `ResourceSyncWorker(QThread)` 与 `ResourceWorkerMode`，转发 `module/resource_sync/service.py` 的进度与结果。 |
| `app/workers/update.py` | `UpdateThread(QThread)`、`handle_update_status()` 与更新提示弹窗。 |
| `app/workers/script_task.py` | `my_script_task(QThread)`，在后台线程执行 `script_task()` 并在结束时发出信号。 |
| `app/tools/manager.py` | `ToolManager`、`ToolName` 与 `start()`，按工具名拉起独立工具窗口或后台线程。 |
| `app/tools/ui_style.py` | 独立小工具窗口的共享样式函数。 |
| `app/tools/enkephalin_assembly.py` | 自动体力换饼窗口 `ProductionModule`。 |
| `app/tools/infinite_battle.py` | 自动战斗窗口 `InfiniteBattles` 与热键监听。 |
| `app/tools/schemacraft.py` | 图式构筑窗口 `SchemacraftTool`。 |
| `app/tools/screenshot.py` | 一次性后台截图线程 `ScreenshotGet(QThread)`，不打开独立窗口。 |

`app/tools/__init__.py` 保持空白。调用方按需显式导入 `app.tools.manager` 或 `app.tools.ui_style`，避免读取样式函数时急切加载全部工具窗口与无头执行器。

## `tasks/` 目录

`tasks/` 包含 7 个子目录：`base`、`battle`、`daily`、`event`、`mirror`、`teams`、`tools`。所有子目录均不依赖 Qt 或 `app`。

| 模块 | 职责 |
| --- | --- |
| `tasks/base/script_task_scheme.py` | `script_task()` 主任务编排入口，依次调度日常、领奖、换饼、镜牢与收尾动作。 |
| `tasks/base/task_hooks.py` | 冻结 dataclass `TaskHooks` 及全局注册函数 `set_task_hooks()` 与 `get_task_hooks()`。 |
| `tasks/base/make_enkephalin_module.py` | 体力换饼流程与 1 分钟超时告警。 |
| `tasks/tools/enkephalin_assembly.py` | 无头自动体力换饼执行器 `ProductionRunner`。 |
| `tasks/tools/infinite_battle.py` | 无头自动战斗执行器 `InfiniteBattleRunner`。 |
| `tasks/tools/schemacraft.py` | 无头图式构筑执行器 `SchemacraftRunner`。 |
| `tasks/tools/screenshot.py` | 无头游戏窗口截图函数 `capture_game_screenshot()`。 |
| `tasks/battle/`、`tasks/daily/`、`tasks/event/`、`tasks/mirror/`、`tasks/teams/` | 各具体玩法的图像识别与操作流程。 |

## `module/` 目录

`module/` 包含 9 个子目录：`automation`、`config`、`decorator`、`game_and_screen`、`logger`、`my_error`、`ocr`、`resource_sync`、`update`。所有子目录均不依赖 Qt 或 `app`。

| 模块 | 职责 |
| --- | --- |
| `module/config/` | `Config` 单例、Pydantic schema、版本迁移与防抖落盘（`config.yaml`）。 |
| `module/logger/` | `"AALC"` logger、`Logger` 单例、`TranslationFormatter` 与轮转文件日志（`logs/debugLog.log`）。 |
| `module/game_and_screen/screen.py` | Win32 窗口尺寸、位置与全屏切换控制。 |
| `module/resource_sync/service.py` | 资源清单比对、差异计划生成与文件同步应用。 |
| `module/update/check_update.py` | MirrorChyan 与 GitHub 版本检查、测速与更新包下载解压。 |
| `module/automation/`、`module/decorator/`、`module/my_error/`、`module/ocr/` | 自动化输入封装、通用装饰器、异常定义与 OCR 引擎。 |

## 跨层回调接线

非 UI 层通过 4 处显式注入点与界面层协作。

| 注入点 | 接线位置 | 作用 |
| --- | --- | --- |
| `Logger(translator=translate_logger_message)` | `main.py` | 把 `QApplication.translate("Logger", ...)` 注入日志格式化器。 |
| `attach_ui_logging()` | `main.py` | 给 `"AALC"` logger 挂载 `UILogHandler`（`INFO` 及以上），供 `FarmingInterfaceRight` 订阅。 |
| `screen.set_stop_callback(...)` | `app/my_app.py` | 屏幕分辨率不足时通知界面停止当前脚本。 |
| `set_task_hooks(TaskHooks(...))` | `app/farming_interface.py` | 接入告警弹窗、HDR 提示、窗口抢焦请求、换饼超时停止与完成通知。 |

无头调用方未注册回调时，这些字段默认为 `None`。需要在无头模式下于超时或分辨率异常时中止流程的调用方，必须自行注入停止回调。

## 启动顺序约束

`main.py` 按以下顺序完成初始化：

1. 清理 `SSLKEYLOGFILE`，切换当前工作目录，并设置 Windows DPI 感知。
2. 导入 `app.common.log_dispatcher`、`module.logger` 与 `module.logger.my_log`。
3. 调用 `Logger(translator=translate_logger_message)` 与 `attach_ui_logging()`，先给 `"AALC"` 挂载控制台、文件与 UI 三个 handler。
4. 导入 `app.language_manager`、`app.my_app` 与 `module.config`，触发 `config.yaml` 加载。

`app/__init__.py` 不得在顶层导入 `module.config`。Python 导入任意 `app.*` 子模块都会先执行 `app/__init__.py`。若 `app/__init__.py` 提前加载配置，配置升级提示与空配置告警会在日志 handler 挂载前发出并丢失。该顺序由 `tests/test_startup_logging.py` 校验，详见 [测试指南](testing.md)。

## 翻译与打包边界

- `i18n/myapp_en.ts` 通过 `pyproject.toml` 中的 `[tool.pyside6-project].files` 提取文案。新增或移动包含 `tr()` 或 `QT_TRANSLATE_NOOP()` 的文件时，同步更新该列表并运行 `uv run --frozen pyside6-project lupdate` 核对条目。
- `ProductionModule`（`app/tools/enkephalin_assembly.py`）、`UpdateThread`（`app/workers/update.py`）与 `"Logger"`（`app/common/log_dispatcher.py`）保留既有翻译上下文名，与 `i18n/myapp_en.ts` 保持一致。
- `i18n/*.qm` 不入库。源码运行需要切换英文界面时，先运行 `uv run --frozen python scripts/translation_files_compile.py`。
