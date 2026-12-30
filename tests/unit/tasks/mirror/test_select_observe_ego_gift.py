from types import SimpleNamespace
from unittest.mock import MagicMock

from tasks.mirror import mirror as mod


def test_select_observe_ego_gift_crops_level_search_and_restores_offset(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    monkeypatch.setattr(mod, "cfg", SimpleNamespace(set_win_size=1440))
    gift_box = (156, 445, 1584, 1247)
    monkeypatch.setattr(mod.ImageUtils, "load_image", staticmethod(lambda *args, **kwargs: object()))
    monkeypatch.setattr(mod.ImageUtils, "get_bbox", staticmethod(lambda *args, **kwargs: gift_box))

    level_crops = []
    auto = MagicMock()
    auto.find_language_text.return_value = False

    def find_element(target, **kwargs):
        if target == "mirror/road_to_mir/observe_ego_gift/bleed.png":
            return (300, 200)
        if target == "mirror/road_to_mir/observe_ego_gift/burn.png":
            return (150, 200)
        if target == "mirror/road_to_mir/observe_ego_gift/Level_I.png":
            level_crops.append(kwargs.get("my_crop"))
            return (100, 50)
        return None

    auto.find_element.side_effect = find_element
    monkeypatch.setattr(mod, "auto", auto)

    mirror = mod.Mirror.__new__(mod.Mirror)
    mirror.observe_bbox = (0, 0, 1565, 454)
    mirror.observe_ego_gift_selected = ["burn_1_1_1"]
    mirror.select_observe_ego_gift()

    assert level_crops == [gift_box]
    # Full-screen coordinate: (156 + 100, 445 + 50 + 80 * 1.0) = (256, 575)
    assert (256, 575.0) in [call.args for call in auto.mouse_click.call_args_list]
