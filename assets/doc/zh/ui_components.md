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
  - 底色：`window`（窗口与页面背景）、`surface`（输入框、卡片等控件底色）、`surface_subtle`（侧边栏、底部按钮区、浮层）。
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
- **实例隔离**：`theme_palette()` 每次调用都返回新对象，避免调用方 `QColor.setAlpha()` 改坏共享实例。
- **主题切换响应**：
  - 手写 `QPainter` 控件在 `paintEvent()` / `paint()` 中现取 `theme_palette()` 和 `themeColor()`。
  - 使用 `setCustomStyleSheet()` 的控件直接用 `--ThemeColorPrimary`。
  - 直接调用 `setStyleSheet()` 的控件需要同时连接 `qconfig.themeChanged` 和 `qconfig.themeColorChanged`。

## 优先用 qfluentwidgets 现成组件

本项目对控件外观没有像素级要求。`qfluentwidgets` 有对应组件时直接用，和手写样式差几个像素、字号或字重不同都可以接受，不为了还原旧外观再写 QSS。

### 常用 `qfluentwidgets` 组件速查（基于 1.9.1）

新增页面或弹窗前，先按类别查下表选用现成组件，再看项目已有封装：

| 类别 | 常用组件 | 适用场景与注意事项 |
| --- | --- | --- |
| 文字与图标 | `CaptionLabel` (12px)、`BodyLabel` (14px)、`StrongBodyLabel` (14px 加粗)、`SubtitleLabel` (20px)、`TitleLabel` (28px)、`HyperlinkLabel`、`IconWidget`、`FluentIcon` | 颜色用 `setTextColor(light, dark)`；需要随主题或强调色动态变色的图标用项目封装的 `LiveColoredIcon`，不用创建时写死颜色的 `ColoredFluentIcon`。 |
| 按钮与菜单 | `PushButton`、`PrimaryPushButton`、`ToolButton`、`TransparentToolButton`、`DropDownPushButton`、`SplitToolButton`、`TogglePushButton`、`RoundMenu` + `Action` | 主操作用 `PrimaryPushButton`；只需图标变色而不要铺满强调色底的切换用项目封装的 `AccentIconToggleButton`；菜单外部点击关闭可参考 `TrayRoundMenu`。 |
| 输入与选择 | `LineEdit`、`SearchLineEdit`、`PasswordLineEdit`、`SpinBox`、`DoubleSpinBox`、`CheckBox`、`RadioButton`、`SwitchButton`、`ComboBox`、`EditableComboBox`、`Slider` | `SwitchButton` 必须显式调用 `setOnText()` / `setOffText()`（项目未装 `FluentTranslator`），取文案用 `getText()`；往空 `ComboBox` 添加第一项会自动选中并发 `currentIndexChanged`，绑定配置时监听 `activated`。 |
| 多行文本与富文本 | `PlainTextEdit`、`TextEdit`、`TextBrowser` | 日志等纯文本用 `PlainTextEdit` + `appendPlainText()` + `setMaximumBlockCount()`；只读富文本（帮助页、公告正文）用 `TextBrowser` 配 `FLAT_TEXT_BROWSER_QSS` 和 `layer.hide()`，滚动留白用 `document().setDocumentMargin()`。 |
| 日期与时间 | `CalendarPicker`、`FastCalendarPicker`、`DatePicker`、`ZhDatePicker`、`TimePicker`、`AMTimePicker` | 日期+时间组合参考 `MessageBoxDate`（`CalendarPicker` + `TimePicker`），不再手写 `DateTimeEdit`。 |
| 容器、卡片与列表 | `SimpleCardWidget`、`CardWidget`、`ElevatedCardWidget`、`HeaderCardWidget`、`ScrollArea`、`SmoothScrollArea`、`ListWidget`、`TableWidget`、`TreeWidget`、`HorizontalSeparator`、`VerticalSeparator`、`ExpandLayout`、`FlowLayout` | 静态分组框用 `SimpleCardWidget`，可点击卡片用 `CardWidget`，浮层感卡片用 `ElevatedCardWidget`；`ScrollArea` 统一调 `enableTransparentBackground()`；`ListWidget` 的 delegate 只认每行自己的字体（默认 13px、行高 35px），改字号须对每行 `item.setFont(getFont(...))`。 |
| 设置卡片 | `SettingCardGroup`、`SettingCard`、`PushSettingCard`、`PrimaryPushSettingCard`、`ExpandSettingCard`、`ExpandGroupSettingCard`、`ComboBoxSettingCard`、`OptionsSettingCard`、`RangeSettingCard`、`ColorSettingCard`、`HyperlinkCard` | 不要直接用 `SwitchSettingCard`：切换时会把文案重置成 `On`/`Off`，中文界面改用自定义设置卡包 `SwitchButton`；设置卡按钮临时高亮可 `setObjectName("primaryButton")`。 |
| 导航与窗口 | `FluentTitleBar`、`Pivot`、`SegmentedWidget`、`BreadcrumbBar`、`TabBar`、`PopUpAniStackedWidget`、`OpacityAniStackedWidget` | `FluentTitleBar` 图标贴在 x=0，配合 `setFixedHeight(32)` 与 `hBoxLayout.insertSpacing(0, ...)` 对齐内容区；全宽指示条用项目封装的 `FullWidthPivot` / `FullWidthSegmentedWidget`。 |
| 弹窗、提示与进度 | `MessageBox`、`MessageBoxBase`、`InfoBar`、`Flyout`、`FlyoutViewBase`、`TeachingTip`、`PopupTeachingTip`、`ToolTipFilter`、`ProgressBar`、`IndeterminateProgressBar`、`ProgressRing`、`IndeterminateProgressRing`、`StateToolTip`、`InfoBadge` | 自定义模态框继承 `MessageBoxBase`（见 `app/card/messagebox_custom.py`）；轻量非阻塞通知用 `InfoBar`；悬停提示默认只调 `setToolTip()`（主窗口已全局安装 `install_fluent_tooltips()`），自定义延迟时使用 `ToolTipFilter(..., position=ToolTipPosition.TOP)`。 |

