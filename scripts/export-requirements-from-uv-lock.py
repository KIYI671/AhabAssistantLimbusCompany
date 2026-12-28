"""从 uv.lock 生成按操作系统分组的 pip 依赖清单。"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 仅用平台条件决定展示位置。每行保留 uv 导出的原始标记，由 pip 判断是否安装。
PLATFORM_CONDITIONS = {
    "Windows": {"sys_platform == 'win32'", "platform_system == 'Windows'", "os_name == 'nt'"},
    "Linux": {"sys_platform == 'linux'", "'linux' in sys_platform", "platform_system == 'Linux'"},
    "macOS": {"sys_platform == 'darwin'", "platform_system == 'Darwin'"},
}
PLATFORM_FIELD = re.compile(
    r"\b(?:sys_platform|os_name|platform_system|platform_release|platform_version|platform_machine)\b"
)


def section_for(line: str) -> str:
    marker = line.partition(";")[2].strip().replace('"', "'")
    if not PLATFORM_FIELD.search(marker):
        return "共用"

    # 单一平台限制可以与 Python 或系统版本条件同时存在。
    if " or " not in marker:
        conditions = set(marker.split(" and "))
        for platform, matches in PLATFORM_CONDITIONS.items():
            if conditions & matches:
                return platform
    return "多平台及其他条件"


def format_requirements(exported: str) -> str:
    sections = {name: [] for name in ("共用", *PLATFORM_CONDITIONS, "多平台及其他条件")}
    for line in exported.splitlines():
        if line.strip() and not line.startswith("#"):
            sections[section_for(line)].append(line)

    lines = [
        "# -*- coding: utf-8 -*-",
        "# 由 scripts/export-requirements-from-uv-lock.py 根据 uv.lock 自动生成，请勿手动编辑。",
    ]
    for name, packages in sections.items():
        if packages:
            lines.extend(["", f"# ===== {name} =====", *packages])
    return "\n".join(lines) + "\n"


def main() -> None:
    cmd = [
        "uv",
        "export",
        "--locked",
        "--no-header",
        "--no-hashes",
        "--no-annotate",
        "--no-dev",
        "--format",
        "requirements-txt",
    ]
    result = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, encoding="utf-8", check=True)
    (ROOT / "requirements.txt").write_text(format_requirements(result.stdout), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
