# -*- mode: python ; coding: utf-8 -*-
import sys
from hashlib import file_digest
from pathlib import Path

import rapidocr

sys.modules['FixTk'] = None

block_cipher = None

# 3.10.1 的安装包只自带 v6 检测和识别模型。按项目配置预取 v4，构建时校验并只收集这两个文件。
rapidocr.download_models(Path(SPECPATH) / "assets/config/default_rapidocr.yaml")
install_dir = Path(rapidocr.__file__).resolve().parent
model_hashes = {
    "ch_PP-OCRv4_det_mobile.onnx": "d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9",
    "ch_PP-OCRv4_rec_mobile.onnx": "48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b",
}
add_data = [(str(install_dir / "*.yaml"), "rapidocr")]
for filename, checksum in model_hashes.items():
    model = install_dir / "models" / filename
    with model.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != checksum:
            raise ValueError(f"OCR 模型校验失败，停止打包：{model}")
    add_data.append((str(model), "rapidocr/models"))

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=add_data,
    hiddenimports=[
        # 3.10.1 通过 __getattr__ 按需导入 RapidOCR。
        "rapidocr.main",
        # 桌面分身：CredRead 读取凭据时 pywin32 会动态导入 win32timezone
        'win32timezone',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['FixTk', 'tcl', 'tk', '_tkinter', 'tkinter', 'Tkinter'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AALC",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=True,
    icon="./assets/logo/my_icon_256X256.ico",
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AALC",
)
