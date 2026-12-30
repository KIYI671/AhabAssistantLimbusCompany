"""
模板图片按设定分辨率缩放后缓存；分辨率改变后（例如 MuMu 自动适配模拟器分辨率）要用新尺寸的模板。
"""

SCENARIO = r"""
import json
from pathlib import Path

from PIL import Image

from module.automation import auto
from module.config import cfg

Path("assets/images/share/probe").mkdir(parents=True)
Image.new("RGB", (144, 144)).save("assets/images/share/probe/probe.png")

sizes = []
for win_size in (1080, 1440, 1080):
    cfg.set_value("set_win_size", win_size)
    template, _ = auto._load_template_for_path("probe/probe.png", "share", cacheable=True)
    sizes.append(list(template.shape[:2]))
print(json.dumps(sizes))
"""


def test_templates_follow_the_configured_resolution_after_it_changes(run_scenario):
    assert run_scenario(SCENARIO) == [[108, 108], [144, 144], [108, 108]]
