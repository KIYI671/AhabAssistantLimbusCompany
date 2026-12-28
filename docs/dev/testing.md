# 测试指南

编写测试与审查测试的规则。分层规则见 [架构边界与不变量](architecture.md)，环境与翻译脚本见 [开发指南](../../assets/doc/zh/develop_guide.md)，UI 规范与白名单说明见 [UI 组件开发说明](../../assets/doc/zh/ui_components.md)。

## 测什么与留什么

- **证明不等于永久测试。** 每次修复都需要本地验证证据，包括复现命令、临时测试、离屏运行记录或实机日志。临时验证与 TDD 过程测试在提交前删除，除非满足下面的保留门槛。窄修复不新增测试是正常且预期的结果。
- **保留门槛。** 只有同时满足以下两条才提交新测试或新参数行：
  1. 能抓到现有类型注解、Pydantic schema、lint 和已有测试会漏掉的真实回归。
  2. 普通用户会遇到且需要立刻修复，或涉及高风险区域，包括配置读写与迁移、启动初始化与日志顺序、分层边界、翻译编译与一致性、资源同步与跨平台路径处理。
- **不要提交。** schema 或 lint 已经保证的规则、琐碎逻辑、只检查回调是否被调用的 mock 镜像、用 `monkeypatch` 或手写假对象拼出来的内部测试、绑定具体控件类型或嵌套层级的 UI 布局测试、纯外观或文案微调，以及走同一分支的重复参数用例。
- **先扩展再新建。** 已有测试文件或参数表覆盖同类行为时，直接追加一行，不为一个小缺陷单独建新测试文件。在能复现 `main` 失败的最低层测一次，不跨层重复测。
- **审查测试时。** 要求补测试的一方必须指明未来可能发生的真实回归以及现有检查为何漏掉它。发现不符合上述门槛的新测试，直接要求删除、合并进已有参数表，或从界面测试下沉到纯逻辑层。

## 真实依赖优先，不打猴子补丁

默认使用真实依赖，不把 mock、fake 或 `monkeypatch` 当成写测试的默认手段。

- **文件系统与配置。** 使用 pytest 的 `tmp_path` 复制真实 `assets/config/` 与 `config.yaml`，不 mock `open()`、文件路径或 `logging`。
- **进程与导入顺序。** 用 `subprocess.run([sys.executable, ...])` 启动干净子进程验证单例初始化和导入副作用，不用 `monkeypatch` 篡改 `sys.modules` 或模块级全局变量。
- **网络与外部边界。** 需要验证下载或更新链路时，优先启本机临时 HTTP 服务跑真实请求和真实解包，不 mock `requests` 返回假响应。
- **需要隔离时改接口，不打补丁。** 依赖外部能力的代码通过显式参数或可注入回调解耦，例如 `TaskHooks`、`screen.set_stop_callback`、`Logger(translator=...)` 与 `update()` 的回调参数。不要用 `monkeypatch` 改写内部私有函数、不要用手写假对象替代真实组件、不要用 `MagicMock` 断言内部调用次数或参数。
- **保持确定性。** 不写条件分支断言，不依赖固定 `sleep`、真实外网接口、系统时间差或本机运行中的游戏窗口。测试偶发失败必须查清原因并修复，不靠重试掩盖。

## 本地检查与环境约束

在仓库根目录通过 `uv` 运行与 CI 一致的检查：

```powershell
uv run --frozen python scripts/check_ruff.py
uv run --frozen pytest -ra
```

无桌面显示环境下运行涉及 Qt 控件的测试时，先设 `$env:QT_QPA_PLATFORM = "offscreen"`。检查改动文件格式时运行 `uv run --frozen ruff format --check <paths>`。

遵守以下四项仓库约束：

- **白名单只减不增。** `scripts/check_ruff.py` 与 `tests/test_ui_conventions.py` 维护历史白名单。清理或移走白名单内的历史文件后，必须删除对应条目，否则 CI 会失败。不得往白名单追加新改动引入的违规项。
- **工作目录隔离。** 涉及读写配置或日志的测试必须把工作目录切到 `tmp_path`，禁止直接以仓库根目录运行而污染 `./config.yaml` 与 `./logs/debugLog.log`。
- **Windows 跨盘符路径。** GitHub Actions Windows runner 将代码检出在 `D:` 盘，而 `tmp_path` 位于 `C:` 盘。任何计算相对路径的代码必须容错 `os.path.relpath` 抛出的 `ValueError`。
- **翻译校验与编译。** `pyside6-project lupdate` 会按修改时间跳过较新的 `i18n/myapp_en.ts`。强制全量核对时直接运行 `pyside6-lupdate` 或按 [开发指南](../../assets/doc/zh/develop_guide.md) 执行脚本，核对后用 `git checkout -- i18n/myapp_en.ts` 还原。断言英文界面文案前，先运行 `uv run --frozen python scripts/translation_files_compile.py` 生成被忽略的 `i18n/*.qm`。
