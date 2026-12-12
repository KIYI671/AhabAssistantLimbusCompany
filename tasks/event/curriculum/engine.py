"""切磋啄春特训：反应式状态机与主运行引擎。"""

from __future__ import annotations

import time

from . import config as C
from .config import CurriculumPlan
from .input_ctrl import InputController, log_msg
from .vision import ScreenView, Vision

# 重试与超时参数
MAX_CORRECTION_ROUNDS = 3
MAX_CANCEL_ITERATIONS = 6
START_RETRIES = 3
MAX_DAY_ATTEMPTS = 3
MAX_STORY_ROUNDS = 8
MAX_BATTLE_TIMEOUTS = 2

STORY_WAIT_TIMEOUT = 1.5
STORY_WAIT_POLL = 0.25
STORY_FAIL_STREAK_WARN = 4

NOTICE_DISMISS_ROUNDS = 3
NOTICE_SETTLE_SECONDS = 0.45

BATTLE_NO_GONG_TIMEOUT = 40.0
BATTLE_PROBE_AFTER = 2.0
BATTLE_PROBE_INTERVAL = 1.0
BATTLE_MAX_ITERATIONS = 80
BATTLE_MAX_SECONDS = 200.0
BATTLE_CLICK_INTERVAL = 0.8

_BATTLE_REASON_TEXT = {
    "next_stage": "已进入下一阶段",
    "timeout": "无锣超时",
    "limit": "达到上限",
    "stop": "收到停止",
    "skip": "未执行",
}