### 项目封装与替换对照

| 需求 | 用这个 | 不要这样写 |
| --- | --- | --- |
| 窗口标题栏 | `FluentTitleBar`（主窗口和公告窗口设 `setFixedHeight(32)`；它的图标贴在 x=0，用 `titleBar.hBoxLayout.insertSpacing(0, ...)` 留出左边距） | `StandardTitleBar` 加手写标题文字 QSS |
| 带边框的分组框、行 | `SimpleCardWidget`；需要内边距用 `setContentsMargins()` | `QFrame` 加 `border` / `border-radius` QSS |
| 列表、侧边导航 | `ListWidget`（自带平滑滚动、圆角选中底色和强调色指示条；delegate 只认每一行自己的字体，没设就画 13px，对列表 `setFont()` 不起作用；要改字号就对每个 item `item.setFont(getFont(px))`，设置页导航 16px、公告列表 14px） | `QListWidget` 或可勾选 `QPushButton` 加 hover/selected QSS |
| 顶部 Tab | `Pivot`（`FullWidthPivot` 只自绘全宽指示条和底部分割线） | 自定义 `PivotItem` 加文字颜色 QSS |
| 按钮 | `PushButton`、`PrimaryPushButton` | `QPushButton` 加 QSS |
| 文字 | `CaptionLabel`（12px）、`BodyLabel`（14px）、`StrongBodyLabel`（14px 加粗）、`SubtitleLabel`（20px）、`TitleLabel`（28px）；颜色用 `setTextColor(light, dark)` | `QLabel` 加 `font-size` / `color` QSS，或 `setFont(QFont("Microsoft YaHei", ...))` |
| 页面滚动区 | `ScrollArea` 加 `enableTransparentBackground()` | 给滚动区和内容控件写 `background: transparent` |
| 只读富文本（帮助页、公告正文） | `TextBrowser` 加 `FLAT_TEXT_BROWSER_QSS`（`app/common/theme.py`，已清掉默认底色、边框和 QSS `padding`）和 `layer.hide()`，自带平滑滚动和 Fluent 滚动条；留白走 `document().setDocumentMargin()` | 原生 `QTextBrowser` 手写颜色 QSS 再挂 `SmoothScrollDelegate` |
| 日志等纯文本输出 | `PlainTextEdit` 加 `appendPlainText()`，用 `setMaximumBlockCount()` 限制行数 | `TextEdit.append()`（会把形似 HTML 的行当富文本显示） |
| 分段切换 | `SegmentedWidget`（`FullWidthSegmentedWidget` 只把自带的短指示条换成铺满整个选项的，和顶部 Tab 一样；高 40px，文字到底块顶边和到指示条一样远。改 `SegmentedItem` 的 padding 时 QSS 选择器要带 `[isSelected=true]` / `[isSelected=false]`，否则会被 `pivot.qss` 里带属性的同名规则盖掉） | 子类化后用 QSS 隐藏自带绘制再手绘 |
| 设置卡按钮临时变成强调色（如工具运行中） | `button.setObjectName("primaryButton")`，样式来自 qfluentwidgets 的 `setting_card.qss` | 自定义属性加 QSS |
| 设置卡按钮旁的只读值 | `BasePushSettingCard.add_value_box()` | 直接插入 `LineEdit`（固定 33px，和按钮不一样高） |
| 选中时只变色的图标按钮（如一键长草的齿轮） | `AccentIconToggleButton`（`app/base_tools.py`，透明底，选中时图标换成 `themeColor()`） | `ToggleToolButton` / `TransparentToggleToolButton`（选中时铺满强调色底） |
| 设置齿轮 | `AppIcons.SETTING`（空心）配 `use_gear_icon(button)`（`app/base_tools.py`）：平时画 `icon_secondary` 灰色空心，悬停时画 `themeColor()` 色的空心，选中时画 `themeColor()` 色的实心（悬停时不变），图标 22px，齿轮约 18px，和 CheckBox 勾选框一样大；`ToSettingButton`、`ChangePageButton`、`SettingTeamsButton` 默认已用 | `FIF.SETTING`（没有对应的实心版），或 16px 版 svg 放大（线条偏粗） |
| 带标签的输入框（上标签下输入） | `LabelWithComboBox`、`LabelWithSpinBox`：外边距都是 0，输入框左右边缘和同一列的其他输入框对齐 | 在外层布局里保留 Qt 默认的 ~9px 外边距 |
| 跟随主题现取颜色的图标 | `LiveColoredIcon(icon, lambda: 颜色)`（`app/common/icons.py`），每次绘制时取颜色 | `ColoredFluentIcon`（颜色在创建时固定，切换主题或强调色后不更新） |
| 整行悬停高亮的列表行（如一键长草任务列表） | `HoverRow`（`app/base_tools.py`）：鼠标在行内任意子控件上时画 `fill_hover` 圆角底；一键长草的行高 `TASK_ROW_HEIGHT`（32px）、外边距 `TASK_ROW_MARGINS`、右侧按钮 `TASK_ROW_BUTTON_SIZE`；没有设置页的行传 `button_name=None`，右侧换成带 tips 的问号 | 每个子控件各自加 hover QSS |
| 分割线 | `HorizontalSeparator` / `VerticalSeparator` | 1px 的 `QFrame` 加 QSS 边框 |
| 悬停提示 | 只调 `setToolTip()` 就行：`MainWindow` 安装了 `install_fluent_tooltips()`（`app/common/fluent_tooltip.py`），没有自己 `ToolTipFilter` 的控件第一次被鼠标移入时会装上一个，显示在控件上方；要改延迟就自己装 `ToolTipFilter(widget, showDelay=..., position=ToolTipPosition.TOP 或 TOP_LEFT)`，parent 必须是这个控件 | `ToolTipPosition.BOTTOM` / `BOTTOM_LEFT`、跟着鼠标往右下弹的自制弹窗（会被鼠标挡住） |
| 带圈问号（说明、帮助） | `AppIcons.QUESTION_CIRCLE`（Fluent UI System Icons 的 `question_circle_regular`） | `FIF.HELP`（是对话气泡）、`FIF.QUESTION`（没有圈） |
| 选日期和时间 | `CalendarPicker`（弹出日历）加 `TimePicker`（滚轮选时分），见 `MessageBoxDate` | `DateTimeEdit`（每一段只能用上下箭头一格一格调） |
| 鼠标光标 | 用系统默认的箭头，和 Windows 规范、qfluentwidgets 自带控件一致；手形光标只给超链接用 | 给按钮、下拉框、开关等控件 `setCursor(Qt.PointingHandCursor)` |

