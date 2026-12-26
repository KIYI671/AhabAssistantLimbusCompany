from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlparse

import requests
from markdown_it import MarkdownIt
from packaging.version import InvalidVersion, parse

from module.config import cfg
from module.logger import log
from module.system.secret_store import decrypt_string
from module.update.handoff import launch_updater

md_renderer = MarkdownIt("gfm-like", {"html": True})

DEFAULT_REPO_OWNER = "KIYI671"
DEFAULT_REPO_NAME = "AhabAssistantLimbusCompany"

_CDK_ERROR_MESSAGES = {
    7001: "Mirror酱 CDK 已过期",
    7002: "Mirror酱 CDK 错误",
    7003: "Mirror酱 CDK 今日下载次数已达上限",
    7004: "Mirror酱 CDK 类型和待下载的资源不匹配",
    7005: "Mirror酱 CDK 已被封禁",
}


class UpdateStatus(Enum):
    """
    定义更新状态的枚举类

    该枚举类用于表示更新操作的三种可能结果状态：
    - SUCCESS 表示更新操作成功
    - UPDATE_AVAILABLE 表示有可用的更新
    - FAILURE 表示更新操作失败
    """

    SUCCESS = 1
    UPDATE_AVAILABLE = 2
    FAILURE = 0


@dataclass(slots=True)
class UpdateCheckResult:
    """无头更新检查的结果数据。"""

    status: UpdateStatus
    new_version: str = ""
    is_current_version_latest: bool = False
    is_prerelease: bool = False
    release_note_html: str = ""
    github_assets_url: str | None = None
    error_msg: str = ""
    skipped: bool = False


@dataclass(slots=True)
class DownloadUrlResult:
    """下载地址解析结果。"""

    url: str | None = None
    error_msg: str = ""
    error_code: int | None = None
    failed: bool = False


def remove_images_from_markdown(markdown_content: str) -> str:
    """从 Markdown 内容中移除图片。"""
    img_pattern = re.compile(r"!\[.*?\]\(.*?\)")
    return img_pattern.sub("", markdown_content)


def build_release_note_content(raw_content: str) -> str:
    """统一整理更新日志正文，供不同更新源复用。"""
    content = remove_images_from_markdown(raw_content)
    content = re.sub(
        r"\r\n\r\n\[.*?Mirror酱.*?CDK.*?下载\]\(https?://.*?mirrorchyan\.com[^\)]*\)",
        "",
        content,
        flags=re.IGNORECASE,
    )
    if cfg.update_source == "GitHub":
        content = content + "\n\n若下载速度较慢，可尝试使用 Mirror酱（设置 → 关于 → 更新源） 高速下载"
    return content


def render_release_note_html(raw_content: str) -> str:
    """将整理后的更新日志渲染为弹窗可展示的 HTML。"""
    content = build_release_note_content(raw_content)
    return "<style>a {color: #586f50; font-weight: bold;}</style>" + md_renderer.render(content)


def get_download_url_from_assets(assets: list[dict[str, Any]]) -> str | None:
    """从资产列表中获取 .7z 文件的下载 URL。"""
    for asset in assets:
        if asset["name"].endswith(".7z"):
            return asset["browser_download_url"]
    return None


def check_update_info_github(
    user: str = DEFAULT_REPO_OWNER,
    repo: str = DEFAULT_REPO_NAME,
) -> dict[str, Any]:
    """从 GitHub 获取最新发布版本的信息。"""
    if not cfg.update_prerelease_enable:
        response = requests.get(
            f"https://api.github.com/repos/{user}/{repo}/releases/latest",
            timeout=10,
            headers=cfg.useragent,
        )
    else:
        response = requests.get(
            f"https://api.github.com/repos/{user}/{repo}/releases",
            timeout=10,
            headers=cfg.useragent,
        )
    response.raise_for_status()
    return response.json()[0] if cfg.update_prerelease_enable else response.json()


def check_update_info_mirrorchyan(
    cdk: str = "",
    *,
    user: str = DEFAULT_REPO_OWNER,
    repo: str = DEFAULT_REPO_NAME,
) -> Any:
    """从 mirror酱 获取最新发布版本的信息。"""
    del user
    if not cfg.update_prerelease_enable:
        response = requests.get(
            f"https://mirrorchyan.com/api/resources/AALC/latest?current_version={cfg.version}&user_agent={repo}&cdk={cdk}",
            timeout=10,
            headers=cfg.useragent,
        )
    else:
        response = requests.get(
            f"https://mirrorchyan.com/api/resources/AALC/latest?current_version={cfg.version}&user_agent={repo}&channel=beta&cdk={cdk}",
            timeout=10,
            headers=cfg.useragent,
        )
    if cdk == "":
        return response.json()["data"]
    return response


