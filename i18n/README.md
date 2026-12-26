# 界面翻译维护

AALC 使用 Qt 的 TS/QM 翻译文件，由 `app/language_manager.py` 加载并切换语言。中文原文写在代码中，英文译文维护在 `i18n/myapp_en.ts`；没有加载对应译文时显示原文。

## 编写文案

Qt 组件使用 `self.tr("中文原文")`，翻译上下文与组件类名一致，例如 `DesktopTwinDialog` 和 `TwinPasswordDialog`。普通函数或非 QObject 类使用明确的上下文：

```python
QCoreApplication.translate("DesktopTwinCredentials", "请输入 Windows 账户密码")
QCoreApplication.translate("TwinAuthPolicy", "恢复记录有误，请在 Windows 安全策略中检查账户验证设置。")
```

为使 `pyside6-lupdate` 正确提取上下文和原文，调用中使用字符串字面量，不再通过桌面分身专用的 `tr()` / `tn()` 包装。模块级数据常量可以用 `QT_TRANSLATE_NOOP` 标记，显示时再用同一上下文翻译；该标记本身不翻译文本，不要放进函数或嵌套在翻译调用中。

变量在翻译之后填入，不能把 f-string、拼接结果或 `.format()` 的结果传给翻译函数：

```python
self.tr("分身连接失败（RDP {code}）").format(code=rdp_code)
```

需要复数时使用 Qt 的 `%n` 和 `n` 参数，例如 `self.tr("剩余 %n 项任务", None, count)`，并在 TS 中维护 `numerus` 译文；Qt 不使用 gettext 的 `singular, plural, n` 接口。

## 切换语言

持续存在的窗口实现 `retranslateUi()`，在控件和状态初始化后调用一次，并通过 `LanguageManager().register_component(self)` 注册。该方法更新标题、按钮、标签、占位文字和提示，不清空输入、不改变连接或凭据状态。

桌面分身控制窗口关闭后会保留并复用，隐藏时继续保持注册；一次性的凭据对话框在 `done()` 中注销。系统异常的详细内容保留产生时的原始文本。

## 更新与验证

1. 将包含翻译调用的源文件登记在 `pyproject.toml` 的 `[tool.pyside6-project].files` 中。
2. 在项目根目录执行 `uv run python scripts/translation_files_build.py`，更新 TS 的上下文、原文和行号。
3. 补齐 `i18n/myapp_en.ts` 的英文译文，保留 `{code}` 等占位符；不要留下空译文或 `type="unfinished"`。
4. 执行 `uv run python scripts/translation_files_compile.py` 编译 QM，再检查中英文切换。QM 是本地生成文件，不提交到 Git。
5. 执行 `uv run pytest tests/test_ui_conventions.py tests/unit/test_desktop_twin_localization.py`，验证项目翻译约定、桌面分身的提取上下文和运行时切换。

`assets/config/desktop_twin_help.txt` 是独立的中文排查说明，由系统程序打开，不在 Qt 的翻译提取范围内。