### 替换后和旧外观的区别（均已接受）

- 标题栏图标 18px（原 20px）；标题文字用 qfluentwidgets 的字体和颜色。
- 设置页导航的行更高；它和公告列表的选中项显示强调色指示条，不再加粗。公告列表保持紧凑，通过 `_TITLE_LIST_QSS` 清掉外层 `padding` 并将行高压到 24px、左右内边距收紧到 `Spacing.S` / `Spacing.XS`，保持长标题显示空间与 `main` 一致。
- 一键长草页任务列表仿 MAA：
  - 「窗口设置」和「亚哈共鸣」是每次运行都生效的全局项，不参与排序，全选/清空也不管它们，各用一条分割线和任务隔开：「窗口设置」在卡片顶部，不再是锁定勾选的一项，改为带图标、不能勾选的一行；「亚哈共鸣」固定在全选/清空上方。
  - 图标和勾选框同位置、同大小，文字和任务名左对齐。
  - 每行 32px 高，排得紧凑；鼠标移到某一行上时整行显示浅色圆角底。
  - 「亚哈共鸣」没有设置页，右边是灰色问号，悬停显示提示「都是你的错，以实玛利！」。
- 一键长草页中间的设置栏居中显示，宽一个顶部 Tab；镜牢页宽 1.75 个 Tab，给以后并排放主题包和镜牢队伍留位置。
  - 当前页的内容放不下时，设置栏放宽到刚好放下，不出横向滚动条、不切掉控件；只看当前页，别的页不受影响。
  - 设置页里的勾选框按文字宽度算最小宽，文字不会被挤掉；新加设置行时不要写死宽度，否则英文文案容易超出 1 个 Tab。
