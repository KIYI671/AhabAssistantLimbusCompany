import ctypes
import json
import os
import shutil
import subprocess
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path, PurePosixPath

import psutil


class UpdateManifestError(ValueError):
    """更新清单包含不能安全应用的内容。"""


class Updater:
    """应用程序更新器，负责检查、下载、解压和安装最新版本的应用程序。"""

    def __init__(self, file_name=None):
        self.updater_name = "AALC Updater.exe"
        self.apply_updater_name = "AALC Updater.apply.exe"

        self.temp_path = os.path.abspath("./update_temp")
        os.makedirs(self.temp_path, exist_ok=True)

        self.file_name = file_name

        self.cover_folder_path = os.path.abspath("./")

        self.exe_path = os.path.abspath("./assets/binary/7za.exe")
        self.delete_folder_path = os.path.abspath("./assets/images")
        self.changes_file_path = os.path.abspath("./update_temp/changes.json")
        self.pending = Path(self.temp_path) / "pending_update.json"

        if self.file_name is None:
            self.download_file_path = None
            self.extract_folder_path = self.temp_path
        else:
            self.download_file_path = os.path.join(self.temp_path, self.file_name)
            self.extract_folder_path = os.path.join(self.temp_path, Path(self.file_name).stem)

        self._incremental_update_plan = None

    def extract_file(self):
        """解压下载的文件。"""
        print("开始解压...")
        self._reset_extraction_workspace()
        if os.path.exists(self.exe_path):
            subprocess.run(
                [self.exe_path, "x", self.download_file_path, f"-o{self.temp_path}", "-aoa", "-y", "-sccUTF-8"],
                check=True,
                stdin=subprocess.DEVNULL,
                stdout=sys.stdout,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            shutil.unpack_archive(self.download_file_path, self.temp_path)
        print("解压完成")

    def _reset_extraction_workspace(self):
        """清理本次解压目标，避免复用上一次更新残留的载荷或清单。"""
        if not self.download_file_path:
            return

        if self.extract_folder_path and os.path.isdir(self.extract_folder_path):
            shutil.rmtree(self.extract_folder_path)
        if self.changes_file_path and os.path.exists(self.changes_file_path):
            os.remove(self.changes_file_path)

    def cover_folder(self):
        """主程序复制成功后再替换图片，避免覆盖失败时丢失原有资源。"""
        if self._incremental_update_plan is not None:
            self._apply_incremental_update()
            return

        source = Path(self.extract_folder_path)
        incoming = source / "assets/images"
        images = Path(self.delete_folder_path)
        shutil.copytree(
            source, self.cover_folder_path, dirs_exist_ok=True,
            ignore=lambda path, names: ["images"] if Path(path) == incoming.parent else [],
        )
        if incoming.is_dir():
            previous = source / "previous-images"
            if images.is_dir():
                images.rename(previous)
            try:
                incoming.rename(images)
            except OSError:
                if previous.is_dir():
                    previous.rename(images)
                raise

    def _apply_incremental_update(self):
        """根据 changes.json 执行增量更新。"""
        changes = self._incremental_update_plan or self._load_incremental_update_plan()

        print("检测到增量更新清单，执行增量更新...")

        for dir_path, full_path in changes["deleted_dir"]:
            try:
                shutil.rmtree(full_path)
                print(f"删除目录: {dir_path}")
            except FileNotFoundError:
                print(f"删除目录不存在: {dir_path}")

        for file_path, full_path in changes["deleted"]:
            try:
                os.remove(full_path)
                print(f"删除文件: {file_path}")
            except FileNotFoundError:
                print(f"删除文件不存在: {file_path}")

        for dir_path, full_path in changes["added_dir"]:
            os.makedirs(full_path, exist_ok=True)
            print(f"创建目录: {dir_path}")

        for operation in ("added", "modified"):
            for _, src, dst in changes[operation]:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)

        print("增量更新完成")

    def _normalize_manifest_path(self, relative_path):
        """兼容带归档根目录前缀与普通相对路径的增量清单。"""
        if not isinstance(relative_path, str) or not relative_path or "\0" in relative_path:
            raise UpdateManifestError("更新清单包含空路径或非字符串路径")

        portable_path = relative_path.replace("\\", "/")
        if portable_path.startswith("/") or (len(portable_path) >= 2 and portable_path[1] == ":"):
            raise UpdateManifestError(f"更新清单包含绝对路径: {relative_path}")

        raw_parts = PurePosixPath(portable_path).parts
        if any(part == ".." or ":" in part for part in raw_parts):
            raise UpdateManifestError(f"更新清单包含非法相对路径: {relative_path}")

        parts = [part for part in raw_parts if part not in ("", ".")]
        if not parts:
            raise UpdateManifestError("更新清单包含空路径")

        archive_root_name = os.path.basename(os.path.normpath(self.extract_folder_path))
        if os.path.normcase(parts[0]) == os.path.normcase(archive_root_name):
            parts = parts[1:]

        if not parts:
            raise UpdateManifestError("更新清单不能指向归档根目录")

        return os.path.join(*parts)

    @staticmethod
    def _resolve_path_within_root(root_path, relative_path):
        """解析路径并拒绝经父目录或链接离开可信根目录的情况。"""
        try:
            root = Path(root_path).resolve()
            candidate = (root / relative_path).resolve()
        except OSError as exc:
            raise UpdateManifestError(f"无法解析更新清单路径: {relative_path}") from exc
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise UpdateManifestError(f"更新清单路径逃离可信根目录: {relative_path}") from exc
        return os.fspath(candidate)

    def _load_incremental_update_plan(self):
        try:
            with open(self.changes_file_path, "r", encoding="utf-8") as f:
                raw_changes = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            raise UpdateManifestError("无法读取更新清单") from exc

        if not isinstance(raw_changes, dict):
            raise UpdateManifestError("更新清单必须是对象")

        plan = {"deleted_dir": [], "deleted": [], "added_dir": [], "added": [], "modified": []}
        for operation, entries in raw_changes.items():
            if operation not in plan:
                raise UpdateManifestError(f"更新清单包含未知操作: {operation}")
            if not isinstance(entries, list):
                raise UpdateManifestError(f"更新清单操作 {operation} 必须是路径列表")

            for original_path in entries:
                normalized_path = self._normalize_manifest_path(original_path)
                target_path = self._resolve_path_within_root(self.cover_folder_path, normalized_path)
                if operation in {"added", "modified"}:
                    source_path = self._resolve_path_within_root(self.extract_folder_path, normalized_path)
                    plan[operation].append((original_path, source_path, target_path))
                else:
                    plan[operation].append((original_path, target_path))

        return plan

    def validate_update_payload(self):
        """在终止应用进程前验证增量更新清单及其所有目标路径。"""
        self._incremental_update_plan = None
        if not os.path.exists(self.changes_file_path):
            return
        self._incremental_update_plan = self._load_incremental_update_plan()

    def _get_extracted_updater_path(self):
        return os.path.join(self.extract_folder_path, self.updater_name)

    def _get_staged_updater_path(self):
        return os.path.join(self.temp_path, self.apply_updater_name)

    def _prepare_update_payload(self, apply_mode):
        # 引导进程已解压过同一归档（handoff 只发生在解压成功后），apply 模式直接复用，避免重复解压。
        if apply_mode and os.path.isdir(self.extract_folder_path) and os.listdir(self.extract_folder_path):
            print("复用引导进程的解压结果...")
            return
        self.extract_file()

    def _handoff_to_new_updater(self, current_executable=None):
        if not self.file_name:
            return False

        extracted_updater_path = self._get_extracted_updater_path()
        if not os.path.exists(extracted_updater_path):
            return False

        current_executable_path = os.path.abspath(current_executable or sys.argv[0])
        staged_updater_path = self._get_staged_updater_path()

        try:
            if os.path.abspath(extracted_updater_path) == current_executable_path:
                return False

            shutil.copy2(extracted_updater_path, staged_updater_path)
            subprocess.Popen(
                [staged_updater_path, "--apply-update", self.file_name],
                creationflags=subprocess.DETACHED_PROCESS,
                cwd=self.cover_folder_path,
            )
            print("已切换到新版本更新器继续更新...")
            return True
        except Exception as e:
            print(f"切换到新版本更新器失败，将继续使用当前更新器: {e}")
            return False

    def terminate_processes(self):
        """终止相关进程以准备更新。"""
        print("开始终止进程...")
        install_root = os.path.normcase(os.path.abspath(self.cover_folder_path)) + os.sep
        temp_root = os.path.normcase(self.temp_path) + os.sep
        for proc in psutil.process_iter(attrs=["pid", "name"]):
            if proc.pid == os.getpid():
                continue  # 更新器自身位于 update_temp（安装根目录内），不能杀自己
            try:
                exe_path = proc.exe()
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                continue
            # 保留临时目录中的更新器及其 PyInstaller 父进程。
            if os.path.normcase(exe_path).startswith(temp_root):
                continue
            # 覆盖 AALC 及安装目录内的附属进程（如 adb 服务），否则其可执行文件会被占用无法覆盖
            if not os.path.normcase(exe_path).startswith(install_root):
                continue
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except psutil.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            except psutil.AccessDenied:
                print(f"无权限终止进程 PID: {proc.info['pid']}")
            except psutil.NoSuchProcess:
                print(f"进程 PID: {proc.info['pid']} 已退出")
        print("终止进程完成")

    def cleanup(self):
        """清理下载和解压的临时文件。"""
        print("开始清理...")
        self._cleanup_file(self.download_file_path, "下载文件")
        self._cleanup_tree(self.extract_folder_path, "提取目录")
        self._cleanup_file(self.changes_file_path, "变更清单文件")
        print("清理完成")

    @staticmethod
    def _cleanup_file(path, label):
        if not path:
            return
        try:
            os.remove(path)
        except FileNotFoundError:
            print(f"{label}不存在，跳过")
        except Exception as e:
            print(f"清理{label}失败: {e}")

    @staticmethod
    def _cleanup_tree(path, label):
        if not path:
            return
        try:
            shutil.rmtree(path)
        except FileNotFoundError:
            print(f"{label}不存在，跳过")
        except Exception as e:
            print(f"清理{label}失败: {e}")

    def run(self, apply_mode=False, report_status=lambda *_: None):
        """运行更新流程。"""
        report_status(1, "正在解压更新包…")
        self._prepare_update_payload(apply_mode)
        self.validate_update_payload()
        if not apply_mode and self._handoff_to_new_updater():
            return
        report_status(2, "正在关闭 AALC…")
        self.terminate_processes()
        report_status(3, "正在安装更新…")
        self.cover_folder()
        report_status(4, "正在清理临时文件…")
        self.cleanup()
        if self.pending.is_file():
            self.pending.replace(self.pending.with_name("release_note.json"))
        report_status(5, "正在启动 AALC…")
        os.startfile(os.path.abspath("AALC.exe"), arguments="--updated")


