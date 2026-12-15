import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 仅放行既有历史文件，只减不增；通过后续重构修完 lint 后请从此处移除。
LEGACY_RUFF_ALLOWLIST = frozenset(
    {
        "app/base_combination.py",
        "app/base_tools.py",
        "app/farming_interface.py",
        "app/markdown_it_imgdiv.py",
        "app/my_app.py",
        "app/observe_ego_gift_selection.py",
        "app/page_card.py",
        "app/team_setting_card.py",
        "app/theme_pack_setting_interface.py",
        "app/windows_toast.py",
        "module/automation/__init__.py",
        "module/automation/automation.py",
        "module/automation/input_handlers/simulator/mumu_control.py",
        "module/automation/input_handlers/simulator/pyminitouch/__init__.py",
        "module/automation/input_handlers/simulator/pyminitouch/actions.py",
        "module/automation/screenshot.py",
        "module/config/__init__.py",
        "module/config/config.py",
        "module/ocr/__init__.py",
        "module/resource_sync/manifest.py",
        "module/resource_sync/state.py",
        "scripts/build.py",
        "scripts/build_image_resource_manifest.py",
        "scripts/export-requirements-from-uv-lock.py",
        "scripts/match_steam_image.py",
        "scripts/sync_image_resource_repo.py",
        "scripts/translation_files_compile.py",
        "tasks/base/make_enkephalin_module.py",
        "tasks/battle/battle.py",
        "tasks/mirror/mirror.py",
        "tasks/teams/team_formation.py",
        "updater.py",
        "utils/archive_7z.py",
    }
)


# 白名单文件仅豁免既有历史风格债；语法错、F821/F823/F811/F901、PLE 等错误一律全仓必拦。
LEGACY_ALLOWABLE_CODES = frozenset(
    {
        "E402",
        "E701",
        "E712",
        "E722",
        "E741",
        "F401",
        "F403",
        "F405",
        "F841",
        "I001",
        "T201",
    }
)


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
    allowlist: frozenset[str] = LEGACY_RUFF_ALLOWLIST,
    allowable_codes: frozenset[str] = LEGACY_ALLOWABLE_CODES,
) -> tuple[dict[str, list[dict]], dict[str, list[dict]], list[str]]:
    resolved_root = root.resolve()
    disallowed: dict[str, list[dict]] = {}
    unexpected: dict[str, list[dict]] = {}
    allowlisted_with_debt: set[str] = set()

    for item in diagnostics:
        rel = Path(item["filename"]).resolve().relative_to(resolved_root).as_posix()
        if item.get("code") not in allowable_codes:
            disallowed.setdefault(rel, []).append(item)
        elif rel in allowlist:
            allowlisted_with_debt.add(rel)
        else:
            unexpected.setdefault(rel, []).append(item)

    stale = sorted(allowlist - allowlisted_with_debt - set(disallowed))
    return disallowed, unexpected, stale


def _write_grouped(header: str, grouped: dict[str, list[dict]]) -> None:
    sys.stderr.write(f"{header}\n")
    for rel in sorted(grouped):
        for item in grouped[rel]:
            loc = item["location"]
            sys.stderr.write(f"  {rel}:{loc['row']}:{loc['column']} {item['code']} {item['message']}\n")


def _report_findings(
    disallowed: dict[str, list[dict]],
    unexpected: dict[str, list[dict]],
    stale: list[str],
) -> bool:
    if disallowed:
        _write_grouped("Disallowed ruff errors (never allowlisted):", disallowed)

    if unexpected:
        _write_grouped("Ruff errors found outside LEGACY_RUFF_ALLOWLIST:", unexpected)

    if stale:
        sys.stderr.write(
            "These files in LEGACY_RUFF_ALLOWLIST are now clean (or removed); "
            "please delete them from scripts/check_ruff.py:\n"
        )
        for rel in stale:
            sys.stderr.write(f"  {rel}\n")

    return any((disallowed, unexpected, stale))


def run_check(root: Path = ROOT, allowlist: frozenset[str] = LEGACY_RUFF_ALLOWLIST) -> int:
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
    disallowed, unexpected, stale = classify_diagnostics(diagnostics, root=root, allowlist=allowlist)

    if _report_findings(disallowed, unexpected, stale):
        return 1

    sys.stdout.write(
        f"ruff check passed (all non-allowlisted files clean; "
        f"{len(allowlist)} legacy files tracked in allowlist).\n"
    )
    return 0


def main() -> int:
    return run_check()


if __name__ == "__main__":
    raise SystemExit(main())
