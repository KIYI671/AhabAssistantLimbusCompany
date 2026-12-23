import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 历史文件按 (文件 -> 允许豁免的规则码) 精确登记，只减不增；修完对应规则后请从此处移除。
# 除登记项外，语法错误、F821 未定义名、PLE 等全部规则在全仓一律必拦。
LEGACY_RUFF_ALLOWLIST: dict[str, frozenset[str]] = {
    # 顶层依赖 import 期副作用（DPI / SSLKEYLOGFILE / os.chdir / sys.path / Logger / cfg），
    # 必须先执行初始化语句再 import 业务模块，待消除 import 期副作用后移除。
    "main.py": frozenset({"E402"}),
    "scripts/match_steam_image.py": frozenset({"E402"}),
    # 历史裸 except（E722），涉及异常捕获与停止信号语义，需逐一确认后再移除。
    "module/automation/automation.py": frozenset({"E722"}),
    "module/automation/input_handlers/simulator/mumu_control.py": frozenset({"E722"}),
    "module/automation/input_handlers/simulator/pyminitouch/actions.py": frozenset({"E722"}),
    "module/automation/screenshot.py": frozenset({"E722"}),
    "module/config/config.py": frozenset({"E722"}),
    "tasks/base/make_enkephalin_module.py": frozenset({"E722"}),
    "tasks/battle/battle.py": frozenset({"E722"}),
    "tasks/mirror/mirror.py": frozenset({"E722"}),
    "tasks/teams/team_formation.py": frozenset({"E722"}),
}


def _find_ruff() -> str:
    found = shutil.which("ruff")
    if found is not None:
        return found
    candidate = Path(sys.executable).with_name("ruff.exe" if sys.platform == "win32" else "ruff")
    if candidate.exists():
        return str(candidate)
    raise FileNotFoundError(f"ruff executable not found (checked PATH and {candidate})")


def classify_diagnostics(
    diagnostics: list[dict],
    root: Path = ROOT,
    allowlist: dict[str, frozenset[str]] = LEGACY_RUFF_ALLOWLIST,
) -> tuple[dict[str, list[dict]], list[tuple[str, str]]]:
    resolved_root = root.resolve()
    failures: dict[str, list[dict]] = {}
    seen_allowed: dict[str, set[str]] = {}

    for item in diagnostics:
        rel = Path(item["filename"]).resolve().relative_to(resolved_root).as_posix()
        code = item.get("code")
        if code in allowlist.get(rel, frozenset()):
            seen_allowed.setdefault(rel, set()).add(code)
        else:
            failures.setdefault(rel, []).append(item)

    stale = [
        (rel, code)
        for rel, codes in sorted(allowlist.items())
        if rel not in failures
        for code in sorted(codes - seen_allowed.get(rel, set()))
    ]
    return failures, stale


def _report_findings(failures: dict[str, list[dict]], stale: list[tuple[str, str]]) -> bool:
    if failures:
        sys.stderr.write("Ruff errors not permitted by LEGACY_RUFF_ALLOWLIST:\n")
        for rel in sorted(failures):
            for item in failures[rel]:
                loc = item["location"]
                sys.stderr.write(f"  {rel}:{loc['row']}:{loc['column']} {item['code']} {item['message']}\n")

    if stale:
        sys.stderr.write(
            "These entries in LEGACY_RUFF_ALLOWLIST are now clean (or removed); "
            "please delete them from scripts/check_ruff.py:\n"
        )
        for rel, code in stale:
            sys.stderr.write(f"  {rel} ({code})\n")

    return bool(failures or stale)


def run_check(root: Path = ROOT, allowlist: dict[str, frozenset[str]] = LEGACY_RUFF_ALLOWLIST) -> int:
    ruff = _find_ruff()
    proc = subprocess.run(
        [ruff, "check", "--output-format=json", "."],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode not in (0, 1):
        sys.stderr.write(proc.stderr or f"ruff exited with status {proc.returncode}\n")
        return proc.returncode

    diagnostics = json.loads(proc.stdout or "[]")
    failures, stale = classify_diagnostics(diagnostics, root=root, allowlist=allowlist)

    if _report_findings(failures, stale):
        return 1

    sys.stdout.write(
        f"ruff check passed (all non-allowlisted checks clean; "
        f"{len(allowlist)} legacy files tracked in allowlist).\n"
    )
    return 0


def main() -> int:
    return run_check()


if __name__ == "__main__":
    raise SystemExit(main())
