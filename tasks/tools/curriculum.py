"""切磋啄春特训：内联课表、2560×1440 坐标与主状态机。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from module.automation import auto
from module.config import cfg
from module.game_and_screen import screen
from module.logger import log
from tasks.tools.curriculum_vision import (
    BASE_HEIGHT,
    BASE_WIDTH,
    BATTLE_GEAR_GREEN_MIN,
    BATTLE_GEAR_HOLD_SECONDS,
    BATTLE_GONG_ROI,
    BATTLE_GONG_THRESHOLD,
    SELECT_BUTTON_UNION_ROI,
    SLOT_TEXT_ROIS,
    SPEED_MAX_CONFIRM_THRESHOLD,
    SPEED_MAX_ROI,
    CurriculumVision,
    SlotReading,
    scale_point,
)
from utils.path_manager import path_manager

DEFAULT_MAX_DAY = 30
NUM_SLOTS = 3
CLEAR_HOVER_POINT = (1440, 53)
SLOT_CENTERS = {1: (1839, 460), 2: (2052, 460), 3: (2263, 460)}
COURSE_START_CENTER = (2243, 1333)
EXAM_CHECK_CENTER = (2260, 1329)
DIALOGUE_CENTER = (1280, 1147)
SPEED_CENTER = (2368, 111)
STORY_MENU_CLICK = (2380, 97)
STORY_SKIP_ARROW_CLICK = (1752, 97)
STORY_CONFIRM_CLICK = (1509, 988)
GRID_ROWS_Y = (1167, 1313)
GRID_COLS_X = (193, 429, 667, 903, 1139, 1373)
ROW1_NAMES = ("李箱", "堂吉诃德", "格里高尔", "默尔索", "良秀", "希斯克利夫")
ROW2_NAMES = ("浮士德", "以实玛利", "鸿璐", "奥提斯", "罗佳", "醉手夜客")
TEACHER_POINTS: dict[str, tuple[int, int]] = {
    **{name: (GRID_COLS_X[i], GRID_ROWS_Y[0]) for i, name in enumerate(ROW1_NAMES)},
    **{name: (GRID_COLS_X[i], GRID_ROWS_Y[1]) for i, name in enumerate(ROW2_NAMES)},
}

STORY_SETTLE_SECONDS = 0.7
STORY_WAIT_TIMEOUT = 1.5
STORY_WAIT_POLL = 0.25
STORY_CAPTURE_INTERVAL = 0.2
NOTICE_DISMISS_ROUNDS = 3
NOTICE_SETTLE_SECONDS = 0.45
BATTLE_NO_GONG_TIMEOUT = 40.0
BATTLE_MAX_SECONDS = 200.0
BATTLE_MAX_NONE_FRAMES = 10
BATTLE_PROBE_AFTER = 2.0
BATTLE_PROBE_INTERVAL = 1.0
BATTLE_MAX_ITERATIONS = 80
BATTLE_CLICK_INTERVAL = 0.8
BATTLE_CAPTURE_INTERVAL = 0.3
CLASS_CLICK_INTERVAL = 0.5
CLASS_OBSERVE_INTERVAL = 0.2
CLASS_MAX_SECONDS = 90.0
CLASS_MAX_NONE_FRAMES = 5
MAX_CLASS_TIMEOUTS = 3
MAX_DAY_ATTEMPTS = 3
MAX_STORY_ROUNDS = 8
MAX_BATTLE_TIMEOUTS = 2
MAX_NOTICE_INTERRUPTS = 6
MAX_CAPTURE_NONE_STREAK = 20
MAX_MAIN_LOOP = 8000
MAX_CORRECTION_ROUNDS = 3
MAX_CANCEL_ITERATIONS = 6
LEAVE_POLLS = 15
LEAVE_POLL_INTERVAL = 0.2
LEAVE_CAPTURE_INTERVAL = 0.15
SLOT_STABLE_TIMEOUT = 0.6
SLOT_STABLE_POLL = 0.08
SLOT_CHANGE_TIMEOUT = 0.45
SLOT_CAPTURE_INTERVAL = 0.15

_DAY_STATUS = {"left": "success", "notice": "notice", "timeout": "failed", "stop": "stopped"}

_PLAN_ROWS: tuple[tuple, ...] = (
    (1, "courses", ("李箱", "李箱", "李箱")),
    (2, "courses", ("堂吉诃德", "堂吉诃德", "李箱")),
    (3, "courses", ("浮士德", "李箱", "堂吉诃德")),
    (4, "courses", ("格里高尔", "浮士德", "李箱")),
    (5, "courses", ("鸿璐", "李箱", "浮士德")),
    (6, "exam"),
    (7, "courses", ("以实玛利", "堂吉诃德", "浮士德")),
    (8, "courses", ("浮士德", "鸿璐", "堂吉诃德")),
    (9, "courses", ("默尔索", "以实玛利", "格里高尔")),
    (10, "courses", ("浮士德", "默尔索", "堂吉诃德")),
    (11, "courses", ("奥提斯", "格里高尔", "默尔索")),
    (12, "exam"),
    (13, "courses", ("良秀", "堂吉诃德", "格里高尔")),
    (14, "courses", ("以实玛利", "浮士德", "奥提斯")),
    (15, "courses", ("罗佳", "鸿璐", "格里高尔")),
    (16, "courses", ("默尔索", "格里高尔", "奥提斯")),
    (17, "courses", ("格里高尔", "良秀", "罗佳")),
    (18, "exam"),
    (19, "courses", ("希斯克利夫", "李箱", "良秀")),
    (20, "courses", ("希斯克利夫", "浮士德", "以实玛利")),
    (21, "courses", ("醉手夜客", "鸿璐", "良秀")),
    (22, "courses", ("罗佳", "醉手夜客", "鸿璐")),
    (23, "courses", ("希斯克利夫", "以实玛利", "奥提斯")),
    (24, "exam"),
    (25, "courses", ("ZZZ", "浮士德", "希斯克利夫"), (1,)),
    (26, "courses", ("希斯克利夫", "浮士德", "以实玛利")),
    (27, "courses", ("罗佳", "醉手夜客", "鸿璐")),
    (28, "courses", ("醉手夜客", "鸿璐", "罗佳")),
    (29, "courses", ("希斯克利夫", "浮士德", "以实玛利")),
    (30, "courses", ("希斯克利夫", "浮士德", "以实玛利")),
)


def teacher_point(name: str) -> tuple[int, int] | None:
    """返回老师卡在 2560×1440 基准下的点击中心。"""
    return TEACHER_POINTS.get(name)


@dataclass
class DayPlan:
    day: int
    type: str
    courses: list[str] | None = None
    preset: list[int] | None = None


@dataclass
class CurriculumPlan:
    event: str = "切磋啄春 复刻"
    days: dict[int, DayPlan] = field(default_factory=dict)

    def get(self, day: int) -> DayPlan | None:
        return self.days.get(day)

    def sorted_days(self) -> list[int]:
        return sorted(self.days)

    def is_exam(self, day: int) -> bool:
        day_plan = self.days.get(day)
        return bool(day_plan and day_plan.type == "exam")

    def expected(self, day: int) -> list[str] | None:
        day_plan = self.days.get(day)
        if day_plan and day_plan.type == "courses" and day_plan.courses:
            return list(day_plan.courses[:NUM_SLOTS])
        return None

    def preset_slots(self, day: int) -> list[int]:
        day_plan = self.days.get(day)
        return list(day_plan.preset or []) if day_plan else []

    def manual_slots(self, day: int) -> list[tuple[int, str]]:
        expected = self.expected(day) or []
        preset = set(self.preset_slots(day))
        return [(i + 1, name) for i, name in enumerate(expected) if (i + 1) not in preset]

    @classmethod
    def load(cls) -> CurriculumPlan:
        days: dict[int, DayPlan] = {}
        for row in _PLAN_ROWS:
            courses = list(row[2]) if len(row) > 2 else None
            preset = list(row[3]) if len(row) > 3 else None
            days[row[0]] = DayPlan(row[0], row[1], courses, preset)
        return cls(event="切磋啄春 复刻", days=days)


class CurriculumEngine:
    """30 天切磋啄春特训主状态机。"""

    def __init__(
        self,
        plan: CurriculumPlan | None = None,
        vision: CurriculumVision | None = None,
        on_day=None,
        on_action=None,
        capture_fn=None,
        click_fn=None,
    ):
        self.plan = plan if plan is not None else CurriculumPlan.load()
        self.vision = vision if vision is not None else CurriculumVision()
        self.on_day = on_day
        self.on_action = on_action
        self._capture_fn = capture_fn
        self._click_fn = click_fn
        self._frame_size = (BASE_WIDTH, BASE_HEIGHT)
        self.abort_requested = False
        self._max_speed_confirmed = False
        self._story_fail_streak = 0
        self._battle_last_seen = float("-inf")
        self._pending_frame = None

    @staticmethod
    def _effective_interval(interval: float | None) -> float | None:
        if interval is None:
            return None
        global_iv = getattr(cfg, "screenshot_interval", None)
        if isinstance(global_iv, (int, float)) and global_iv > 0:
            return max(float(global_iv), float(interval))
        return None

    @staticmethod
    def _stopped(should_stop) -> bool:
        return bool(should_stop and should_stop())

    def _remember_frame(self, frame) -> None:
        size = getattr(frame, "size", None)
        try:
            width, height = int(size[0]), int(size[1])
        except (TypeError, ValueError, IndexError):
            return
        if width > 0 and height > 0:
            self._frame_size = (width, height)

    def _capture(self, interval: float | None = None):
        if self._capture_fn is not None:
            try:
                frame = self._capture_fn(interval=interval)
            except TypeError:
                frame = self._capture_fn()
        else:
            frame = auto.take_screenshot(gray=False, interval=self._effective_interval(interval))
        self._remember_frame(frame)
        return frame

    def _clear_hover(self) -> None:
        try:
            if cfg.simulator or (
                cfg.background_click and cfg.win_input_type != "foreground" and not screen.handle.isActive
            ):
                return
            left, top, right, bottom = screen.handle.rect(True)
            if right > left and bottom > top:
                bx, by = scale_point(CLEAR_HOVER_POINT, (right - left, bottom - top))
                auto.mouse_to_blank((left + bx, top + by))
        except Exception as exc:
            log.debug(f"鼠标移开空白点失败，忽略本次防悬停：{exc!r}")

    def _emit_action(self, label: str) -> None:
        if self.on_action is None:
            return
        try:
            self.on_action(label)
        except Exception as exc:
            log.debug(f"on_action 回调异常：{exc!r}")

    def _click(self, point: tuple[int, int], label: str) -> None:
        log.info(label)
        self._emit_action(label)
        if self._click_fn is not None:
            self._click_fn(point, label)
            return
        shot = getattr(auto, "screenshot", None)
        if shot is not None:
            self._remember_frame(shot)
        elif self._frame_size == (BASE_WIDTH, BASE_HEIGHT) and hasattr(auto, "take_screenshot"):
            self._remember_frame(auto.take_screenshot(gray=False))
        px, py = scale_point(point, self._frame_size)
        auto.mouse_action_with_pos((px, py), offset=False)
        self._clear_hover()

    def _notify_day(self, day: int, max_day: int, day_type: str) -> bool:
        try:
            if self.on_day:
                self.on_day(day, max_day, day_type)
            return True
        except Exception as exc:
            log.debug(f"on_day 回调异常：{exc!r}")
            return False

    def is_battle(self, frame=None) -> bool:
        frame = self._capture() if frame is None else frame
        if frame is not None and self.vision.is_battle(frame):
            self._battle_last_seen = time.monotonic()
            return True
        return False

    def battle_guard(self, frame=None) -> bool:
        return self.is_battle(frame) or (time.monotonic() - self._battle_last_seen) < BATTLE_GEAR_HOLD_SECONDS

    def step_dialogue(self) -> None:
        self._click(DIALOGUE_CENTER, "推进对话")

    def ensure_max_speed(self, should_stop=None, entry_frame=None) -> None:
        if self._max_speed_confirmed:
            return
        pending = entry_frame
        for attempt in range(5):
            if self._stopped(should_stop):
                return
            frame = pending if pending is not None else self._capture()
            pending = None
            if frame is not None and self.vision.match(
                frame, "speed_max_btn", SPEED_MAX_ROI, SPEED_MAX_CONFIRM_THRESHOLD
            ):
                self._max_speed_confirmed = True
                return
            if attempt < 4:
                self._click(SPEED_CENTER, "切换倍速")

    def dismiss_notice(self, should_stop=None, entry_frame=None) -> bool:
        frame = entry_frame if entry_frame is not None else self._capture()
        if frame is None:
            return False
        hit = self.vision.notice_hit(frame)
        for rnd in range(NOTICE_DISMISS_ROUNDS + 1):
            if self._stopped(should_stop):
                return False
            if frame is not None and not hit:
                if rnd:
                    self._pending_frame = frame
                return True
            if rnd == NOTICE_DISMISS_ROUNDS:
                break
            if hit:
                self._click((hit[0], hit[1]), "关闭通知弹窗")
            time.sleep(NOTICE_SETTLE_SECONDS)
            frame = self._capture()
            hit = self.vision.notice_hit(frame) if frame is not None else None
        return False

    def _wait_until(self, predicate, should_stop=None) -> bool:
        deadline = time.monotonic() + STORY_WAIT_TIMEOUT
        while time.monotonic() < deadline and not self._stopped(should_stop):
            if predicate(self._capture(interval=STORY_CAPTURE_INTERVAL)):
                return True
            time.sleep(STORY_WAIT_POLL)
        return False

    def skip_story(self, should_stop=None, entry_frame=None) -> bool:
        if entry_frame is not None and self.vision.is_story_expanded(entry_frame):
            frame = entry_frame
        else:
            time.sleep(STORY_SETTLE_SECONDS)
            frame = self._capture(interval=STORY_CAPTURE_INTERVAL)
        if frame is None or self.vision.is_class(frame):
            return False
        hit = self.vision.story_hit(frame)
        if hit is None or self._stopped(should_stop):
            return False
        if hit[0] == "confirm":
            self._story_fail_streak = 0
            self._click(STORY_CONFIRM_CLICK, "剧情跳过③确认")
            return True
        if not self.vision.is_story_expanded(frame):
            self._click(hit[1] if hit[0] == "menu" else STORY_MENU_CLICK, "剧情跳过①菜单键")
            if not self._wait_until(lambda v: v is not None and self.vision.is_story_expanded(v), should_stop):
                return False
            if self._stopped(should_stop):
                return False
        self._click(STORY_SKIP_ARROW_CLICK, "剧情跳过②快进")
        if not self._wait_until(lambda v: v is not None and self.vision.confirm_hit(v) is not None, should_stop):
            if not self._stopped(should_stop):
                self._story_fail_streak += 1
            return False
        if self._stopped(should_stop):
            return False
        self._story_fail_streak = 0
        self._click(STORY_CONFIRM_CLICK, "剧情跳过③确认")
        return True

    def fight_battle(self, should_stop=None, entry_frame=None) -> str:
        start_time = last_gong = time.monotonic()
        last_probe = 0.0
        steps = none_streak = 0
        reason = "limit"
        pending = entry_frame
        while steps < BATTLE_MAX_ITERATIONS:
            if self._stopped(should_stop):
                return "stop"
            now = time.monotonic()
            if now - start_time >= BATTLE_MAX_SECONDS:
                log.warning(f"战斗：总耗时达 {now - start_time:.1f}s，交主循环复核")
                return "timeout"
            if pending is not None:
                frame, pending = pending, None
            else:
                frame = self._capture(interval=BATTLE_CAPTURE_INTERVAL)
            if frame is None:
                none_streak += 1
                if none_streak >= BATTLE_MAX_NONE_FRAMES:
                    log.warning("战斗：连续多次截图失败，交主循环复核")
                    return "timeout"
                time.sleep(0.3)
                continue
            none_streak = 0
            now = time.monotonic()
            gong_hit = self.vision.match(frame, "gong", BATTLE_GONG_ROI, BATTLE_GONG_THRESHOLD)
            if gong_hit is not None:
                last_gong = self._battle_last_seen = now
                self._click((gong_hit[0], gong_hit[1]), "点锣")
                steps += 1
                time.sleep(BATTLE_CLICK_INTERVAL)
                continue
            no_gong = now - last_gong
            if no_gong > BATTLE_PROBE_AFTER and (now - last_probe) >= BATTLE_PROBE_INTERVAL:
                last_probe = now
                gear = self.vision.gear_green_ratio(frame)
                if gear is not None and gear >= BATTLE_GEAR_GREEN_MIN:
                    self._battle_last_seen = now
                elif self.vision.is_next_stage(frame):
                    return "next_stage"
            if no_gong >= BATTLE_NO_GONG_TIMEOUT:
                log.warning(f"战斗：无锣 {no_gong:.1f}s，暂判结束交主循环复核")
                return "timeout"
            time.sleep(0.3)
        return reason

    @staticmethod
    def _manual_slots_match(readings: list[SlotReading], expected: list[str], manual_idx: list[int]) -> bool:
        return all(i < len(readings) and readings[i].teacher == expected[i] for i in manual_idx)

    @staticmethod
    def _first_bad_manual_slot(readings: list[SlotReading], expected: list[str], manual_idx: list[int]) -> int | None:
        return next((i for i in manual_idx if i >= len(readings) or readings[i].teacher != expected[i]), None)

    @staticmethod
    def _roi_bytes(frame, roi) -> bytes | None:
        try:
            if hasattr(frame, "crop"):
                x1, y1 = scale_point((roi[0], roi[1]), frame.size)
                x2, y2 = scale_point((roi[2], roi[3]), frame.size)
                return frame.crop((x1, y1, x2, y2)).tobytes()
            crop = frame.crop_gray(roi) if hasattr(frame, "crop_gray") else None
            return crop.tobytes() if crop is not None and hasattr(crop, "tobytes") else None
        except Exception:
            return None

    def _read_stable_slots(self, expected: list[str], manual_idx: list[int], should_stop=None):
        deadline = time.monotonic() + SLOT_STABLE_TIMEOUT
        prev_snapshot = None
        while not self._stopped(should_stop):
            frame = self._capture(interval=SLOT_CAPTURE_INTERVAL)
            if frame is not None and self.vision.notice_hit(frame) is not None:
                self._pending_frame = frame
                return "notice", []
            if not self.vision.is_schedule(frame):
                return "failed", []
            readings = self.vision.read_slots(frame)
            snapshot = tuple((r.teacher, r.status) for r in readings)
            if (
                self._manual_slots_match(readings, expected, manual_idx)
                or snapshot == prev_snapshot
                or time.monotonic() >= deadline
            ):
                return "ok", readings
            prev_snapshot = snapshot
            time.sleep(SLOT_STABLE_POLL)
        return "stopped", []

    def _wait_slot_change(self, target_idx: int, prev_target, should_stop=None):
        deadline = time.monotonic() + SLOT_CHANGE_TIMEOUT
        slot_num = target_idx + 1
        slot_roi = SLOT_TEXT_ROIS.get(slot_num)
        last_bytes = last_reading = None
        while True:
            if self._stopped(should_stop):
                return "stopped", None
            frame = self._capture(interval=SLOT_CAPTURE_INTERVAL)
            if frame is not None and self.vision.notice_hit(frame) is not None:
                self._pending_frame = frame
                return "notice", None
            if not self.vision.is_schedule(frame):
                return "failed", None
            cur_bytes = self._roi_bytes(frame, slot_roi) if slot_roi is not None else None
            if cur_bytes is not None and cur_bytes == last_bytes and last_reading is not None:
                reading = last_reading
            else:
                reading = self.vision.read_slot(frame, slot_num)
                last_bytes, last_reading = cur_bytes, reading
            if reading.status == "empty" or (reading.teacher, reading.status) != prev_target or time.monotonic() >= deadline:
                return "ok", reading
            time.sleep(SLOT_STABLE_POLL)

    def _verify_and_correct(self, expected, manual_idx, should_stop=None, initial_readings=None) -> str:
        if initial_readings is None:
            status, readings = self._read_stable_slots(expected, manual_idx, should_stop)
            if status != "ok":
                return status
        else:
            readings = initial_readings
        prev_round_snapshot = None
        for _ in range(MAX_CORRECTION_ROUNDS):
            if self._stopped(should_stop):
                return "stopped"
            bad = self._first_bad_manual_slot(readings, expected, manual_idx)
            if bad is None:
                return "ok"
            round_snapshot = tuple((r.teacher, r.status) for r in readings)
            if round_snapshot == prev_round_snapshot:
                return "failed"
            prev_round_snapshot = round_snapshot
            for _ in range(MAX_CANCEL_ITERATIONS):
                if self._stopped(should_stop):
                    return "stopped"
                cur = readings[bad] if bad < len(readings) else None
                if cur is None or cur.status == "empty":
                    break
                self._click(SLOT_CENTERS[bad + 1], f"取消槽{bad + 1}")
                status, new_reading = self._wait_slot_change(bad, (cur.teacher, cur.status), should_stop)
                if status != "ok":
                    return status
                if bad < len(readings):
                    readings[bad] = new_reading
                else:
                    readings.append(new_reading)
            if bad >= len(readings) or readings[bad].status != "empty":
                return "failed"
            reselected_all = bool(manual_idx) and bad == manual_idx[0]
            for idx in range(bad, NUM_SLOTS):
                if idx in manual_idx and not self._stopped(should_stop):
                    point = teacher_point(expected[idx])
                    if point is not None:
                        self._click(point, f"补选老师：{expected[idx]}")
            status, readings = self._read_stable_slots(expected, manual_idx, should_stop)
            if status != "ok":
                return status
            if reselected_all and all(i < len(readings) and readings[i].status == "unknown" for i in manual_idx):
                return "ok"
        return "ok" if self._manual_slots_match(readings, expected, manual_idx) else "failed"

    def _check_already_done_after_start(self, day: int, last_day: int, should_stop=None) -> bool:
        if day < last_day:
            return False
        for _ in range(4):
            if self._stopped(should_stop):
                return False
            time.sleep(0.6)
            if self.vision.is_already_done(self._capture()):
                log.info(f"第{day}天检测到已养成过（活动已完成），结束任务")
                self.abort_requested = True
                return True
        return False

    def _wait_leave_page(self, should_stop=None, entry_frame=None, *, still_on_page):
        base_bytes = self._roi_bytes(entry_frame, SELECT_BUTTON_UNION_ROI)
        gone_streak = 0
        for _ in range(LEAVE_POLLS):
            time.sleep(LEAVE_POLL_INTERVAL)
            if self._stopped(should_stop):
                return "stop"
            next_frame = self._capture(interval=LEAVE_CAPTURE_INTERVAL)
            if next_frame is None:
                continue
            if self.vision.notice_hit(next_frame) is not None:
                self._pending_frame = next_frame
                return "notice"
            cur_bytes = self._roi_bytes(next_frame, SELECT_BUTTON_UNION_ROI)
            if gone_streak == 0 and base_bytes is not None and cur_bytes == base_bytes:
                continue
            if not still_on_page(next_frame):
                gone_streak += 1
                if gone_streak >= 2 or self.vision.is_next_stage(next_frame):
                    self._pending_frame = next_frame
                    return "left"
                continue
            gone_streak = 0
            base_bytes = cur_bytes
        return "timeout"

    def _wait_leave_exam_prep(self, should_stop=None, entry_frame=None) -> str:
        return _DAY_STATUS[self._wait_leave_page(should_stop, entry_frame, still_on_page=self.vision.is_exam_prep)]

    def _run_course_day(self, day: int, last_day: int, should_stop=None, entry_frame=None) -> str:
        if self._stopped(should_stop):
            return "stopped"
        entry = entry_frame if entry_frame is not None else self._capture()
        if entry is None or self.vision.is_exam_prep(entry) or not self.vision.is_schedule(entry):
            return "failed"
        expected, manual = self.plan.expected(day), self.plan.manual_slots(day)
        manual_idx = [slot - 1 for slot, _ in manual]
        if not expected or any(teacher_point(name) is None for _, name in manual):
            return "failed"
        entry_readings = self.vision.read_slots(entry) if manual_idx else []
        if manual_idx and all(i < len(entry_readings) and entry_readings[i].status == "empty" for i in manual_idx):
            for _, name in manual:
                if self._stopped(should_stop):
                    return "stopped"
                point = teacher_point(name)
                if point is not None:
                    self._click(point, f"选择老师：{name}")
            status, readings = self._read_stable_slots(expected, manual_idx, should_stop)
            if status != "ok":
                return status
            if not self._manual_slots_match(readings, expected, manual_idx) and not all(
                i < len(readings) and readings[i].status == "unknown" for i in manual_idx
            ):
                corr = self._verify_and_correct(expected, manual_idx, should_stop, initial_readings=readings)
                if corr != "ok":
                    return corr
        elif manual_idx:
            corr = self._verify_and_correct(expected, manual_idx, should_stop, initial_readings=entry_readings)
            if corr != "ok":
                return corr
        if self._stopped(should_stop):
            return "stopped"
        self._click(COURSE_START_CENTER, "点击【课程开始】")
        if self._check_already_done_after_start(day, last_day, should_stop):
            return "success"
        status = self._wait_leave_page(should_stop, entry, still_on_page=self.vision.is_schedule)
        return "failed" if status == "timeout" else _DAY_STATUS[status]

    def run(self, max_day: int = DEFAULT_MAX_DAY, should_stop=None) -> list[tuple[int, str, bool]]:
        self.abort_requested = False
        self._max_speed_confirmed = False
        self._story_fail_streak = 0
        self._battle_last_seen = float("-inf")
        self._pending_frame = None
        path_manager.initialize_paths(reset_eliminations=False)
        if hasattr(auto, "clear_img_cache"):
            auto.clear_img_cache()
        last_day = max(self.plan.sorted_days()) if self.plan.days else 0
        results: list[tuple[int, str, bool]] = []
        day_attempts: dict[int, int] = {}
        notice_interrupts: dict[int, int] = {}
        current_day = unknown_streak = none_frames = story_rounds = class_timeouts = battle_timeouts = 0
        battle_grace_until = 0.0
        reported_day: int | None = None
        for _ in range(MAX_MAIN_LOOP):
            if self._stopped(should_stop):
                log.info("收到停止请求，结束")
                break
            if self.abort_requested:
                break
            if self._pending_frame is not None:
                frame, self._pending_frame = self._pending_frame, None
            else:
                frame = self._capture()
            if frame is None:
                none_frames += 1
                if none_frames >= MAX_CAPTURE_NONE_STREAK:
                    break
                time.sleep(0.3)
                continue
            none_frames = 0
            self._remember_frame(frame)
            if current_day >= last_day and (self.vision.is_event_clear(frame) or self.vision.is_already_done(frame)):
                self.abort_requested = True
                break
            stage = self.vision.detect_stage(frame)
            story_rounds = story_rounds + 1 if stage == "STORY" else 0
            if stage != "UNKNOWN":
                unknown_streak = 0
            if stage != "CLASS":
                class_timeouts = 0
            if stage not in ("BATTLE", "UNKNOWN", "NOTICE"):
                battle_timeouts = 0
            if stage == "NOTICE":
                if not self.dismiss_notice(should_stop, entry_frame=frame):
                    time.sleep(0.3)
                continue
            if stage == "STORY":
                if story_rounds > MAX_STORY_ROUNDS:
                    break
                self.skip_story(should_stop, entry_frame=frame)
                time.sleep(0.2)
                continue
            if stage == "BATTLE":
                self._battle_last_seen = time.monotonic()
                reason = self.fight_battle(should_stop, entry_frame=frame)
                if reason == "timeout":
                    battle_timeouts += 1
                    battle_grace_until = time.monotonic() + BATTLE_GEAR_HOLD_SECONDS
                    if battle_timeouts > MAX_BATTLE_TIMEOUTS:
                        break
                elif reason == "limit":
                    break
                else:
                    battle_timeouts = 0
                continue
            if stage == "CLASS":
                self.ensure_max_speed(should_stop, entry_frame=frame)
                class_start = time.monotonic()
                none_streak = 0
                next_click_at = 0.0
                class_timed_out = False
                while not self._stopped(should_stop):
                    if time.monotonic() - class_start >= CLASS_MAX_SECONDS:
                        class_timed_out = True
                        break
                    current_frame = self._capture(interval=CLASS_OBSERVE_INTERVAL)
                    if current_frame is None:
                        none_streak += 1
                        if none_streak >= CLASS_MAX_NONE_FRAMES:
                            class_timed_out = True
                            break
                        time.sleep(CLASS_OBSERVE_INTERVAL)
                        continue
                    none_streak = 0
                    self._remember_frame(current_frame)
                    if self.vision.class_transition(current_frame):
                        self._pending_frame = current_frame
                        break
                    if time.monotonic() >= next_click_at:
                        self.step_dialogue()
                        next_click_at = time.monotonic() + CLASS_CLICK_INTERVAL
                    time.sleep(CLASS_OBSERVE_INTERVAL)
                if class_timed_out:
                    class_timeouts += 1
                    if class_timeouts >= MAX_CLASS_TIMEOUTS:
                        log.warning(f"课堂连续 {MAX_CLASS_TIMEOUTS} 次超时/空帧，任务结束")
                        break
                continue
            if stage == "UNKNOWN":
                unknown_streak += 1
                if (
                    unknown_streak % 3 == 0
                    and time.monotonic() >= battle_grace_until
                    and not self.battle_guard(frame)
                ):
                    self.step_dialogue()
                time.sleep(0.5)
                continue
            day = self.vision.read_day(frame, exam_first=(stage == "EXAM_PREP"))
            if day is None:
                time.sleep(0.5)
                continue
            if day > max_day or self.plan.get(day) is None:
                break
            current_day = day
            is_exam = self.plan.is_exam(day)
            day_type = "exam" if is_exam else "courses"
            if stage != ("EXAM_PREP" if is_exam else "SELECT"):
                time.sleep(0.5)
                continue
            if day_attempts.get(day, 0) >= MAX_DAY_ATTEMPTS:
                log.warning(f"第{day}天已达最大尝试次数 {MAX_DAY_ATTEMPTS}，任务结束")
                break
            if reported_day != day and self._notify_day(day, max_day, day_type):
                reported_day = day
            if is_exam:
                self._click(EXAM_CHECK_CENTER, "点击【中期检查】")
                status = self._wait_leave_exam_prep(should_stop, entry_frame=frame)
            else:
                status = self._run_course_day(day, last_day, should_stop, entry_frame=frame)
            if status == "stopped":
                break
            if status == "notice":
                notice_interrupts[day] = notice_interrupts.get(day, 0) + 1
                if notice_interrupts[day] <= MAX_NOTICE_INTERRUPTS:
                    continue
                failure = f"第{day}天多次被通知打断，任务结束"
            else:
                day_attempts[day] = day_attempts.get(day, 0) + 1
                if status == "success":
                    if (day, day_type, True) not in results:
                        results.append((day, day_type, True))
                    continue
                if day_attempts[day] < MAX_DAY_ATTEMPTS:
                    if not is_exam:
                        time.sleep(0.5)
                    continue
                reason_text = "未能离开备考页" if is_exam else "选课失败"
                failure = f"第{day}天连续 {MAX_DAY_ATTEMPTS} 次{reason_text}，任务结束"
            log.warning(failure)
            results = [r for r in results if r[0] != day] + [(day, day_type, False)]
            break
        return results


def run(
    max_day: int = DEFAULT_MAX_DAY,
    should_stop=None,
    on_day=None,
    on_action=None,
) -> list[tuple[int, str, bool]]:
    """便捷入口：加载内联课表并启动特训自动流程。"""
    return CurriculumEngine(plan=CurriculumPlan.load(), on_day=on_day, on_action=on_action).run(
        max_day=max_day,
        should_stop=should_stop,
    )