def _compute_version_gate_state(version: str):
    current_version = parse(cfg.version.lstrip("Vv"))
    latest_version = parse(version.lstrip("Vv"))
    return (
        current_version,
        latest_version,
        current_version == latest_version,
        current_version.is_prerelease,
    )


def _evaluate_release(
    *,
    version: str,
    raw_release_note: str,
    github_assets_url: str | None,
    require_assets_url: bool,
) -> UpdateCheckResult:
    current_version, latest_version, is_latest, is_prerelease = _compute_version_gate_state(version)
    if require_assets_url and github_assets_url is None:
        return UpdateCheckResult(
            status=UpdateStatus.SUCCESS,
            new_version=version,
            is_current_version_latest=is_latest,
            is_prerelease=is_prerelease,
            github_assets_url=None,
        )
    if latest_version > current_version:
        return UpdateCheckResult(
            status=UpdateStatus.UPDATE_AVAILABLE,
            new_version=version,
            is_current_version_latest=is_latest,
            is_prerelease=is_prerelease,
            release_note_html=render_release_note_html(raw_release_note),
            github_assets_url=github_assets_url,
        )
    return UpdateCheckResult(
        status=UpdateStatus.SUCCESS,
        new_version=version,
        is_current_version_latest=is_latest,
        is_prerelease=is_prerelease,
        github_assets_url=github_assets_url,
    )


def check_latest_update(
    *,
    flag: bool = False,
    user: str = DEFAULT_REPO_OWNER,
    repo: str = DEFAULT_REPO_NAME,
) -> UpdateCheckResult:
    """执行无头版本更新检查，优先 Mirror酱，失败时回退 GitHub。"""
    if flag and not cfg.get_value("check_update"):
        return UpdateCheckResult(status=UpdateStatus.SUCCESS, skipped=True)

    try:
        data = check_update_info_mirrorchyan(user=user, repo=repo)
        version = data["version_name"]
        tag = quote(version, safe="")
        github_assets_url = f"https://github.com/{user}/{repo}/releases/download/{tag}/AALC_{tag}.7z"
        return _evaluate_release(
            version=version,
            raw_release_note=data["release_note"],
            github_assets_url=github_assets_url,
            require_assets_url=False,
        )
    except Exception as e:
        log.error(f"从Mirror酱源检查更新失败:{e},尝试使用GitHub源检查更新")
        try:
            data = check_update_info_github(user=user, repo=repo)
            version = data["tag_name"]
            github_assets_url = get_download_url_from_assets(data["assets"])
            return _evaluate_release(
                version=version,
                raw_release_note=data["body"],
                github_assets_url=github_assets_url,
                require_assets_url=True,
            )
        except Exception as e:
            log.error(f"Mirror酱源与GitHub源均检查更新失败:{e}")
            return UpdateCheckResult(status=UpdateStatus.FAILURE)


def resolve_assets_download_url(
    github_assets_url: str | None,
    *,
    user: str = DEFAULT_REPO_OWNER,
    repo: str = DEFAULT_REPO_NAME,
) -> DownloadUrlResult:
    """根据更新源解析最终下载地址。"""
    try:
        if cfg.update_source != "MirrorChyan":
            return DownloadUrlResult(url=github_assets_url)

        if cfg.mirrorchyan_cdk == "":
            return DownloadUrlResult(error_msg="未设置 Mirror酱 CDK", failed=True)

        cdk = decrypt_string(cfg.mirrorchyan_cdk)
        response = check_update_info_mirrorchyan(cdk, user=user, repo=repo)
        if response.status_code == 200:
            mirrorchyan_data = response.json()
            if mirrorchyan_data["code"] == 0 and mirrorchyan_data["msg"] == "success":
                return DownloadUrlResult(url=mirrorchyan_data["data"]["url"])
            return DownloadUrlResult()

        error_code = None
        error_msg = "Mirror酱API请求失败"
        try:
            mirrorchyan_data = response.json()
            error_code = mirrorchyan_data["code"]
            error_msg = _CDK_ERROR_MESSAGES.get(error_code, mirrorchyan_data["msg"])
        except Exception:
            pass
        return DownloadUrlResult(error_msg=error_msg, error_code=error_code, failed=True)
    except Exception as e:
        log.error(f"更新失败:{e}")
        return DownloadUrlResult(failed=True)


def is_valid_url(url: str) -> bool:
    """判断给定的URL是否包含有效的 scheme 与 netloc。"""
    try:
        result = urlparse(url)
        return all([result.scheme, result.netloc])
    except Exception:
        return False


