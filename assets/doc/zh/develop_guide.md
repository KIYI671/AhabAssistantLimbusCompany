# 开发指南

- 多开实例参数转发、运行锁和命令行启动排队的约束见 [多开实例转发与运行锁](../../../docs/dev/instance-lifecycle.md)。

## 环境配置

1. **Python 版本**：项目要求 Python 3.12
2. **windows 环境**：目前仅支持在windows环境下开发

### 使用 uv（推荐）

```bash
uv venv --python=3.12
# After activate the env
uv sync
```

### 使用 Conda

```bash
# 创建 Python 3.12 虚拟环境
conda create -n aalc python=3.12
conda activate aalc

# 升级 pip 并安装依赖
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## 启动开发服务器

```bash
# 默认：启用热重载（自动重启 + Ctrl+R）
python main_dev.py

# 仅手动重载：禁用自动热重载，但保留 Ctrl+R
python main_dev.py --no-reload
```

## 开发特性

- **热重载**：
  - 默认：代码修改后自动重新加载
  - `--no-reload`：只在按下 `Ctrl+R` 时才重启
- **快捷键**：
  - `Ctrl+R`：手动触发重载
  - `Ctrl+C`：退出程序

## 翻译

```powershell
# 提取可翻译文本到 .ts 文件
uv run .\scripts\translation_files_build.py
# 或者
python scripts\translation_files_build.py

# 手动编辑翻译
pyside6-Linguist  .\i18n\myapp_en.ts

# 更编译生成 .qm 文件
uv run .\scripts\translation_files_compile.py
# 或者
python scripts\translation_files_compile.py
# 或者
pyside6-lrelease i18n/myapp_en.ts -qm i18n/myapp_en.qm

```

注意事项：

- 新增包含可翻译文案的源文件时，需将其加入 `pyproject.toml` 的 `[tool.pyside6-project].files`。
- `pyside6-project lupdate` 会按文件修改时间判断是否重新提取，`.ts` 较新时可能静默跳过；验证或强制全量提取时，可直接运行 `pyside6-lupdate <文件列表> -ts i18n/myapp_en.ts`。
- 提交前可运行 `uv run python scripts/check_ruff.py` 和 `uv run pytest -ra` 做与 CI 一致的静态规范与测试检查。
- 完整 UI 主题配色表、i18n 写法与 CI 历史白名单说明见 [UI 组件开发说明](ui_components.md)。