def run_with_progress(file_name, apply_mode):
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtWidgets import QApplication, QVBoxLayout
    from qfluentwidgets import BodyLabel, ProgressBar, SubtitleLabel

    from app.common.theme import Spacing, theme_palette
    from app.widget.aalc_window import AALCWindow

    class UpdateWindow(AALCWindow):
        progress = Signal(int, str)
        finished = Signal()

        def closeEvent(self, event):
            event.ignore()  # 覆盖文件期间禁止关闭，完成后由更新线程通知退出。

    app = QApplication([])
    window = UpdateWindow(os.getenv("AALC_THEME", "AUTO"))
    window.setWindowTitle("AALC 更新")
    window.titleBar.closeBtn.hide()
    layout = QVBoxLayout(window)
    margin = Spacing.XL
    layout.setContentsMargins(margin, window.titleBar.height() + margin, margin, margin)
    layout.setSpacing(Spacing.S)
    title = SubtitleLabel("正在准备更新…", window)
    detail = BodyLabel("更新完成后将自动重启 AALC", window)
    detail.setTextColor(theme_palette(False).text_secondary, theme_palette(True).text_secondary)
    bar = ProgressBar(window)
    bar.setRange(0, 5)
    layout.addWidget(title)
    layout.addWidget(detail)
    layout.addSpacing(Spacing.S)
    layout.addWidget(bar)
    window.setFixedSize(420, layout.sizeHint().height())
    window.move(window.screen().availableGeometry().center() - window.rect().center())

    def show_step(step, text):
        title.setText(text)
        detail.setText(f"步骤 {step} / 5  ·  更新完成后将自动重启 AALC")
        bar.setValue(step)

    window.progress.connect(show_step, Qt.QueuedConnection)
    window.finished.connect(app.exit, Qt.QueuedConnection)
    window.show()
    with ThreadPoolExecutor(max_workers=1) as worker:
        task = worker.submit(Updater(file_name).run, apply_mode, window.progress.emit)
        task.add_done_callback(lambda _: window.finished.emit())
        app.exec()
        task.result()


