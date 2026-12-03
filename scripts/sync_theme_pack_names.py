"""从本机游戏目录读取主题包英文名，从零协会汉化最新 Release 读取中文名，按游戏 ID 写入 assets/game_data/theme_pack_names.yaml。

用法：uv run python scripts/sync_theme_pack_names.py --game-dir "C:/Program Files (x86)/Steam/steamapps/common/Limbus Company"
"""

import argparse
import json
import sys
import tempfile
import urllib.request
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils.archive_7z import extract_7z_archive  # noqa: E402

OUTPUT_PATH = Path("assets/game_data/theme_pack_names.yaml")
EN_FILE = Path("LimbusCompany_Data/Assets/Resources_moved/Localize/en/EN_MirrorDungeonTheme-1.json")
ZH_FILE = Path("LimbusCompany_Data/Lang/LLC_zh-CN/MirrorDungeonTheme-1.json")
LLC_REPO = "LocalizeLimbusCompany/LocalizeLimbusCompany"
USER_AGENT = "AALC-theme-pack-sync"


def read_names(path: Path) -> dict[int, str]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return {entry["id"]: entry["name"] for entry in data["dataList"]}


def fetch_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def download_llc_zh_names(work_dir: Path) -> tuple[str, dict[int, str]]:
    release = fetch_json(f"https://api.github.com/repos/{LLC_REPO}/releases/latest")
    asset = next(asset for asset in release["assets"] if asset["name"].endswith(".7z"))
    archive_path = work_dir / asset["name"]
    request = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        archive_path.write_bytes(response.read())
    extract_dir = extract_7z_archive(archive_path, work_dir / "llc")
    return release["tag_name"], read_names(extract_dir / ZH_FILE)


def build_names(en_names: dict[int, str], zh_names: dict[int, str]) -> CommentedMap:
    if en_names.keys() != zh_names.keys():
        only_en = sorted(en_names.keys() - zh_names.keys())
        only_zh = sorted(zh_names.keys() - en_names.keys())
        raise ValueError(f"中英文主题包 ID 不一致：仅英文 {only_en}，仅中文 {only_zh}")
    names = CommentedMap()
    for theme_id in sorted(en_names):
        names[theme_id] = CommentedMap(en=en_names[theme_id], zh=zh_names[theme_id])
    return names


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", type=Path, required=True, help="Limbus Company 安装目录")
    args = parser.parse_args()

    en_names = read_names(args.game_dir / EN_FILE)
    with tempfile.TemporaryDirectory() as work_dir:
        llc_tag, zh_names = download_llc_zh_names(Path(work_dir))

    names = build_names(en_names, zh_names)
    names.yaml_set_start_comment(
        "由 scripts/sync_theme_pack_names.py 生成，请勿手动修改。\n"
        "key 是游戏内主题包 ID。\n"
        "en：游戏本体 EN_MirrorDungeonTheme-1.json。\n"
        f"zh：零协会汉化 LocalizeLimbusCompany Release {llc_tag}（https://github.com/{LLC_REPO}），\n"
        "    以 CC BY-NC-SA 4.0 授权（https://creativecommons.org/licenses/by-nc-sa/4.0/），本文件中文名部分沿用该协议。"
    )
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    yaml = YAML()
    yaml.width = 4096
    with OUTPUT_PATH.open("w", encoding="utf-8", newline="\n") as file:
        yaml.dump(names, file)
    sys.stdout.write(f"已写入 {len(names)} 个主题包到 {OUTPUT_PATH}（零协会 {llc_tag}）\n")


if __name__ == "__main__":
    main()