- 镜牢页「坐牢次数」标签为 16px。
- 分组框描边改为卡片自带的浅色描边，深色主题下多一层卡片底色。
- 顶部 Tab 文字为 18px，选中项文字不再变成强调色，只靠下方指示条区分。
- 标题栏「检测到图片资源更新」提示为 12px 常规字重（原为 600 字重）。
- 小工具窗口（自动战斗、自动换饼、图式构筑）：说明文字段落之间不再空行；开始按钮为通栏强调色；状态文字不再带边框。
- 镜牢页「常规设置 / 高级设置」的选中项是抬起的底块加铺满整个选项的强调色指示条，不再是强调色描边。
- 所有悬停提示都是 qfluentwidgets 样式，显示在控件上方，包括星光说明弹窗。
- 设置页左侧导航：点击后一直保持选中；手动滚到底部附近时，最后几组依次高亮，滚到底是「实验性」。
- 「上次自动切换困难镜牢的时间戳」用日历加时分滚轮选择，不再是上下箭头调数字；早于 2024-05-18 的日期按 2024-05-18 保存。
- 工具页「运行中」按钮左右内边距 12px，比空闲时窄。
- 快捷键输入弹窗里的按键用普通按钮字号（原为 24px）。

### 仍需写 QSS 时

- 底色只画在顶层窗口（`$window`）和有意区分的区域（如公告的侧栏、底栏）；页面和容器保持透明。
- 描边只用 `$border`，分隔线只用 `$divider`，圆角只用 `$radius_*`。
- 不写 `qfluentwidgets` 或 Qt 已有的默认值，例如 `border: none`、`margin: 0`、`font-weight: 400`、`text-align: center`、全局字体。
- 窗口四角不写圆角，由系统处理。
- 滚动内容（如 `TextBrowser`）的留白用 `document().setDocumentMargin()`，QSS `padding` 不随内容滚动。
- 每条声明都要说得出删掉后哪里会变；说不出就删。只看静态截图不够，hover、选中、焦点状态和 `padding` 对控件尺寸的影响要单独确认。

## 间距、圆角与字号（`app/common/theme.py`）

- **间距 `Spacing`**：按 4px 网格取值，`XS=4`、`S=8`、`M=12`、`L=16`、`XL=24`、`XXL=32`。常见搭配：
  - 同组控件之间（按钮组、导航项、表单行）：`XS` 或 `S`。
  - 卡片、面板内边距：`M` 或 `L`。
  - 页面边距、分组之间：`XL` 或 `XXL`。
- **圆角 `Radius`**：与 `qfluentwidgets` 自带控件保持一致，只分三档：
  - `SMALL=4`：徽章、标签、Tooltip 等小元素。
  - `CONTROL=5`：按钮、输入框、分段控件、普通卡片（同 `PushButton`、`LineEdit`、`CardWidget`）。
  - `OVERLAY=8`：弹窗、Flyout、浮层面板、悬浮卡片（同 `ElevatedCardWidget`、`Flyout`）。
