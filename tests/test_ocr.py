from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from rapidocr.utils.output import RapidOCROutput

from module.ocr import ocr


@pytest.mark.parametrize(("width", "height"), [(2880, 111), (111, 2880), (2560, 1440)])
def test_ocr_resize_maps_back_to_original_dimensions(width, height):
    image = np.zeros((height, width, 3), dtype=np.uint8)
    resized, record = ocr.engine.preprocess_img(image)
    ratios = record["preprocess"]
    assert resized.shape[1] * ratios["ratio_w"] == pytest.approx(width)
    assert resized.shape[0] * ratios["ratio_h"] == pytest.approx(height)


def test_ocr_removes_padding_from_image_and_boxes(monkeypatch):
    crop = np.zeros((40, 80), dtype=np.uint8)

    def detect(image):
        pad = (image.shape[0] - crop.shape[0]) // 2
        assert pad > 0
        boxes = np.array([[[0, 0], [pad + 50, pad + 5], [100, 60], [pad + 2, pad + 35]]], dtype=np.float32)
        return RapidOCROutput(img=image, boxes=boxes, txts=("test",))

    monkeypatch.setattr(ocr, "engine", detect)
    result = ocr.run(crop)
    assert result.img.shape == crop.shape
    np.testing.assert_array_equal(result.boxes, [[[0, 0], [50, 5], [79, 39], [2, 35]]])


def test_ocr_recognizes_tightly_cropped_pass_title():
    assets = Path(__file__).resolve().parents[1] / "assets" / "images"
    with Image.open(assets / "default/zh_cn/schemacraft/schemacraft_pass_assets.png") as template:
        gray = template.convert("L")
        result = ocr.run(gray.crop(gray.getbbox()))
    assert "".join(result.txts or ()) == "图式构筑通行证"
