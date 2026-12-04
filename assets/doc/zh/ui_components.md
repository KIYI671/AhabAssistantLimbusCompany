# UI 组件开发说明

本文档整理当前项目中常用 UI 组件的分层、配置绑定、样式与翻译约定。新增或调整界面时，优先复用现有组件和模式。

## UI 架构层次

当前 UI 不是单纯的 `PySide6 + qfluentwidgets`，而是由几层共同组成：

- `PySide6`：窗口、布局、信号槽、线程、托盘、翻译和自绘等 Qt 基础能力。
- `qfluentwidgets`：Fluent 风格控件、设置卡片、导航、弹窗、进度环和主题系统。
- `qframelesswindow`：无边框窗口、标题栏和无边框弹窗。
- `app/base_tools.py`：复选框、下拉框、按钮、标签等基础控件。
- `app/base_combination.py`：设置卡片、队伍选择、进度条等组合控件。
- `app/card/messagebox_custom.py`：确认框、警告框、更新弹窗、输入弹窗和提示条。
- `app/custom_pivot.py`：顶部 `Pivot` 导航和选中指示器。
- `app/starlight_bonus.py`：开局星光按钮、等级选择器和 Tooltip。
- `app/my_app.py`：主窗口、顶层页面切换、托盘、公告和更新进度。
- `app/farming_interface.py`：主功能页、任务开关、任务配置页、日志栏和脚本启停。
- `app/page_card.py`：窗口设置、日常、奖励、狂气换体、镜牢和帮助文档页面。
- `app/setting_interface.py`：游戏、模拟器、定时执行、个性化、更新、日志和关于设置。
- `app/team_setting_card.py`：镜牢队伍、罪人选择、体系、商店策略、星光加成和统计信息。
- `app/tools_interface.py`：自动战斗、自动换饼、截图等小工具入口。
- UI 服务层：`cfg` 配置读写、`mediator` 跨页面信号、`LanguageManager` 运行时翻译、`app/common/theme.py` 主题配色表、`app/common/ui_config.py` 遗留主题 QSS，以及日志分发、Windows Toast、全局快捷键等桌面交互。

## 主题配色表（`app/common/theme.py`）

- **按用途取色（semantic token）**：手写 `QPainter` 绘制与动态样式统一通过 `theme_palette()` 获取颜色，不要在控件里散落 `isDarkTheme()` 加 hard coded 黑白或 alpha 值。`ThemePalette` 共 14 个字段，按用途分组：
  - 文字：`text_primary`（正文、标题、选中项）、`text_secondary`（次要文字、未选中的导航项）、`text_muted`（提示、占位文字）。
  - 图标：`icon_secondary`（次要图标）。
  - 底色：`window`（窗口与页面背景）、`surface`（输入框、卡片等控件底色）、`surface_subtle`（侧边栏、标题栏、底部按钮区、浮层）。
  - 填充：`fill_subtle`（静止状态的浅底）、`fill_hover`（悬停）、`fill_selected`（选中、按下）。
  - 线条：`divider`（区域分隔线、卡片描边）、`border`（控件边框）、`border_strong`（需要明显可见的边框）。
  - 状态色：`attention`（警告、错误文字）。
- **QSS 写法约定**：
  - 优先直接使用 `qfluentwidgets` 现成组件或可复用控件，能不写 QSS 就不写。
  - 自定义控件确需局部 QSS 时，样式放在控件自身文件里，用 `render_qss()` / `render_qss_pair()`（基于 `string.Template` 的 `$border`、`$window` 等占位符）维护单份模板，不再写浅色/深色两份字典，也不要再往 `app/common/ui_config.py` 新增 `*_qss` 或 `*_STYLES`。
- **强调色（accent）与辅助函数**：
  - 强调色统一用 `qfluentwidgets.themeColor()`。
  - 强调色底上的前景色用 `on_accent()`，按 W3C WCAG 2.x 对比度自动选黑色或白色。
  - 柔和强调底色用 `accent_tint()`。
  - 浅一些的强调色用 `accent_tone(AccentTone.SOFT)`（强调色占 60%，其余混白色）或 `accent_tone(AccentTone.PALE)`（占 30%）。不用 `ThemeColor.LIGHT_1/2/3`：浅色主题下它们只把亮度乘 1.05，深红强调色看不出区别。
  - 拼接单个 QSS 颜色用 `qss_color()`（不透明返回 `#RRGGBB`，半透明返回 `#AARRGGBB`）。
- **帮助页 Markdown 样式**：`assets/styles/github-markdown-{light,dark}.css` 是生成的，不要直接改。改样式改 `scripts/github_markdown.template.css`；改完运行 `uv run python scripts/update_github_markdown_css.py`，它按 CSS 第一行记的 github-markdown-css 版本重新生成；加 `--latest` 改用 npm 上的最新版。
- **实例隔离**：`theme_palette()` 每次调用都返回新对象，避免调用方 `QColor.setAlpha()` 改坏共享实例。
- **主题切换响应**：
  - 手写 `QPainter` 控件在 `paintEvent()` / `paint()` 中现取 `theme_palette()` 和 `themeColor()`。
  - 使用 `setCustomStyleSheet()` 的控件直接用 `--ThemeColorPrimary`。
  - 直接调用 `setStyleSheet()` 的控件需要同时连接 `qconfig.themeChanged` 和 `qconfig.themeColorChanged`。

