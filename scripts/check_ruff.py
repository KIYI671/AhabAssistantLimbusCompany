import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 仅放行既有历史文件，只减不增；通过后续重构修完 lint 后请从此处移除。
LEGACY_RUFF_ALLOWLIST = frozenset(
    {
        "app/__init__.py",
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
        "module/resource_sync/__init__.py",
        "module/resource_sync/manifest.py",
        "module/resource_sync/service.py",
        "module/resource_sync/state.py",
        "module/update/check_update.py",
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
        "tasks/tools/__init__.py",
        "tasks/tools/ui_style.py",
        "updater.py",
        "utils/archive_7z.py",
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


def main() -> int:
    ruff = _find_ruff()
    proc = subprocess.run(
        [ruff, "check", "--output-format=json", "."],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode not in (0, 1):
        sys.stderr.write(proc.stderr or f"ruff exited with status {proc.returncode}\n")
        return proc.returncode

    diagnostics = json.loads(proc.stdout or "[]")
    by_file: dict[str, list[dict]] = {}
    for item in diagnostics:
        rel = Path(item["filename"]).resolve().relative_to(ROOT).as_posix()
        by_file.setdefault(rel, []).append(item)

    unexpected = sorted(set(by_file) - LEGACY_RUFF_ALLOWLIST)
    stale = sorted(LEGACY_RUFF_ALLOWLIST - set(by_file))

    if unexpected:
        sys.stderr.write("Ruff errors found outside LEGACY_RUFF_ALLOWLIST:\n")
        for rel in unexpected:
            for item in by_file[rel]:
                loc = item["location"]
                sys.stderr.write(f"  {rel}:{loc['row']}:{loc['column']} {item['code']} {item['message']}\n")

    if stale:
        sys.stderr.write(
            "These files in LEGACY_RUFF_ALLOWLIST are now clean (or removed); "
            "please delete them from scripts/check_ruff.py:\n"
        )
        for rel in stale:
            sys.stderr.write(f"  {rel}\n")

    if unexpected or stale:
        return 1

    sys.stdout.write(
        f"ruff check passed (all non-allowlisted files clean; "
        f"{len(LEGACY_RUFF_ALLOWLIST)} legacy files tracked in allowlist).\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