def check_temp_dir_and_run():
    """检查临时目录并运行更新程序。"""
    if not getattr(sys, "frozen", False):
        print("更新程序只支持打包成exe后运行")
        sys.exit(1)

    temp_path = os.path.abspath("./update_temp")
    file_path = sys.argv[0]
    destination_path = os.path.join(temp_path, os.path.basename(file_path))

    if file_path != destination_path:
        if os.path.exists("./Update.exe"):
            os.remove("./Update.exe")
        os.makedirs(temp_path, exist_ok=True)
        shutil.copy(file_path, destination_path)
        args = [destination_path] + sys.argv[1:]
        subprocess.Popen(args, creationflags=subprocess.DETACHED_PROCESS)
        sys.exit(0)

    apply_mode = len(sys.argv) >= 3 and sys.argv[1] == "--apply-update"
    if apply_mode:
        file_name = sys.argv[2]
    else:
        file_name = sys.argv[1] if len(sys.argv) == 2 else None

    run_with_progress(file_name, apply_mode)


if __name__ == "__main__":
    log_path = Path("update_temp/updater.log")
    log_path.parent.mkdir(exist_ok=True)
    with log_path.open("a", encoding="utf-8", buffering=1) as stream, redirect_stdout(stream), redirect_stderr(stream):
        try:
            check_temp_dir_and_run()
        except Exception as exc:
            traceback.print_exc()
            Updater._cleanup_file("update_temp/pending_update.json", "待安装更新标记")
            ctypes.windll.user32.MessageBoxW(0, f"{exc}\n日志位置：{log_path.resolve()}", "AALC 更新失败", 0x10)
            sys.exit(1)
