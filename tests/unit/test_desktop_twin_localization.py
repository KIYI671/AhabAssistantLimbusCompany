"""通过 Qt 的真实提取、编译和运行时切换验证桌面分身翻译。"""

import os
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from string import Formatter

import pytest

ROOT = Path(__file__).resolve().parents[2]
TWIN_CONTEXTS = {
    "DesktopTwinDialog", "TwinPasswordDialog", "DesktopTwinCredentials", "TwinAuthPolicy",
}
LAUNCH_SOURCES = {
    "拉起游戏前确认",
    (
        "分身里启动游戏会关闭主桌面的游戏（不影响主桌面的 Steam），主桌面端的游戏会退出。\n"
        "请确认主桌面进度已保存。是否拉起游戏？"
    ),
    "拉起游戏",
    "先不拉起",
}


def _run_qt_tool(name, *args):
    executable = shutil.which(name) or str(Path(sys.executable).with_name(
        name + (".exe" if sys.platform == "win32" else "")
    ))
    result = subprocess.run(
        [executable, *map(str, args)], cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _messages(root):
    return {
        (context.findtext("name"), message.findtext("source")): message
        for context in root.findall("context")
        for message in context.findall("message")
    }


def _placeholders(text):
    return {field for _, field, _, _ in Formatter().parse(text) if field is not None}


def test_twin_translations_survive_project_lupdate(tmp_path):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    sources = [ROOT / path for path in project["tool"]["pyside6-project"]["files"] if path.endswith(".py")]
    generated = tmp_path / "myapp_en.ts"
    shutil.copyfile(ROOT / "i18n/myapp_en.ts", generated)
    _run_qt_tool("pyside6-lupdate", *sources, "-no-obsolete", "-ts", generated)
    root = ET.parse(generated).getroot()
    names = [context.findtext("name") for context in root.findall("context")]
    assert TWIN_CONTEXTS <= set(names)
    assert "DesktopTwin" not in names
    assert "" not in names
    assert len(names) == len(set(names))

    catalog = _messages(ET.parse(ROOT / "i18n/myapp_en.ts").getroot())
    updated = _messages(root)
    expected = {key for key in catalog if key[0] in TWIN_CONTEXTS}
    actual = {key for key in updated if key[0] in TWIN_CONTEXTS}
    assert actual == expected
    for key in actual | {("MainWindow", source) for source in LAUNCH_SOURCES}:
        message = updated[key]
        translation = message.find("translation")
        assert translation is not None and translation.text, key
        assert not translation.get("type"), key
        assert translation.text == catalog[key].findtext("translation"), key
        assert _placeholders(key[1]) == _placeholders(translation.text), key
        assert all(int(location.get("line")) > 0 for location in message.findall("location")), key


@pytest.mark.skipif(sys.platform != "win32", reason="桌面分身窗口依赖 Windows")
def test_twin_runtime_language_switch(tmp_path):
    qm = tmp_path / "i18n/myapp_en.qm"
    qm.parent.mkdir()
    _run_qt_tool("pyside6-lrelease", ROOT / "i18n/myapp_en.ts", "-qm", qm)
    # 隔离 QApplication、LanguageManager 单例和配置，避免读取或写入用户配置。
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), str(qm)],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(ROOT)},
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _check_runtime(qm):
    from types import SimpleNamespace
    from unittest.mock import Mock, patch

    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication, QWidget
    from qfluentwidgets import InfoBarIcon, InfoBarPosition

    cfg = SimpleNamespace(
        language_in_program="zh_cn",
        get_value=lambda _key, default=None: default,
        set_value=Mock(),
    )
    sys.modules["module.config"] = SimpleNamespace(cfg=cfg)

    from app.card.messagebox_custom import BaseInfoBar
    from app.language_manager import LanguageManager
    from app.tools import desktop_twin_credentials as credentials
    from app.tools import desktop_twin_dialog as twin
    from app.tools.desktop_twin_password_dialog import TwinPasswordDialog

    app = QApplication([])
    os.chdir(qm.parents[1])
    manager = LanguageManager()
    manager.set_language("zh_cn")
    parent = QWidget()
    # 构造真实 Qt 界面；替换 RDP、系统恢复与凭据查询，不触碰桌面会话或系统设置。
    with (
        patch("utils.desktop_twin_support.cleanup_stale_launcher_tasks"),
        patch.object(twin, "restore_if_needed"),
        patch.object(twin, "RdpControl", QWidget),
        patch.object(twin, "TwinAuthPolicy", return_value=SimpleNamespace(restore_available=False)),
        patch("utils.desktop_twin_paths.current_resolution", return_value="1920*1080"),
        patch.object(credentials, "current_account", return_value="TEST\\user"),
    ):
        dialog = twin.DesktopTwinDialog()
        dialog._timer.stop()
        password = TwinPasswordDialog(None, parent)
        saved = TwinPasswordDialog("TEST\\saved", parent)

    assert dialog.windowTitle() == "桌面分身"
    assert password.yesButton.text() == "保存密码"
    assert password.feedback.isHidden() and not password.hint.isHidden()
    parent.show()
    saved.show()
    app.processEvents()
    bar = saved.feedback
    assert isinstance(bar, BaseInfoBar) and bar.isVisible()
    assert bar.position == InfoBarPosition.NONE and bar.duration == -1
    assert bar.closeButton.isHidden() and saved.hint.isVisible()
    assert saved.viewLayout.indexOf(bar) + 1 == saved.viewLayout.indexOf(saved.hint)
    assert bar.width() == saved.account.width() and bar.height() == 30
    assert bar.contentLabel.text() == "已保存分身密码"
    password.account.setText("TEST\\edited")
    password.password.setText("test-input")
    dialog._connected = True
    dialog._session = 42
    dialog._mute_button.setChecked(True)
    manager.set_language("en")

    assert dialog.windowTitle() == "Desktop Twin"
    assert dialog._mute_button.text() == "Sound Off"
    assert dialog._resolution_combo.toolTip() == "Twin desktop resolution, applies on next start"
    assert password.windowTitle() == "Auto Login"
    assert password.account_label.text() == "Windows Account"
    assert password.account.accessibleName() == "Windows Account"
    assert password.yesButton.text() == "Save Password"
    assert saved.yesButton.text() == "Delete Password"
    assert saved.feedback.contentLabel.text() == "Twin password saved"
    saved._show_feedback(InfoBarIcon.WARNING)
    app.processEvents()
    assert saved.feedback.contentLabel.text() == "Twin credential was changed elsewhere. Verify and retry."
    assert saved.feedback is bar and bar.icon == InfoBarIcon.WARNING and saved.hint.isHidden()
    assert bar.property("type") == InfoBarIcon.WARNING.value
    assert saved.feedback.width() == saved.account.width() and saved.feedback.height() > 30
    password._show_feedback(InfoBarIcon.ERROR, "original system error")
    with pytest.raises(ValueError, match="Enter a valid Windows account name"):
        credentials._account_parts("")

    for (context, source), message in _messages(ET.parse(ROOT / "i18n/myapp_en.ts").getroot()).items():
        if context in TWIN_CONTEXTS or (context == "MainWindow" and source in LAUNCH_SOURCES):
            assert QCoreApplication.translate(context, source) == message.findtext("translation"), (context, source)

    manager.set_language("zh_cn")
    assert dialog.windowTitle() == "桌面分身"
    assert dialog._mute_button.text() == "声音关闭"
    assert dialog._resolution_combo.toolTip() == "分身桌面分辨率，下次启动分身生效"
    assert dialog._session == 42 and dialog._connected
    assert dialog._resolution_combo.currentText() == "1920*1080"
    assert password.yesButton.text() == "保存密码"
    assert password.account.text() == "TEST\\edited"
    assert password.password.text() == "test-input"
    assert password.feedback.contentLabel.text() == "original system error"
    assert saved.yesButton.text() == "删除密码"
    assert saved.account.isReadOnly()
    assert saved.feedback.contentLabel.text() == "分身凭据已在其他位置更改，请核对后再操作。"
    saved._set_mode(None, "TEST\\saved")
    assert saved.feedback.isHidden() and saved.hint.isVisible()
    cfg.set_value.assert_not_called()

    password.done(0)
    saved.done(0)
    assert password.password.text() == ""
    assert all(component not in (password, saved) for component, _ in manager.translatable_components)
    assert any(component is dialog for component, _ in manager.translatable_components)
    manager.set_language("en")
    assert dialog.windowTitle() == "Desktop Twin"
    manager.unregister_component(dialog)
    dialog.deleteLater()
    parent.deleteLater()
    app.processEvents()


if __name__ == "__main__":
    _check_runtime(Path(sys.argv[1]))
