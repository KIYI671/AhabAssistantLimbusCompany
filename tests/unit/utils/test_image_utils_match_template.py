import numpy as np

from utils.image_utils import ImageUtils


def test_match_template_returns_none_when_screenshot_smaller_than_template():
    small = np.zeros((20, 20), dtype=np.uint8)
    tmpl = np.zeros((40, 40), dtype=np.uint8)

    assert ImageUtils.match_template(small, tmpl, None) == (None, 0.0)
    assert ImageUtils.match_template(small, tmpl, (0, 0, 10, 10)) == (None, 0.0)
    assert ImageUtils.match_template(np.zeros((0, 0), dtype=np.uint8), tmpl, None) == (None, 0.0)


def test_match_template_matches_valid_synthetic_image():
    canvas = np.zeros((200, 200), dtype=np.uint8)
    rng = np.random.default_rng(42)
    tmpl = rng.integers(50, 255, size=(20, 30), dtype=np.uint8)
    canvas[80:100, 100:130] = tmpl

    center_full, score_full = ImageUtils.match_template(canvas, tmpl, None)
    assert center_full == (115, 90)
    assert score_full > 0.99

    center_crop, score_crop = ImageUtils.match_template(canvas, tmpl, (90, 70, 140, 110))
    assert center_crop == (115, 90)
    assert score_crop > 0.99


def test_match_template_with_multiple_targets_returns_empty_when_smaller():
    small = np.zeros((10, 10), dtype=np.uint8)
    tmpl = np.zeros((30, 30), dtype=np.uint8)

    assert ImageUtils.match_template_with_multiple_targets(small, tmpl, 0.8) == []
