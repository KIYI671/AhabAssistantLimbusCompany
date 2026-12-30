from tasks.daily import luxcavation


def test_thread_luxcavation_switches_from_exp_page_instead_of_pressing_esc(monkeypatch):
    switched = False
    esc_count = 0

    class FakeAuto:
        model = "clam"

        def take_screenshot(self):
            return object()

        def find_element(self, target, **kwargs):
            if target == "teams/identify_assets.png":
                return (100, 100) if switched else None
            if target in ("home/first_prompt_assets.png", "home/back_assets.png", "luxcavation/exp_enter.png"):
                return (100, 100)
            return None

        def click_element(self, target, **kwargs):
            nonlocal switched
            if target == "luxcavation/thread_assets.png":
                switched = True
                return True
            return False

        def key_press(self, key):
            nonlocal esc_count
            if key == "esc":
                esc_count += 1

    monkeypatch.setattr(luxcavation, "auto", FakeAuto())
    monkeypatch.setattr(luxcavation, "sleep", lambda _s: None)

    luxcavation.thread_luxcavation(combat_count=1)
    assert switched is True
    assert esc_count == 0


def test_thread_luxcavation_stops_after_repeated_failed_returns(monkeypatch):
    esc_count = 0

    class StuckAuto:
        model = "clam"

        def take_screenshot(self):
            return object()

        def find_element(self, target, **kwargs):
            if target in ("home/first_prompt_assets.png", "home/back_assets.png"):
                return (100, 100)
            return None

        def click_element(self, target, **kwargs):
            return False

        def key_press(self, key):
            nonlocal esc_count
            if key == "esc":
                esc_count += 1

    monkeypatch.setattr(luxcavation, "auto", StuckAuto())
    monkeypatch.setattr(luxcavation, "sleep", lambda _s: None)

    luxcavation.thread_luxcavation(combat_count=1)
    assert esc_count == 5
