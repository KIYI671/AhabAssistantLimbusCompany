# 架构边界与不变量

AhabAssistantLimbusCompany 将界面代码留在 `app/`，把自动化、配置、日志和任务逻辑留在不依赖 Qt 的底层目录。修改或新增模块前先确认归属边界，UI 主题与 Qt 翻译规则见 [UI 组件开发说明](../../assets/doc/zh/ui_components.md)，测试门槛与校验见 [测试指南](testing.md)。

## 归属边界

- **`app/`。** 负责主窗口、设置页、独立小工具窗口、`QThread` 封装、Qt 信号与翻译桥接。`app/` 可以导入 `tasks/`、`module/` 和 `utils/`。
- **`tasks/`。** 负责日常、镜牢、活动编排以及独立小工具的不含界面逻辑。`tasks/` 可以导入 `module/` 和 `utils/`，不得导入 `app/`、`PySide6` 或 `qfluentwidgets`。
- **`module/` 与 `utils/`。** 负责配置、日志、窗口控制、OCR、资源同步和更新检查。不得导入 `app/`、`PySide6` 或 `qfluentwidgets`。
- **`app/common/theme.py`。** 负责主题色板、间距、圆角与字号 token。不得导入 `app`、`tasks` 或 `module`。

分层禁令由 `tests/test_layer_boundaries.py` 通过静态 AST 校验，`app/common/theme.py` 的反向依赖禁令由 `tests/test_ui_conventions.py` 校验。

## 跨层通信与回调

`app/mediator.py` 仅用于 `app/` 内部跨页面通信。底层模块不得导入 `mediator` 或任何 Qt 对象。

非界面层需要通知界面、汇报进度、翻译日志或请求停止时，只接收由 `app/` 传入的回调函数：

- **进程级回调。** 在启动或主窗口初始化时注册一次。`main.py` 注册 `Logger(translator=translate_logger_message)` 和 `attach_ui_logging()`，`app/my_app.py` 注册 `screen.set_stop_callback()`，`app/farming_interface.py` 注册 `set_task_hooks(TaskHooks(...))`。
- **任务级回调。** 在创建单次运行实例时传入。`app/workers/update.py` 向 `module/update/check_update.py` 的 `update()` 传入 `on_progress`、`on_download_complete` 与 `on_download_finished`，`app/workers/resource_sync.py` 转发 `ResourceSyncService` 进度，`app/tools/` 窗口向 `tasks/tools/` 传入状态回调。

未注册回调时，这些字段默认为 `None`。底层模块在脱离界面运行时不得弹框，也不得擅自终止进程。需要超时或分辨率异常中止时，由调用方自行传入停止回调。

## 启动顺序与模块加载

- `app/__init__.py` 不得在顶层导入 `module.config`。Python 导入任意 `app.*` 子模块都会先执行 `app/__init__.py`。如果它提前加载配置，`main.py` 导入 `app.common.log_dispatcher` 时就会在日志 handler 挂载前触发 `config.yaml` 加载，导致配置升级提示和空配置警告从 `logs/debugLog.log` 与界面日志栏同时丢失。该顺序由 `tests/test_startup_logging.py` 回归校验。
- `main.py` 必须先完成 `SSLKEYLOGFILE` 清理、工作目录切换、Windows DPI 感知、`Logger(translator=translate_logger_message)` 与 `attach_ui_logging()`，随后再导入 `app.language_manager`、`app.my_app` 与 `module.config`。
- `app/tools/__init__.py` 必须保持空白。调用方按需直接导入 `app.tools.manager` 或 `app.tools.ui_style`，避免只取样式函数时级联加载全部小工具窗口与 OCR 模块。

## 翻译与打包边界

- `i18n/myapp_en.ts` 按类名或显式上下文匹配译文。`ProductionModule`、`UpdateThread` 与 `"Logger"` 必须保留既有上下文名，重命名或搬迁文件时不得破坏已有译文映射。
- 新增或移动包含 `tr()`、`QCoreApplication.translate()` 或 `QT_TRANSLATE_NOOP()` 的文件时，必须同步更新 `pyproject.toml` 的 `[tool.pyside6-project].files`。列表同步、`i18n/myapp_en.ts` 无未完成条目与 `pyside6-lrelease` 编译均由 `tests/test_ui_conventions.py` 校验。
- `i18n/*.qm` 为编译产物，不提交进仓库。本地开发与翻译命令见 [开发指南](../../assets/doc/zh/develop_guide.md)。
