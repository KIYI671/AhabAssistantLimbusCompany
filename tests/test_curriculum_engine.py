"""主状态机测试：选课纠错、预填槽、战斗迟滞、剧情跳过、通知关闭与 30 天全流程。"""

from __future__ import annotations

from tasks.event.curriculum import config as C
from tasks.event.curriculum import engine as engine_mod
from tasks.event.curriculum.engine import CurriculumEngine
from tasks.event.curriculum.vision import SlotReading


class _FakeCtrl:
    def __init__(self, views=None):
        self.clicks: list[tuple[tuple[int, int], str]] = []
        self._views = list(views or ["frame"])
        self._idx = 0

    def capture(self, interval=None):
        if not self._views:
            return None
        v = self._views[min(self._idx, len(self._views) - 1)]
        self._idx += 1
        return v

    def click(self, point_base, label, *, offset=True):
        self.clicks.append((point_base, label))


class _StubVision:
    def __init__(self):
        self.stage = "SELECT"
        self.day = 1
        self.battle = False
        self.schedule = True
        self.exam_prep = False
        self.already_done = False
        self.event_clear = False
        self.next_stage = False
        self.story = None
        self.expanded = False
        self.confirm = None
        self.notice = None
        self.slots: list[str | None] = [None, None, None]

    def is_battle(self, _v):
        return self.battle

    def gear_green_ratio(self, _v):
        return 0.2 if self.battle else 0.0

    def is_class(self, _v):
        return self.stage == "CLASS"

    def is_schedule(self, _v):
        return self.schedule

    def is_exam_prep(self, _v):
        return self.exam_prep

    def is_already_done(self, _v):
        return self.already_done

    def is_event_clear(self, _v):
        return self.event_clear

    def is_next_stage(self, _v):
        return self.next_stage

    def class_transition(self, _v):
        return self.stage != "CLASS"

    def story_hit(self, _v):
        return self.story

    def is_story_expanded(self, _v):
        return self.expanded

    def confirm_best(self, _v):
        return self.confirm, None, None

    def notice_hit(self, _v):
        return self.notice

    def match(self, _v, _name, _roi, _thr):
        return None

    def detect_stage(self, _v):
        return self.stage

    def read_day(self, _v):
        return self.day

    def read_slots(self, _v):
        return [
            SlotReading(i + 1, t, "filled" if t else "empty") for i, t in enumerate(self.slots)
        ]

    def diagnose(self, _v):
        return "stub"


def test_verify_and_correct_cancels_and_refills_left_shifted_slots(monkeypatch):
    monkeypatch.setattr(engine_mod.time, "sleep", lambda *_: None)
    vis = _StubVision()
    vis.slots = ["李箱", "良秀", "浮士德"]  # 期望 ["李箱", "堂吉诃德", "浮士德"]

    class _SimCtrl(_FakeCtrl):
        def click(self, pt, label, *, offset=True):
            super().click(pt, label, offset=offset)
            for idx, center in C.SLOT_CENTERS.items():
                if pt == center:
                    del vis.slots[idx - 1]
                    vis.slots.append(None)
                    return
            for name, tpt in C.TEACHER_POINTS.items():
                if pt == tpt and None in vis.slots:
                    vis.slots[vis.slots.index(None)] = name
                    return

    ctrl = _SimCtrl()
    eng = CurriculumEngine(plan=C.CurriculumPlan.load(), ctrl=ctrl, vision=vis)
    ok = eng._verify_and_correct(["李箱", "堂吉诃德", "浮士德"], [0, 1, 2])
    assert ok is True
    assert vis.slots == ["李箱", "堂吉诃德", "浮士德"]


def test_battle_guard_holds_briefly_while_is_battle_is_immediate(monkeypatch):
    clock = {"t": 100.0}
    monkeypatch.setattr(engine_mod.time, "monotonic", lambda: clock["t"])

    vis = _StubVision()
    ctrl = _FakeCtrl()
    eng = CurriculumEngine(plan=C.CurriculumPlan.load(), ctrl=ctrl, vision=vis)

    vis.battle = True
    assert eng.is_battle("f1") is True

    # 回合转场 1s 齿轮消失：is_battle 立刻 False，battle_guard 仍拦截对话点击
    vis.battle = False
    clock["t"] += 1.0
    assert eng.is_battle("f2") is False
    assert eng.battle_guard("f2") is True
    eng.step_dialogue("f2")
    assert ctrl.clicks == []

    # 超过 4s 迟滞窗口后恢复允许点击
    clock["t"] += C.BATTLE_GEAR_HOLD_SECONDS
    assert eng.battle_guard("f3") is False
    eng.step_dialogue("f3")
    assert len(ctrl.clicks) == 1


