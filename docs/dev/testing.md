# 测试指南

本指南说明如何在本地运行 AALC 测试、隔离配置与日志副作用，以及按仓库边界编写新测试。分层规则与回调注入点见 [架构参考](architecture.md)。

## 运行测试与检查

所有命令在仓库根目录执行，使用 `uv` 与 `uv.lock` 锁定的依赖环境。

运行全量测试：

```powershell
uv run --frozen pytest -ra
```

运行单个测试文件：

```powershell
uv run --frozen pytest tests/test_layer_boundaries.py -ra
```

在无桌面显示环境下运行涉及 Qt 控件的测试时，先设置离屏平台变量再启动 pytest：

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
uv run --frozen pytest -ra
```

对改动过的 Python 文件运行代码规范与格式检查：

```powershell
uv run --frozen ruff check <paths>
uv run --frozen ruff format --check <paths>
```

校验 Qt 翻译源文案提取结果（确认无异常后还原 `i18n/myapp_en.ts`）：

```powershell
uv run --frozen pyside6-project lupdate
git checkout -- i18n/myapp_en.ts
```

## 现有测试套件

| 测试文件 | 覆盖内容 |
| --- | --- |
| `tests/test_layer_boundaries.py` | 静态 AST 契约检查，确认 `module/`、`tasks/`、`utils/` 不导入 `PySide6`、`qfluentwidgets` 或 `app`。 |
| `tests/test_startup_logging.py` | 隔离子进程回归测试，验证启动阶段的配置升级与空配置告警同时写入 `logs/debugLog.log` 和 UI 日志队列。 |
| `tests/unit/module/logger/test_import_behavior.py` | 验证导入 `module.logger` 不拉起 Qt，以及 Windows 跨盘符日志路径的格式化回归。 |
| `tests/test_config_schema.py` | 校验默认配置 schema 与序列化行为。 |
| `tests/test_theme_pack_catalog.py` | 校验镜牢主题包目录解析与数据一致性。 |

## 哪些测试该进仓库

保持测试套件精简，只向 `tests/` 提交三类长期有效的测试：

1. 架构契约与仓库级不变量，例如禁止无头层导入 `PySide6` 或 `app`。
2. 真实业务场景，从公开入口验证用户或调用方可观察到的结果。
3. 真实发生过的缺陷回归，用最小复现锁定已经踩过的边界故障。

开发或重构过程中为了辅助拆分而写的临时单元测试与 TDD 过程脚手架，在任务完成后直接删除，不要一起提交进 `tests/`。不要为了提高覆盖率按源码目录机械补齐细碎单测，避免测试套件随内部重构频繁误报而膨胀。

判断一条测试是否值得保留：如果改写内部实现（调整类名、拆分文件、调整内部调用链），但对外行为与分层规则保持不变，测试就不应该失败。会跟着内部重构误报的测试属于脚手架，提 PR 前清理掉，或改写为面向外部行为的最小回归。

## 编写原则

- 把跨模块契约、业务场景与回归测试放在 `tests/` 根目录，尽量不新增镜像源码路径的细碎单元测试。
- 断言公开接口、落盘文件或日志输出的可观察结果，不绑定私有属性、内部辅助函数或调用次数。
- 优先使用真实临时目录与可注入回调（`TaskHooks`、`screen.set_stop_callback`、`Logger(translator=...)`），不轻易 mock `open()`、`logging` 或 Qt 信号。
- 无头模块测试不导入 `PySide6` 或 `app`，保持结果确定，不依赖固定 `sleep`、真实外网接口或本机游戏窗口。

## 隔离与 Windows CI 约束

编写涉及配置、日志、导入顺序或界面的测试时，需要遵守四项环境约束：

- 测试读写配置或日志时，把工作目录切到 pytest 提供的 `tmp_path`，并将 `assets/config/` 复制到 `tmp_path / "assets" / "config"`。直接以仓库根目录运行会改写开发者的 `./config.yaml` 与 `./logs/debugLog.log`。
- 计算源码相对路径时，必须容错 Windows 跨盘符 `ValueError`。GitHub Actions Windows runner 将代码检出在 `D:` 盘，而 `tmp_path` 位于 `C:` 盘，两者直接调用 `os.path.relpath` 会抛出异常。
- 验证模块导入副作用或启动顺序时，通过 `subprocess.run([sys.executable, ...])` 在干净子进程中执行。Python 会缓存 `sys.modules`，且 `Logger` 与 `Config` 为进程内单例。
- 启动 `MainWindow` 做界面验证时，先拦截外发 HTTP 请求，避免触发真实 GitHub 与 Gitee 更新或公告拉取。若需断言英文界面文案，先运行 `uv run --frozen python scripts/translation_files_compile.py` 生成被 `.gitignore` 忽略的 `i18n/*.qm`。
