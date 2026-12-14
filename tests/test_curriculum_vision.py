"""画面识别测试：绿色齿轮、悬停确认框双模板、按需彩色裁剪、帧内 OCR 与模板缓存。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from tasks.event.curriculum import config as C
from tasks.event.curriculum.vision import ScreenView, Vision, teacher_from_text

DATA_DIR = Path(__file__).resolve().parent / "data"


def _paste_rgb(patch_path: Path, xy: tuple[int, int]) -> ScreenView:
    canvas = np.zeros((1080, 1920, 3), dtype=np.uint8)
    patch = np.array(Image.open(patch_path).convert("RGB"))
    x, y = xy
    h, w = patch.shape[:2]
    canvas[y : y + h, x : x + w] = patch
    pil_img = Image.fromarray(canvas)
    gray = np.array(pil_img.convert("L"))
    return ScreenView(gray=gray, size=(1920, 1080), pil_image=pil_img)


def _paste_gray(patch_path: Path, xy: tuple[int, int], size: tuple[int, int] = (1920, 1080)) -> ScreenView:
    w, h = size
    canvas = np.zeros((h, w), dtype=np.uint8)
    patch = np.array(Image.open(patch_path).convert("L"))
    x, y = xy
    ph, pw = patch.shape[:2]
    canvas[y : y + ph, x : x + pw] = patch
    return ScreenView(gray=canvas, size=size)


def test_battle_gear_positive_and_lazy_color_crop():
    view = _paste_rgb(DATA_DIR / "battle_gear_roi.png", (1806, 20))
    vis = Vision()
    ratio = vis.gear_green_ratio(view)
    assert ratio is not None and ratio >= C.BATTLE_GEAR_GREEN_MIN
    assert vis.is_battle(view) is True
    # 按需裁剪不应触发整帧 RGB 物化
    assert view._color is None


@pytest.mark.parametrize(
    "name",
    [
        "neg_class_speed_tr.png",
        "neg_course_clear_tr.png",
        "neg_day26_stuck_tr.png",
        "neg_exam_prep_tr.png",
        "neg_gold_gear_tr.png",
        "neg_story_confirm_tr.png",
    ],
)
def test_battle_gear_negatives_all_zero(name):
    view = _paste_rgb(DATA_DIR / name, (1680, 0))
    vis = Vision()
    ratio = vis.gear_green_ratio(view)
    assert ratio is not None and ratio < C.BATTLE_GEAR_GREEN_MIN
    assert vis.is_battle(view) is False


def test_story_confirm_hover_and_normal_both_match():
    vis = Vision()
    # 非悬停态 (1920x1080)
    off_view = _paste_gray(DATA_DIR / "story_confirm_roi_off.png", (940, 690))
    hit_off, s_off, _ = vis.confirm_best(off_view)
    assert hit_off is not None and s_off is not None and s_off >= 0.75

    # 真实悬停态 (1600x900)
    hov_x, hov_y, _, _ = C.scale_roi(C.STORY_CONFIRM_ROI, (1600, 900))
    hov_view = _paste_gray(DATA_DIR / "story_confirm_roi_hover_real1600.png", (hov_x, hov_y), size=(1600, 900))
    hit_hov, _, s_hov = vis.confirm_best(hov_view)
    assert hit_hov is not None and s_hov is not None and s_hov >= 0.75


@pytest.mark.parametrize(
    "name",
    ["neg_confirm_battle.png", "neg_confirm_exam.png", "neg_confirm_notice.png", "neg_confirm_select.png"],
)
def test_story_confirm_negatives_do_not_match(name):
    vis = Vision()
    view = _paste_gray(DATA_DIR / name, (940, 690))
    assert vis.confirm_best(view)[0] is None


def test_union_ocr_cached_within_same_frame():
    calls = 0

    class _FakeOCR:
        def run(self, _img):
            nonlocal calls
            calls += 1
            return SimpleNamespace(txts=["课程开始"])

    vis = Vision(ocr_engine=_FakeOCR())
    v1 = ScreenView(gray=np.zeros((1080, 1920), dtype=np.uint8), size=(1920, 1080))
    v2 = ScreenView(gray=np.zeros((1080, 1920), dtype=np.uint8), size=(1920, 1080))

    assert vis.is_schedule(v1) is True
    assert vis.is_exam_prep(v1) is False
    assert vis.has_select_text(v1, C.TEXT_COURSE_START) is True
    assert calls == 1  # 同一帧只 OCR 一次

    assert vis.is_schedule(v2) is True
    assert calls == 2  # 换帧才重新 OCR


def test_scaled_template_cache_reused_at_non_1080p(monkeypatch):
    import cv2

    calls = 0
    real_resize = cv2.resize

    def spy_resize(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real_resize(*args, **kwargs)

    monkeypatch.setattr(cv2, "resize", spy_resize)
    vis = Vision()
    view = ScreenView(gray=np.zeros((900, 1600), dtype=np.uint8), size=(1600, 900))
    for _ in range(5):
        vis.match(view, "gong", C.BATTLE_GONG_ROI, 0.99)
    assert calls == 1


def test_read_slots_x_scale_on_ultrawide_and_keyword_lookup():
    assert teacher_from_text("对通过镜子所见的自我与世界的形而上学探究") == "李箱"
    assert teacher_from_text("醉手野话") == "醉手夜客"

    w, h = 2560, 1080
    view = ScreenView(gray=np.zeros((h, w), dtype=np.uint8), size=(w, h))
    cx_union = (1700 - C.SLOT_TEXT_UNION_ROI[0]) * (w / C.BASE_WIDTH)
    fake_box = [[cx_union - 10, 10], [cx_union + 10, 10], [cx_union + 10, 30], [cx_union - 10, 30]]

    class _FakeOCR:
        def run(self, _img):
            return SimpleNamespace(txts=["醉手野话"], boxes=[fake_box])

    readings = Vision(ocr_engine=_FakeOCR()).read_slots(view)
    assert readings[2].teacher == "醉手夜客" and readings[2].status == "filled"