- **字号 `FontSize`**（px）：`CAPTION=12`、`BODY=14`、`BODY_LARGE=16`、`SUBTITLE=20`、`TITLE=28`。`CAPTION`、`BODY`、`SUBTITLE`、`TITLE` 和 qfluentwidgets 的同名 Label 一致；`BODY_LARGE` 用于设置页导航、镜牢页「坐牢次数」和帮助文档正文。代码里不写裸的字号数字，用 `setFont(widget, FontSize.BODY_LARGE)` 或 `getFont(FontSize.BODY)`。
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

- **对齐**：
  - 主窗口内容区左右和底部边距为 `Spacing.XL`，与顶部 Tab 两端、标题栏图标左缘对齐；顶部边距为标题栏高度加 `Spacing.M`（标题栏浮在窗口上，不在布局里）。页面最外层布局的左右边距设为 0，由主窗口统一留出。
  - 滚动区内容的右边距至少 `Spacing.L`，给悬浮滚动条留位置，滚动条不压在控件上。
  - 滚动区外面、和滚动内容上下排列的控件（如一键长草的「常规设置 / 高级设置」和坐牢次数）用和滚动内容相同的左右边距（`PageCard.CONTENT_MARGINS`）。
  - 翻页动画只作用于页面内容；各页共用位置的控件（如「常规设置 / 高级设置」）放在动画容器外面，换页时不跟着淡入淡出。
  - 并排的控件（输入框和按钮、下拉框和按钮）高度一致，中间留 `Spacing.S`。
  - 段落之间的距离小于模块之间的距离：同一段说明文字不用空行分段，模块之间用 `Spacing.L` 或更大。
- 新代码不要再写 `6px`、`10px` 这类网格外的数值；确实需要时（如 1px 描边、指示条高度）可以直接写，不必强行套用 token。
- **Python 里的手写尺寸**：`setFixed*`、`setMinimum*`、`setMaximum*`、`resize`、`setGeometry` 以及各种 margin、spacing 调用里出现非零数字时，CI 会报错。优先删掉让控件用自己的 `sizeHint()`，间距用 `Spacing`；确实要写死时，在同一调用上说明理由：

  ```python
  self.setMinimumSize(700, 500)  # ui-size: 公告窗口最小大小
  ```

## Qt / PySide6 i18n 约定

- **静态表与常量**：静态映射表、常量定义处用 `QT_TRANSLATE_NOOP("FixedContext", "原文")`，取值处用 `QCoreApplication.translate(CONTEXT, text)`。
- **即时文案与 `retranslateUi()`**：直接写 `QCoreApplication.translate("FixedContext", "原文")`。context 和原文都必须是字符串字面量，否则 `pyside6-lupdate` 会漏提；不要自定义 `tr()` wrapper，也不要写 `tr(QT_TRANSLATE_NOOP(...))`。
- **复数与插值**：复数用 `self.tr("%n 次", "", n)` 或 4 参 `QCoreApplication.translate("FixedContext", "%n 次", "", n)`（保留第 3 参 `disambiguation`）；带变量时先翻译再 `.format()`，不用 f-string。
- **避免错误用法**：不要覆写 `tr()`（会破坏复数和 MRO context 查找）；不要对外部对象写 `self._window.tr(...)`（`pyside6-lupdate` 会把 `self._window` 当作 context）。
- **语言切换触发**：新控件覆写 `changeEvent()`，监听 `QEvent.Type.LanguageChange` 调用 `self.retranslateUi()`（并在构造或填数据时先调一次），不再向 `LanguageManager` 注册，也不由父控件手动递归调用；每个控件只保留单一触发源。老控件继续由 `LanguageManager` 驱动，平滑共存（参考 `app/widget/setting_nav.py`）。
- **可复用控件**：新控件由调用方翻译后传入文本（如 `set_text()`）；现有 `Base*`、`LabelWith*`、`SettingCard` 保持原类名与接口，避免破坏 `i18n/myapp_en.ts` 中已有的 context。

## CI 规范检查与历史白名单

- `tests/test_ui_conventions.py`（随 `uv run pytest -ra` 执行）校验主题配色表、i18n 写法、`pyproject.toml` 登记同步、`i18n/myapp_en.ts` 完整性、`ui_config.py` 样式冻结以及手写尺寸是否注明理由。
- `scripts/check_ruff.py`（随 CI `Run ruff` 执行）校验全仓 `ruff` 规范。
- 尚未重构的历史文件暂时列在两处文件的只减不增白名单中；后续重构清理完任意老文件后，需将其从白名单中移除（CI 也会在检测到白名单项已干净时提醒删除）。