def _resolve_download_filename(assets_url: str) -> str:
    file_name = assets_url.split("/")[-1]
    if "7z" not in file_name:
        return "AALC.zip"
    if "AALC" in file_name:
        return "AALC.7z"
    return file_name


def _download_file(
    assets_url: str,
    file_name: str,
    on_progress: Callable[[int], None] | None,
) -> str:
    with requests.get(assets_url, stream=True, timeout=10) as response:
        response.raise_for_status()
        return _save_update_package(response, Path("update_temp") / file_name, on_progress)


def _save_update_package(
    response: requests.Response,
    destination: Path,
    on_progress: Callable[[int], None] | None,
) -> str:
    """完整接收并关闭文件后，才替换同目录下的正式安装包。"""
    if response.status_code == 206:
        raise requests.RequestException("服务器只返回了部分更新包")

    # iter_content 会自动解码，压缩传输时 Content-Length 不是落盘大小。
    total_size = 0
    if response.headers.get("content-encoding", "identity").lower() == "identity":
        try:
            total_size = int(response.headers.get("content-length", 0))
        except ValueError as exc:
            raise requests.RequestException("更新包大小无效") from exc

    # 主窗口只允许一个下载。进程中途退出时，下次下载会截断并复用同名暂存文件。
    destination.parent.mkdir(exist_ok=True)
    partial = destination.with_name(destination.name + ".downloading")
    digest = hashlib.sha256()
    downloaded = 0
    last_percent = -1
    last_logged_bucket = 0
    try:
        with partial.open("wb") as f:
            for chunk in response.iter_content(chunk_size=1024):
                if not chunk:
                    continue
                f.write(chunk)
                digest.update(chunk)
                downloaded += len(chunk)
                if total_size > 0:
                    percent = int(downloaded / total_size * 100)
                    if percent != last_percent:
                        last_percent = percent
                        if on_progress is not None:
                            on_progress(percent)
                        bucket = (percent // 10) * 10
                        if 10 <= bucket < 100 and bucket > last_logged_bucket:
                            last_logged_bucket = bucket
                            log.info(f"更新包下载进度: {bucket}%")
        if not downloaded or (total_size and downloaded != total_size):
            raise requests.RequestException(f"更新包下载不完整，预期 {total_size} 字节，收到 {downloaded} 字节")
        os.replace(partial, destination)
        return digest.hexdigest()
    finally:
        partial.unlink(missing_ok=True)


_PENDING_UPDATE_FILE = Path("update_temp/pending_update.json")
_RELEASE_NOTE_FILE = Path("update_temp/release_note.json")


def _discard_cache(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("清理更新缓存 %s 失败: %s", path, exc)


def _read_cache(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        return {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass
    except OSError as exc:
        log.warning("读取更新缓存 %s 失败: %s", path, exc)
        return {}
    _discard_cache(path)
    return {}


def is_update_allowed(version: str) -> bool:
    """检查结果和下载结果返回时，预览渠道可能已被关闭。"""
    try:
        return not parse(version.lstrip("Vv")).is_prerelease or cfg.update_prerelease_enable
    except InvalidVersion:
        return False


def save_release_note(version: str, release_note_html: str) -> None:
    """缓存新版本更新日志，供更新完成后首次启动展示。"""
    if not version or not release_note_html:
        return
    _RELEASE_NOTE_FILE.parent.mkdir(exist_ok=True)
    tmp = _RELEASE_NOTE_FILE.with_name(_RELEASE_NOTE_FILE.name + ".tmp")
    tmp.write_text(
        json.dumps({"version": version, "html": release_note_html}, ensure_ascii=False),
        encoding="utf-8",
    )
    os.replace(tmp, _RELEASE_NOTE_FILE)


def pop_release_note_for_current_version(current_version: str | None = None) -> tuple[str, str] | None:
    """若缓存的更新日志与当前版本匹配则取出并清理；早于当前版本也清理，高于当前版本则保留。"""
    data = _read_cache(_RELEASE_NOTE_FILE)
    if not data:
        return None

    version = data.get("version")
    html = data.get("html")
    if not isinstance(version, str) or not isinstance(html, str) or not version or not html:
        _discard_cache(_RELEASE_NOTE_FILE)
        return None

    cur = cfg.version if current_version is None else current_version
    try:
        note_ver = parse(version.lstrip("Vv"))
        cur_ver = parse(cur.lstrip("Vv"))
    except InvalidVersion:
        return None

    if note_ver > cur_ver:
        return None
    _discard_cache(_RELEASE_NOTE_FILE)
    if note_ver < cur_ver:
        return None
    return version, html


def save_pending_update(file_name: str, version: str, sha256: str = "") -> None:
    """持久化已下载完成、待安装的更新包信息，供下次启动直接安装。"""
    if not file_name or not version:
        return
    _PENDING_UPDATE_FILE.parent.mkdir(exist_ok=True)
    tmp = _PENDING_UPDATE_FILE.with_name(_PENDING_UPDATE_FILE.name + ".tmp")
    tmp.write_text(
        json.dumps({"file_name": file_name, "version": version, "sha256": sha256}, ensure_ascii=False),
        encoding="utf-8",
    )
    os.replace(tmp, _PENDING_UPDATE_FILE)


def clear_pending_update() -> None:
    """清理待安装更新标记。"""
    _discard_cache(_PENDING_UPDATE_FILE)


def get_ready_pending_update(current_version: str | None = None) -> tuple[str, str] | None:
    """检查是否存在已下载且版本高于当前版本的待安装更新包。"""
    data = _read_cache(_PENDING_UPDATE_FILE)
    if not data:
        return None

    file_name = data.get("file_name")
    version = data.get("version")
    if not isinstance(file_name, str) or not isinstance(version, str) or not file_name or not version:
        clear_pending_update()
        return None
    if Path(file_name).name != file_name or not is_update_allowed(version):
        clear_pending_update()
        return None

    package_path = _PENDING_UPDATE_FILE.parent / file_name
    if not package_path.is_file():
        clear_pending_update()
        return None

    cur = cfg.version if current_version is None else current_version
    try:
        pending_ver = parse(version.lstrip("Vv"))
        cur_ver = parse(cur.lstrip("Vv"))
    except InvalidVersion:
        return None

    if pending_ver <= cur_ver:
        clear_pending_update()
        return None
    return file_name, version


def _extract_ocr_archive(file_name: str) -> bool:
    exe_path = os.path.abspath("./assets/binary/7za.exe")
    download_file_path = os.path.join("./update_temp", file_name)
    destination = os.path.abspath("./3rdparty")
    try:
        if os.path.exists(exe_path):
            subprocess.run(
                [exe_path, "x", download_file_path, f"-o{destination}", "-aoa"],
                check=True,
            )
        else:
            shutil.unpack_archive(download_file_path, destination)
        log.info("OCR解压完成，请重启AALC")
        return True
    except Exception:
        input("解压失败，按回车键重新解压. . .多次失败请手动下载更新")
        return False


def update(
    assets_url: str,
    *,
    version: str = "",
    release_note_html: str = "",
    on_progress: Callable[[int], None] | None = None,
    on_download_complete: Callable[[str], None] | None = None,
    on_download_finished: Callable[[], None] | None = None,
) -> bool | None:
    """从给定的 URL 下载更新文件到本地。"""
    if not is_valid_url(assets_url):
        log.error("更新失败：获取的URL无效 ")
        return None

    try:
        file_name = _resolve_download_filename(assets_url)
        if version and "OCR" not in file_name:
            if not is_update_allowed(version):
                return None
            # 归档内根目录始终为 AALC。分版本落盘，发布新标记失败时旧标记仍指向旧包。
            extension = ".7z" if "7z" in file_name else ".zip"
            file_name = f"AALC_{parse(version.lstrip('Vv'))}{extension}"
        log.info(f"正在下载 {file_name} ...")
        digest = _download_file(assets_url, file_name, on_progress)
        log.info("下载进度100%")
        if "OCR" in file_name:
            return _extract_ocr_archive(file_name)
        if version:
            package = _PENDING_UPDATE_FILE.parent / file_name
            if not is_update_allowed(version):
                _discard_cache(package)
                return None
            previous = get_ready_pending_update()
            try:
                save_pending_update(file_name, version, digest)
            except OSError:
                if previous is None or previous[0] != file_name:
                    _discard_cache(package)
                raise
            if previous and previous[0] != file_name and re.fullmatch(r"AALC_[\w.+!-]+\.(7z|zip)", previous[0]):
                _discard_cache(package.with_name(previous[0]))
            if release_note_html:
                try:
                    save_release_note(version, release_note_html)
                except OSError as exc:
                    log.warning("保存更新日志失败: %s", exc)
        if on_download_complete is not None:
            on_download_complete(file_name)
    except requests.exceptions.RequestException as e:
        log.error(f"下载失败，请检查网络: {e}")
    except OSError as e:
        log.error(f"文件操作失败: {e}")
    finally:
        # 无论下载成功、失败还是中途结束，都通知调用方收尾（如隐藏进度环）。
        if on_download_finished is not None:
            on_download_finished()
    return None


def start_update(file_name: str) -> None:
    """必须在启动锁内调用，与新实例检查和定时任务入队互斥。"""
    source_file = os.path.abspath("./AALC Updater.exe")
    launch_updater([source_file, file_name])
