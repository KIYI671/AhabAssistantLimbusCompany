from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

_STARTUP_PROBE = """
import json, logging, sys
from pathlib import Path

repo_root = Path(sys.argv[1])
sys.path.insert(0, str(repo_root))

source = (repo_root / "main.py").read_text(encoding="utf-8")
prelude = source[source.index("from app.common.log_dispatcher") : source.index("import pyuac")]
exec(compile(prelude, str(repo_root / "main.py"), "exec"), {"__file__": str(repo_root / "main.py")})

config_loaded_early = "module.config" in sys.modules
import module.config  # noqa: E402,F401
from app.common.log_dispatcher import ui_log_dispatcher  # noqa: E402

for handler in logging.getLogger("AALC").handlers:
    handler.flush()

log_file = Path("logs/debugLog.log")
print(json.dumps({
    "config_loaded_early": config_loaded_early,
    "file_text": log_file.read_text(encoding="utf-8") if log_file.exists() else "",
    "ui_text": "\\n".join(ui_log_dispatcher.snapshot()),
}, ensure_ascii=False))
"""


def _run_startup_probe(tmp_path: Path, config_yaml: str) -> dict[str, object]:
    shutil.copytree(REPO_ROOT / "assets" / "config", tmp_path / "assets" / "config")
    (tmp_path / "config.yaml").write_text(config_yaml, encoding="utf-8")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", _STARTUP_PROBE, str(REPO_ROOT)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(result.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize(
    ("config_yaml", "expected_marker"),
    [
        ("config_version: 1794153599\n", "配置升级完成"),
        ("", "读取到的设置文件为空"),
    ],
    ids=["migration", "empty-config"],
)
def test_startup_config_logs_reach_file_and_ui(tmp_path: Path, config_yaml: str, expected_marker: str) -> None:
    result = _run_startup_probe(tmp_path, config_yaml)

    assert result["config_loaded_early"] is False
    assert expected_marker in str(result["ui_text"])
    assert expected_marker in str(result["file_text"])
    assert "配置文件已加载" in str(result["file_text"])