def test_skip_story_does_not_click_menu_when_already_expanded(monkeypatch):
    monkeypatch.setattr(engine_mod.time, "sleep", lambda *_: None)
    vis = _StubVision()
    vis.story = ("menu", C.STORY_MENU_CLICK, 0.95)
    vis.expanded = True
    vis.confirm = (C.STORY_CONFIRM_CLICK[0], C.STORY_CONFIRM_CLICK[1], 0.98)

    ctrl = _FakeCtrl()
    eng = CurriculumEngine(plan=C.CurriculumPlan.load(), ctrl=ctrl, vision=vis)
    eng.skip_story()

    clicked_pts = [pt for pt, _ in ctrl.clicks]
    assert C.STORY_MENU_CLICK not in clicked_pts
    assert clicked_pts == [C.STORY_SKIP_ARROW_CLICK, C.STORY_CONFIRM_CLICK]


def test_dismiss_notice_verifies_closed(monkeypatch):
    monkeypatch.setattr(engine_mod.time, "sleep", lambda *_: None)
    vis = _StubVision()
    vis.notice = (957, 770, 0.95)

    class _ClosingCtrl(_FakeCtrl):
        def click(self, pt, label, *, offset=True):
            super().click(pt, label, offset=offset)
            vis.notice = None

    ctrl = _ClosingCtrl()
    eng = CurriculumEngine(plan=C.CurriculumPlan.load(), ctrl=ctrl, vision=vis)
    assert eng.dismiss_notice() is True
    assert len(ctrl.clicks) == 1


def test_full_30_day_simulated_run(monkeypatch):
    monkeypatch.setattr(engine_mod.time, "sleep", lambda *_: None)
    plan = C.CurriculumPlan.load()
    vis = _StubVision()
    vis.day = 1

    def _sync_stage_for_day():
        if vis.day > 30:
            vis.stage = "UNKNOWN"
            vis.event_clear = True
            return
        if plan.is_exam(vis.day):
            vis.stage = "EXAM_PREP"
            vis.schedule = False
            vis.exam_prep = True
        else:
            vis.stage = "SELECT"
            vis.schedule = True
            vis.exam_prep = False
            vis.slots = [None, None, None]
            for s in plan.preset_slots(vis.day):
                vis.slots[s - 1] = plan.expected(vis.day)[s - 1]

    _sync_stage_for_day()

    class _Sim30Ctrl(_FakeCtrl):
        def click(self, pt, label, *, offset=True):
            super().click(pt, label, offset=offset)
            if pt in (C.COURSE_START_CENTER, C.EXAM_CHECK_CENTER):
                vis.day += 1
                _sync_stage_for_day()
                return
            for name, tpt in C.TEACHER_POINTS.items():
                if pt == tpt and None in vis.slots:
                    vis.slots[vis.slots.index(None)] = name
                    return

    eng = CurriculumEngine(plan=plan, ctrl=_Sim30Ctrl(), vision=vis)
    results = eng.run(max_day=30)
    assert len(results) == 30
    assert all(ok for _, _, ok in results)
    assert [d for d, kind, _ in results if kind == "exam"] == [6, 12, 18, 24]


def test_fight_battle_skips_next_stage_ocr_while_green_gear_visible(monkeypatch):
    """战斗动画期间只要绿色齿轮仍在，就不应触发 is_next_stage 的 OCR 探测。"""
    clock = {"t": 0.0}

    def fake_sleep(dt):
        clock["t"] += dt

    monkeypatch.setattr(engine_mod.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(engine_mod.time, "sleep", fake_sleep)

    vis = _StubVision()
    vis.battle = True  # gear_green_ratio 返回 0.2 (>= 0.05)
    probe_calls = 0

    def spy_next_stage(_v):
        nonlocal probe_calls
        probe_calls += 1
        return False

    vis.is_next_stage = spy_next_stage
    eng = CurriculumEngine(plan=C.CurriculumPlan.load(), ctrl=_FakeCtrl(), vision=vis)
    reason = eng.fight_battle(should_stop=lambda: clock["t"] >= 6.0)
    assert reason == "stop"
    assert probe_calls == 0, f"齿轮仍在时不应触发 OCR 探测，实际调用 {probe_calls} 次"
