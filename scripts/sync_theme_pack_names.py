"""从本机游戏目录读取主题包英文名，从零协会汉化最新 Release 读取中文名，从 wiki.gg 楼层主题表读取每个主题包出现在哪些难度，
按游戏 ID 写入 assets/game_data/theme_pack_names.yaml。

用法：uv run python scripts/sync_theme_pack_names.py --game-dir "C:/Program Files (x86)/Steam/steamapps/common/Limbus Company"
"""

import argparse
import json
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from module.config.theme_pack_weights import load_default_weights  # noqa: E402
from module.game_data.theme_packs import theme_pack_candidates  # noqa: E402
from utils.archive_7z import extract_7z_archive  # noqa: E402

OUTPUT_PATH = Path("assets/game_data/theme_pack_names.yaml")
EN_FILE = Path("LimbusCompany_Data/Assets/Resources_moved/Localize/en/EN_MirrorDungeonTheme-1.json")
ZH_FILE = Path("LimbusCompany_Data/Lang/LLC_zh-CN/MirrorDungeonTheme-1.json")
LLC_REPO = "LocalizeLimbusCompany/LocalizeLimbusCompany"
WIKI_PAGE = "https://limbuscompany.wiki.gg/wiki/List_of_Floor_Themes"
WIKI_RAW_URL = "https://limbuscompany.wiki.gg/index.php?title=List_of_Floor_Themes&action=raw"
WIKI_EXTREME_SECTION = "EXTREME Exclusive Themes"
USER_AGENT = "AALC-theme-pack-sync/1.0 (+https://github.com/KIYI671/AhabAssistantLimbusCompany)"


def fetch(url: str, timeout: int = 30) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def read_names(path: Path) -> dict[int, str]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return {entry["id"]: entry["name"] for entry in data["dataList"]}


def download_llc_zh_names(work_dir: Path) -> tuple[str, dict[int, str]]:
    release = json.loads(fetch(f"https://api.github.com/repos/{LLC_REPO}/releases/latest"))
    asset = next(asset for asset in release["assets"] if asset["name"].endswith(".7z"))
    archive_path = work_dir / asset["name"]
    archive_path.write_bytes(fetch(asset["browser_download_url"], timeout=120))
    extract_dir = extract_7z_archive(archive_path, work_dir / "llc")
    return release["tag_name"], read_names(extract_dir / ZH_FILE)


def parse_wiki_only_in(wikitext: str) -> dict[str, str]:
    """返回 {主题包英文名: "hard" | "extreme"}；普通和困难都会出现的主题包不在结果里"""
    only_in = {}
    for section in wikitext.split("<h4>")[1:]:
        heading = section.split("</h4>", 1)[0].strip()
        for row in section.split("\n|-")[1:]:
            name = re.search(r"\[\[([^|\]]+?) Theme Pack\|", row)
            if name is None:
                continue
            cells = [line[1:].strip() for line in row.splitlines() if line.startswith("|")]
            if heading == WIKI_EXTREME_SECTION:
                only_in[name.group(1)] = "extreme"
            elif cells[1] == "-":
                only_in[name.group(1)] = "hard"
    return only_in


def _name_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def match_wiki_names(only_in_by_name: dict[str, str], en_names: dict[int, str]) -> dict[int, str]:
    ids_by_key: dict[str, list[int]] = {}
    for theme_id, name in en_names.items():
        ids_by_key.setdefault(_name_key(name), []).append(theme_id)
    only_in = {}
    for name, mode in only_in_by_name.items():
        theme_ids = ids_by_key.get(_name_key(name), [])
        if len(theme_ids) != 1:
            raise ValueError(f"wiki.gg 主题包 {name!r} 在游戏英文名里匹配到 {theme_ids}，需要正好一个")
        only_in[theme_ids[0]] = mode
    return only_in


def build_names(en_names: dict[int, str], zh_names: dict[int, str], only_in: dict[int, str]) -> CommentedMap:
    if en_names.keys() != zh_names.keys():
        only_en = sorted(en_names.keys() - zh_names.keys())
        only_zh = sorted(zh_names.keys() - en_names.keys())
        raise ValueError(f"中英文主题包 ID 不一致：仅英文 {only_en}，仅中文 {only_zh}")
    names = CommentedMap()
    for theme_id in sorted(en_names):
        names[theme_id] = CommentedMap(en=en_names[theme_id], zh=zh_names[theme_id])
        if theme_id in only_in:
            names[theme_id]["only_in"] = only_in[theme_id]
    return names


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", type=Path, required=True, help="Limbus Company 安装目录")
    args = parser.parse_args()

    en_names = read_names(args.game_dir / EN_FILE)
    with tempfile.TemporaryDirectory() as work_dir:
        llc_tag, zh_names = download_llc_zh_names(Path(work_dir))
    only_in = match_wiki_names(parse_wiki_only_in(fetch(WIKI_RAW_URL).decode("utf-8")), en_names)

    names = build_names(en_names, zh_names, only_in)
    names.yaml_set_start_comment(
        "由 scripts/sync_theme_pack_names.py 生成，请勿手动修改。\n"
        "key 是游戏内主题包 ID。\n"
        "en：游戏本体 EN_MirrorDungeonTheme-1.json。\n"
        f"zh：零协会汉化 LocalizeLimbusCompany Release {llc_tag}（https://github.com/{LLC_REPO}），\n"
        "    以 CC BY-NC-SA 4.0 授权（https://creativecommons.org/licenses/by-nc-sa/4.0/），本文件中文名部分沿用该协议。\n"
        f"only_in：只在困难（hard）或 EXTREME（extreme）出现的主题包，来自 {WIKI_PAGE}。"
    )
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    yaml = YAML()
    yaml.width = 4096
    with OUTPUT_PATH.open("w", encoding="utf-8", newline="\n") as file:
        yaml.dump(names, file)
    sys.stdout.write(
        f"已写入 {len(names)} 个主题包到 {OUTPUT_PATH}（零协会 {llc_tag}，困难/EXTREME 专用 {len(only_in)} 个）\n"
    )
    missing_weights = sorted(set(theme_pack_candidates("en")) - set(load_default_weights()["theme_pack_weights"]))
    if missing_weights:
        sys.stdout.write(f"新主题包 {missing_weights}：请在 theme_pack_list.example.yaml 里加默认权重\n")


if __name__ == "__main__":
    main()