## 间距、圆角与字号（`app/common/theme.py`）

- **间距 `Spacing`**：按 4px 网格取值，`XS=4`、`S=8`、`M=12`、`L=16`、`XL=24`、`XXL=32`。常见搭配：
  - 同组控件之间（按钮组、导航项、表单行）：`XS` 或 `S`。
  - 卡片、面板内边距：`M` 或 `L`。
  - 页面边距、分组之间：`XL` 或 `XXL`。
- **圆角 `Radius`**：与 `qfluentwidgets` 自带控件保持一致，只分三档：
  - `SMALL=4`：徽章、标签、Tooltip 等小元素。
  - `CONTROL=5`：按钮、输入框、分段控件、普通卡片（同 `PushButton`、`LineEdit`、`CardWidget`）。
  - `OVERLAY=8`：弹窗、Flyout、浮层面板、悬浮卡片（同 `ElevatedCardWidget`、`Flyout`）。
- **字号 `FontSize`**（px）：`CAPTION=12`、`BODY=14`、`BODY_LARGE=16`、`SUBTITLE=20`、`TITLE=28`。`CAPTION`、`BODY`、`SUBTITLE`、`TITLE` 和 qfluentwidgets 的同名 Label 一致；`BODY_LARGE` 用于正文偏大场景。代码里不写裸的字号数字，用 `setFont(widget, FontSize.BODY_LARGE)` 或 `getFont(FontSize.BODY)`。
- **Python 布局与自绘**：`Spacing`、`Radius`、`FontSize` 是 `IntEnum`，可直接传给 Qt：

  ```python
  layout.setSpacing(Spacing.S)
  layout.setContentsMargins(Spacing.L, Spacing.M, Spacing.L, Spacing.M)
  painter.drawRoundedRect(rect, Radius.CONTROL, Radius.CONTROL)
  ```

- **QSS 模板**：`render_qss()` / `render_qss_pair()` 默认提供 `$spacing_xs` … `$spacing_xxl`、`$radius_small`、`$radius_control`、`$radius_overlay` 与 `$font_caption` … `$font_title`（已带 `px` 单位），与配色占位符一起使用；个别控件需要特殊值时，用同名关键字参数覆盖（如 `radius_control="0px"`）：

  ```python
  QSS = """
      #panel {
          background: $surface;
          border: 1px solid $divider;
          border-radius: $radius_overlay;
          padding: $spacing_m $spacing_l;
      }
  """
  light_qss, dark_qss = render_qss_pair(QSS)
  ```

- 新代码不要再写 `6px`、`10px` 这类网格外的数值；确实需要时（如 1px 描边、指示条高度）可以直接写，不必强行套用 token。

## Qt / PySide6 i18n 约定

- **静态表与常量**：静态映射表、常量定义处用 `QT_TRANSLATE_NOOP("FixedContext", "原文")`，取值处用 `QCoreApplication.translate(CONTEXT, text)`。
- **即时文案与 `retranslateUi()`**：直接写 `QCoreApplication.translate("FixedContext", "原文")`。context 和原文都必须是字符串字面量，否则 `pyside6-lupdate` 会漏提；不要自定义 `tr()` wrapper，也不要写 `tr(QT_TRANSLATE_NOOP(...))`。
- **复数与插值**：复数用 `self.tr("%n 次", "", n)` 或 4 参 `QCoreApplication.translate("FixedContext", "%n 次", "", n)`（保留第 3 参 `disambiguation`）；带变量时先翻译再 `.format()`，不用 f-string。
- **避免错误用法**：不要覆写 `tr()`（会破坏复数和 MRO context 查找）；不要对外部对象写 `self._window.tr(...)`（`pyside6-lupdate` 会把 `self._window` 当作 context）。
- **语言切换触发**：新控件覆写 `changeEvent()`，监听 `QEvent.Type.LanguageChange` 调用 `self.retranslateUi()`（并在构造或填数据时先调一次），不再向 `LanguageManager` 注册，也不由父控件手动递归调用；每个控件只保留单一触发源。老控件继续由 `LanguageManager` 驱动，平滑共存（参考 `app/widget/setting_nav.py`）。
- **可复用控件**：新控件由调用方翻译后传入文本（如 `set_text()`）；现有 `Base*`、`LabelWith*`、`SettingCard` 保持原类名与接口，避免破坏 `i18n/myapp_en.ts` 中已有的 context。

## CI 规范检查与历史白名单

- `tests/test_ui_conventions.py`（随 `uv run pytest -ra` 执行）校验主题配色表、i18n 写法、`pyproject.toml` 登记同步、`i18n/myapp_en.ts` 完整性以及 `ui_config.py` 样式冻结。
- `scripts/check_ruff.py`（随 CI `Run ruff` 执行）校验全仓 `ruff` 规范。
- 尚未重构的历史文件暂时列在两处文件的只减不增白名单中；后续重构清理完任意老文件后，需将其从白名单中移除（CI 也会在检测到白名单项已干净时提醒删除）。
