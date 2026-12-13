import importlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from module.config import cfg
from utils.path_manager import path_manager

Automation = importlib.import_module("module.automation.automation").Automation
GROUP = Path("assets/images/default/share")


@pytest.fixture
def recognizer(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(path_manager, "active_paths", ["dark/share", "default/share"])
    monkeypatch.setattr(path_manager, "current_theme", "default")
    monkeypatch.setattr(path_manager, "current_language", "en")
    # The overlay must use the actual frame size even when the configured size differs.
    monkeypatch.setattr(cfg.config, "set_win_size", 1440)
    auto = Automation.__new__(Automation)
    auto.img_cache = {}
    auto.memory_protection = False
    return auto


def _pattern(seed):
    return Image.fromarray(np.random.default_rng(seed).integers(20, 255, (12, 16), dtype=np.uint8))


def _frame(size, *placements):
    image = Image.new("L", size)
    for pattern, position in placements:
        image.paste(pattern, position)
    return image


def _save(path, image):
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)


def _canonical_pattern(pattern):
    return pattern.resize((pattern.width * 2, pattern.height * 2), Image.Resampling.NEAREST)


def _canonical_frame(pattern, position):
    x, y = position
    return _frame((2560, 1440), (_canonical_pattern(pattern), (x * 2, y * 2)))


def test_exact_size_overlay_precedes_base_and_frame_size_is_part_of_cache_key(recognizer):
    target = "menu/button_assets.png"
    base, native_720, native_900 = (_pattern(i) for i in range(3))
    p0, p1, p2 = (350, 100), (620, 230), (120, 330)
    _save(GROUP / target, _canonical_frame(base, p0))
    _save(GROUP / "_resolutions/1280x720" / target, _frame((1280, 720), (native_720, p1)))
    _save(GROUP / "_resolutions/1600x900" / target, _frame((1600, 900), (native_900, p2)))

    recognizer.screenshot = _frame((1280, 720), (base, p0), (native_720, p1))
    assert recognizer.find_image_element(target, 0.95) == (628, 236)
    assert recognizer.find_image_element(target, 0.95, my_crop=(580, 190, 700, 290)) == (48, 46)

    recognizer.screenshot = _frame((1600, 900), (base, p0), (native_900, p2))
    assert recognizer.find_image_element(target, 0.95) == (128, 336)

    recognizer.screenshot = _frame((1280, 720), (base, p0))
    assert recognizer.find_image_element(target, 0.95) == (358, 106)
    recognizer.screenshot = _frame((1440, 720), (base, p0), (native_720, p1))
    assert recognizer.find_image_element(target, 0.95) == (358, 106)


def test_invalid_positioned_overlay_falls_back_to_existing_theme_resource(recognizer):
    target = "menu/button_assets.png"
    base, dark = _pattern(3), _pattern(4)
    _save(GROUP / target, _canonical_frame(base, (200, 200)))
    _save(GROUP / "_resolutions/1280x720" / target, dark)
    _save(Path("assets/images/dark/share/_resolutions/1280x720") / target, _frame((1280, 720), (dark, (500, 200))))
    recognizer.screenshot = _frame((1280, 720), (base, (200, 200)), (dark, (500, 200)))

    assert recognizer.find_image_element(target, 0.95) == (208, 206)


def test_multiple_targets_use_native_image_then_base(recognizer):
    target = "menu/token.png"
    base, native = _pattern(5), _pattern(6)
    _save(GROUP / target, _canonical_pattern(base))
    _save(GROUP / "_resolutions/1280x720" / target, native)
    recognizer.screenshot = _frame((1280, 720), (native, (110, 100)), (native, (170, 130)), (base, (250, 180)))

    assert set(recognizer.find_image_with_multiple_targets(target, 0.95)) == {(118, 106), (178, 136)}
    recognizer.screenshot = _frame((1280, 720), (base, (250, 180)))
    assert recognizer.find_image_with_multiple_targets(target, 0.95) == [(258, 186)]


def test_overlay_without_base_is_available_only_at_its_exact_resolution(recognizer):
    target = "menu/token.png"
    native = _pattern(7)
    _save(GROUP / "_resolutions/1280x720" / target, native)
    recognizer.screenshot = _frame((1280, 720), (native, (110, 100)))
    assert recognizer.find_image_element(target, 0.95) == (118, 106)

    recognizer.screenshot = _frame((1600, 900), (native, (110, 100)))
    assert recognizer.find_image_element(target, 0.95) is None