class CurriculumEngine:
    """30 天切磋啄春特训主状态机。"""

    def __init__(
        self,
        plan: CurriculumPlan | None = None,
        ctrl: InputController | None = None,
        vision: Vision | None = None,
    ):
        self.plan = plan if plan is not None else CurriculumPlan.load()
        self.ctrl = ctrl if ctrl is not None else InputController()
        self.vision = vision if vision is not None else Vision()
        self.abort_requested = False
        self._max_speed_confirmed = False
        self._story_fail_streak = 0
        self._battle_last_seen = float("-inf")

    # -- 战斗迟滞守卫 ---------------------------------------------------
    def is_battle(self, view: ScreenView | None = None) -> bool:
        """即时判断当前是否为战斗画面，命中时刷新迟滞时间戳。"""
        if view is None:
            view = self.ctrl.capture()
        if self.vision.is_battle(view):
            self._battle_last_seen = time.monotonic()
            return True
        return False

    def battle_guard(self, view: ScreenView | None = None) -> bool:
        """带 4 秒迟滞的保守守卫，防止回合转场瞬间误点战斗画面。"""
        if self.is_battle(view):
            return True
        return (time.monotonic() - self._battle_last_seen) < C.BATTLE_GEAR_HOLD_SECONDS

    # -- 单项动作 -------------------------------------------------------
    def step_dialogue(self, view: ScreenView | None = None, *, assume_not_battle: bool = False) -> None:
        if (not assume_not_battle) and self.battle_guard(view):
            log_msg("step_dialogue：检测到战斗，跳过推进", level="debug")
            return
        self.ctrl.click(C.DIALOGUE_CENTER, "推进对话")

    def ensure_max_speed(self, should_stop=None) -> None:
        if self._max_speed_confirmed:
            return
        if C.load_template("speed_max_btn") is None:
            return
        for _ in range(4):
            if should_stop and should_stop():
                return
            view = self.ctrl.capture()
            if view is not None and self.vision.match(view, "speed_max_btn", C.SPEED_MAX_ROI, 0.90):
                self._max_speed_confirmed = True
                return
            self.ctrl.click(C.SPEED_CENTER, "切换倍速")
        view = self.ctrl.capture()
        if view is not None and self.vision.match(view, "speed_max_btn", C.SPEED_MAX_ROI, 0.90):
            self._max_speed_confirmed = True

    def dismiss_notice(self, should_stop=None) -> bool:
        view = self.ctrl.capture()
        hit = self.vision.notice_hit(view)
        for rnd in range(NOTICE_DISMISS_ROUNDS):
            if should_stop and should_stop():
                return False
            if not hit:
                if rnd:
                    log_msg(f"通知确认：点击 {rnd} 次后弹窗已关闭")
                return True
            self.ctrl.click((hit[0], hit[1]), "关闭通知弹窗", offset=False)
            time.sleep(NOTICE_SETTLE_SECONDS)
            hit = self.vision.notice_hit(self.ctrl.capture())
        if not hit:
            log_msg(f"通知确认：点击 {NOTICE_DISMISS_ROUNDS} 次后弹窗已关闭")
            return True
        log_msg(f"通知确认：{NOTICE_DISMISS_ROUNDS} 次点击后弹窗仍未关闭，稍后重试", level="warning")
        return False

    def skip_story(self, should_stop=None) -> None:
        time.sleep(0.7)
        view = self.ctrl.capture()
        if view is None or self.vision.is_class(view):
            return
        hit = self.vision.story_hit(view)
        if hit is None or C.load_template("story_skip") is None:
            return

        menu_pt = hit[1] if hit[0] == "menu" else C.STORY_MENU_CLICK
        # ☰ 是开关，已展开时不重复点
        if not self.vision.is_story_expanded(view):
            if should_stop and should_stop():
                return
            self.ctrl.click(menu_pt, "剧情跳过①菜单键", offset=False)
            self._wait_until(lambda v: self.vision.is_story_expanded(v), should_stop)

        if should_stop and should_stop():
            return
        self.ctrl.click(C.STORY_SKIP_ARROW_CLICK, "剧情跳过②快进", offset=False)
        if not self._wait_until(lambda v: self.vision.confirm_best(v)[0] is not None, should_stop):
            if should_stop and should_stop():
                return
            self._story_fail_streak += 1
            if self._story_fail_streak >= STORY_FAIL_STREAK_WARN:
                log_msg("剧情跳过连续多轮未弹出确认框，正在重试", level="warning")
            return
        if should_stop and should_stop():
            return
        self._story_fail_streak = 0
        self.ctrl.click(C.STORY_CONFIRM_CLICK, "剧情跳过③确认", offset=False)

    def _wait_until(self, predicate, should_stop=None) -> bool:
        deadline = time.monotonic() + STORY_WAIT_TIMEOUT
        while time.monotonic() < deadline:
            if should_stop and should_stop():
                return False
            if predicate(self.ctrl.capture()):
                return True
            time.sleep(STORY_WAIT_POLL)
        return False

    def fight_battle(self, should_stop=None) -> str:
        """战斗找锣循环：有锣点锣，无锣超 2s 且绿色齿轮消失后每秒探测是否已切出战斗。"""
        if C.load_template("gong") is None:
            return "skip"

        start = time.monotonic()
        last_gong = start
        last_probe = 0.0
        steps = 0
        reason = "limit"

        while steps < BATTLE_MAX_ITERATIONS and (time.monotonic() - start) < BATTLE_MAX_SECONDS:
            if should_stop and should_stop():
                reason = "stop"
                break
            view = self.ctrl.capture()
            if view is None:
                time.sleep(0.3)
                continue

            now = time.monotonic()
            gong_hit = self.vision.match(view, "gong", C.BATTLE_GONG_ROI, 0.7)
            if gong_hit is not None:
                last_gong = now
                self._battle_last_seen = now
                self.ctrl.click((gong_hit[0], gong_hit[1]), f"点锣（{gong_hit[2]:.2f}）", offset=False)
                steps += 1
                time.sleep(BATTLE_CLICK_INTERVAL)
                continue

            no_gong = now - last_gong
            if no_gong > BATTLE_PROBE_AFTER and (now - last_probe) >= BATTLE_PROBE_INTERVAL:
                last_probe = now
                # 绿色齿轮仍在说明还在战斗演出中，直接跳过 OCR 探测，省掉每秒 2 次无用 OCR
                gear = self.vision.gear_green_ratio(view)
                if (gear is None or gear < C.BATTLE_GEAR_GREEN_MIN) and self.vision.is_next_stage(view):
                    log_msg("战斗：已进入下一阶段界面，结束找锣")
                    reason = "next_stage"
                    break
            if no_gong >= BATTLE_NO_GONG_TIMEOUT:
                log_msg(f"战斗：无锣 {no_gong:.1f}s，暂判结束交主循环复核", level="warning")
                reason = "timeout"
                break
            time.sleep(0.3)

        log_msg(
            f"战斗找锣结束（点击 {steps} 次，{time.monotonic() - start:.1f}s，"
            f"原因={_BATTLE_REASON_TEXT.get(reason, reason)}）"
        )
        return reason

    # -- 选课与纠错 -----------------------------------------------------
    def _verify_and_correct(
        self, expected: list[str], manual_idx: list[int], should_stop=None
    ) -> bool:
        def first_bad(readings):
            for i in manual_idx:
                if i >= len(readings) or readings[i].teacher != expected[i]:
                    return i
            return None

        last_snapshot = None
        for _ in range(MAX_CORRECTION_ROUNDS):
            if should_stop and should_stop():
                return False
            view = self.ctrl.capture()
            if not self.vision.is_schedule(view):
                return False
            readings = self.vision.read_slots(view)
            snapshot = tuple((r.teacher, r.status) for r in readings)
            bad = first_bad(readings)
            if bad is None:
                return True
            if snapshot == last_snapshot:
                log_msg("选课纠错中止：连续两次槽位无变化", level="debug")
                return False
            last_snapshot = snapshot

            # 反复点第 bad+1 槽取消（取消后右侧左移），直到该槽为空
            for _ in range(MAX_CANCEL_ITERATIONS):
                if should_stop and should_stop():
                    return False
                cur_view = self.ctrl.capture()
                if not self.vision.is_schedule(cur_view):
                    return False
                cur = self.vision.read_slots(cur_view)
                if bad >= len(cur) or cur[bad].status == "empty" or cur[bad].teacher is None:
                    break
                self.ctrl.click(C.SLOT_CENTERS[bad + 1], f"取消槽{bad + 1}")

            for m in range(bad, C.NUM_SLOTS):
                if m not in manual_idx:
                    continue
                if should_stop and should_stop():
                    return False
                pt = C.teacher_point(expected[m])
                if pt is not None:
                    self.ctrl.click(pt, f"补选老师：{expected[m]}")

        final_view = self.ctrl.capture()
        readings = self.vision.read_slots(final_view) if self.vision.is_schedule(final_view) else []
        ok = all(i < len(readings) and readings[i].teacher == expected[i] for i in manual_idx)
        if not ok:
            log_msg(f"选课校验未通过：期望={expected}", level="warning")
        return ok

    def _check_already_done_after_start(self, day: int, last_day: int, should_stop=None) -> bool:
        if day < last_day:
            return False
        for _ in range(4):
            if should_stop and should_stop():
                return False
            time.sleep(0.6)
            if self.vision.is_already_done(self.ctrl.capture()):
                log_msg(f"第{day}天检测到已养成过（活动已完成），结束任务")
                self.abort_requested = True
                return True
        return False

    def _run_course_day(
        self,
        day: int,
        last_day: int,
        should_stop=None,
        entry_view: ScreenView | None = None,
    ) -> bool:
        entry = entry_view if entry_view is not None else self.ctrl.capture()
        if entry is None or self.vision.is_exam_prep(entry) or not self.vision.is_schedule(entry):
            return False

        expected = self.plan.expected(day)
        if not expected:
            return False
        manual = self.plan.manual_slots(day)
        manual_idx = [slot - 1 for slot, _ in manual]
        if any(C.teacher_point(name) is None for _, name in manual):
            return False

        for _ in range(START_RETRIES):
            if should_stop and should_stop():
                return False
            for _, name in manual:
                if should_stop and should_stop():
                    return False
                pt = C.teacher_point(name)
                if pt is not None:
                    self.ctrl.click(pt, f"选择老师：{name}")

            check_view = self.ctrl.capture()
            if not self.vision.is_schedule(check_view):
                return False
            readings = self.vision.read_slots(check_view)
            # 全部无法识别时直接点开始兜底，避免卡死
            all_unknown = manual_idx and all(
                i < len(readings) and readings[i].status == "unknown" for i in manual_idx
            )
            all_ok = all(i < len(readings) and readings[i].teacher == expected[i] for i in manual_idx)
            if not all_unknown and not all_ok:
                if not self._verify_and_correct(expected, manual_idx, should_stop):
                    continue

            if should_stop and should_stop():
                return False
            self.ctrl.click(C.COURSE_START_CENTER, "点击【课程开始】")
            if self._check_already_done_after_start(day, last_day, should_stop):
                return True
            for _ in range(10):
                time.sleep(0.4)
                if should_stop and should_stop():
                    return False
                if not self.vision.is_schedule(self.ctrl.capture()):
                    return True
            return True
        return False

    # -- 主循环 ---------------------------------------------------------
    def run(self, max_day: int = 30, should_stop=None) -> list[tuple[int, str, bool]]:
        log_msg(f"开始运行：{self.plan.event or '切磋啄春特训'}，共 {len(self.plan.days)} 天")
        last_day = max(self.plan.sorted_days()) if self.plan.days else 0

        results: list[tuple[int, str, bool]] = []
        day_attempts: dict[int, int] = {}
        speed_done: set[int] = set()
        current_day = 0
        unknown_rounds = 0
        story_rounds = 0
        battle_timeouts = 0
        battle_grace_until = 0.0
        day_cache: dict[str, object] = {"key": None, "day": None}

        for _ in range(8000):
            if should_stop and should_stop():
                log_msg("收到停止请求，结束")
                break
            if self.abort_requested:
                break

            view = self.ctrl.capture()
            if current_day >= last_day:
                if self.vision.is_event_clear(view):
                    log_msg("检测到通关结算，活动已完成，结束任务")
                    self.abort_requested = True
                    break
                if self.vision.is_already_done(view):
                    log_msg("检测到已养成过（活动已完成），结束任务")
                    self.abort_requested = True
                    break

            stage = self.vision.detect_stage(view)
            story_rounds = story_rounds + 1 if stage == "STORY" else 0
            if stage != "BATTLE":
                battle_timeouts = 0
            if stage not in ("BATTLE", "UNKNOWN"):
                battle_grace_until = 0.0

            if stage == "NOTICE":
                self.dismiss_notice(should_stop)
                time.sleep(0.3)
                continue

            if stage == "STORY":
                if story_rounds > MAX_STORY_ROUNDS:
                    log_msg("剧情长时间无法跳过，任务结束", level="warning")
                    break
                self.skip_story(should_stop)
                time.sleep(0.2)
                continue

            if stage == "BATTLE":
                self._battle_last_seen = time.monotonic()
                reason = self.fight_battle(should_stop)
                if reason == "timeout":
                    battle_timeouts += 1
                    if battle_timeouts > MAX_BATTLE_TIMEOUTS:
                        log_msg("战斗：多次无锣超时仍未结束，跳过本次战斗", level="warning")
                        break
                    if not self.is_battle():
                        battle_grace_until = time.monotonic() + BATTLE_NO_GONG_TIMEOUT
                    continue
                battle_timeouts = 0
                continue

            if stage == "CLASS":
                had_speed = current_day in speed_done
                if not had_speed:
                    self.ensure_max_speed(should_stop)
                    speed_done.add(current_day)
                pending_view = view if had_speed else None
                while not (should_stop and should_stop()):
                    if pending_view is not None:
                        v = pending_view
                        pending_view = None
                    else:
                        v = self.ctrl.capture()
                        if v is None:
                            time.sleep(0.3)
                            continue
                        if self.vision.class_transition(v):
                            break
                    self.step_dialogue(v, assume_not_battle=True)
                    time.sleep(0.5)
                continue

            if stage == "UNKNOWN":
                unknown_rounds += 1
                if current_day not in speed_done:
                    self.ensure_max_speed(should_stop)
                    speed_done.add(current_day)
                grace = time.monotonic() < battle_grace_until
                if unknown_rounds % 3 == 0:
                    log_msg(f"阶段未识别（第{unknown_rounds}轮）：{self.vision.diagnose(view)}", level="debug")
                    if unknown_rounds == 3:
                        log_msg("界面暂时未识别，正在尝试推进", level="warning")
                    if not grace and not self.battle_guard(view):
                        self.step_dialogue(view, assume_not_battle=True)
                time.sleep(0.5)
                continue

            # SELECT / EXAM_PREP
            cache_key = (stage, tuple(sorted(day_attempts.items())))
            if day_cache["key"] == cache_key and day_cache["day"] is not None:
                day = int(day_cache["day"])  # type: ignore[arg-type]
            else:
                day = self.vision.read_day(view)
                day_cache = {"key": cache_key, "day": day}

            if day is None:
                day_cache["day"] = None
                time.sleep(0.5)
                continue
            if day > max_day or self.plan.get(day) is None:
                log_msg(f"第{day}天已超出计划范围，结束")
                break
            current_day = day

            if day_attempts.get(day, 0) >= MAX_DAY_ATTEMPTS:
                log_msg(f"第{day}天尝试次数已达上限，跳过", level="warning")
                results.append((day, self.plan.get(day).type, False))  # type: ignore[union-attr]
                day_attempts[day] = -10**9
                time.sleep(1.0)
                continue

            if self.plan.is_exam(day):
                if stage == "EXAM_PREP":
                    log_msg(f"===== 第 {day} 天：战斗课程 =====")
                    self.ctrl.click(C.EXAM_CHECK_CENTER, "点击【中期检查】")
                    day_attempts[day] = day_attempts.get(day, 0) + 1
                    results.append((day, "exam", True))
                else:
                    time.sleep(0.5)
            else:
                if stage == "SELECT":
                    day_attempts[day] = day_attempts.get(day, 0) + 1
                    log_msg(f"===== 第 {day} 天：开始选课 =====")
                    ok = self._run_course_day(day, last_day, should_stop, entry_view=view)
                    if ok:
                        results.append((day, "courses", True))
                    else:
                        if day_attempts[day] >= MAX_DAY_ATTEMPTS:
                            results.append((day, "courses", False))
                        time.sleep(0.5)
                else:
                    time.sleep(0.5)
        else:
            log_msg("运行轮次超过上限，提前结束", level="warning")

        done = sum(1 for _, _, ok in results if ok)
        log_msg(f"===== 运行结束：处理 {len(results)} 天，成功 {done} =====")
        return results


def run(
    max_day: int = 30,
    plan_path=None,
    on_action=None,
    should_stop=None,
    ocr_engine=None,
) -> list[tuple[int, str, bool]]:
    """便捷入口：加载课表并启动特训自动流程。"""
    plan = CurriculumPlan.load(plan_path)
    ctrl = InputController(on_action=on_action)
    vision = Vision(ocr_engine=ocr_engine)
    return CurriculumEngine(plan=plan, ctrl=ctrl, vision=vision).run(
        max_day=max_day, should_stop=should_stop
    )
