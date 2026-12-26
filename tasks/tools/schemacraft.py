from dataclasses import dataclass
from pathlib import Path
from re import IGNORECASE, findall, search
from threading import Event
from time import monotonic, sleep, time_ns
from typing import Callable

import cv2
import numpy as np
from PIL import Image

from module.automation import auto
from module.config import cfg
from module.game_and_screen import screen
from module.logger import log
from module.ocr import ocr
from tasks.base.retry import get_task_stall_timeout, retry
from tasks.tools.schemacraft_map import FloorMap, read_map
from utils.image_utils import ImageUtils
from utils.os_flags import IS_WINDOWS
from utils.path_manager import path_manager

if IS_WINDOWS:
    import win32gui

FRAME_SIZE = (1280, 720)
MAP_SETTINGS = (2442, 98)
REPORT_CONFIRM = (2302, 1309)
RESULT_CONFIRM = (2235, 1320)
PASS_CONFIRM = (1280, 1024)
REWARD_CONFIRM = (2257, 1314)
TEAM_LIMIT_CANCEL = (1120, 1268)
SCHEMA_CONFIRM = (2293, 1317)
START_CRAFT = (2285, 1305)
ROLL_DICE = (2138, 1086)
SCAN_MAP = (1200, 740)
SCAN_MAP_UP = (1200, 741)
CLEAR_MAP_HOVER = (1920, 70)  # 顶栏空白，避开地图节点和右侧功能按钮。
LOBBY_WEEKLY_EXP_BOX = (1950, 190, 2380, 250)
WEEKLY_EXP_CAP = 1000
RESULT_LIMIT_BOXES = ((1250, 120, 1750, 220), (1280, 100, 1720, 190))


def image_edges(image):
    gray = image.astype(np.float32)
    return gray - cv2.GaussianBlur(gray, (7, 7), 0)


def ensure_game_window_16_9():
    """把游戏窗口客户区纠正为 16:9 并移入屏幕。

    桌面分身的 RDP 会话里游戏窗口经常带着标题栏、或客户区被显示器边缘裁掉，
    AALC 截图按客户区裁剪后就不是 16:9，图式构筑的模板会因此全部失配。
    """
    screen.handle.bring_window_into_view(not cfg.background_click)
    width, height = screen.handle.width(True), screen.handle.height(True)
    if width <= 0 or height <= 0:
        return
    if abs(width * 9 - height * 16) <= 16:
        return

    monitor_width, monitor_height = screen.handle.monitor_size(False)
    target_height = min(height, monitor_height)
    target_width = round(target_height * 16 / 9)
    if target_width > monitor_width:
        target_width = monitor_width
        target_height = round(target_width * 9 / 16)
    log.info(
        f"图式构筑：窗口客户区 {width}x{height} 非 16:9，"
        f"调整为 {target_width}x{target_height}"
    )
    screen.adjust_win_size((target_width, target_height))
    sleep(0.8)
    screen.handle.bring_window_into_view(not cfg.background_click)
    sleep(0.3)
    log.info(
        f"图式构筑：调整后客户区 "
        f"{screen.handle.width(True)}x{screen.handle.height(True)}"
    )


class SchemacraftFrame:
    def __init__(self, image: Image.Image, templates: dict):
        self.color = np.asarray(image.convert("RGB").resize(FRAME_SIZE, Image.Resampling.BILINEAR))
        self.gray = cv2.cvtColor(self.color, cv2.COLOR_RGB2GRAY)
        self.templates = templates
        self.matched_boxes = {}

    def template_variants(self, name):
        if name not in self.templates:
            path = f"{name}.png" if "/" in name else f"schemacraft/{name}.png"
            variants = []
            for target_path in ("default/zh_cn", "default/en", "default/share"):
                image = ImageUtils.load_from_specific_path(path, target_path, resize=False)
                if image is None:
                    continue
                box = None
                if name.endswith("_assets"):
                    box = ImageUtils.get_bbox(image)
                    image = ImageUtils.crop(image, box, copy=False)
                core = cv2.resize(image, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
                variants.append((core, box))
            if not variants:
                raise FileNotFoundError(path)
            self.templates[name] = variants
        return self.templates[name]

    def template(self, name):
        return self.template_variants(name)[0]

    def box(self, name):
        return self.matched_boxes[name] if name in self.matched_boxes else self.template(name)[1]

    def is_lobby(self):
        # 不用右上角的 [i]：撕裂特效会把它打乱到和编队页的小 i 分不开，“Lv”字样不受影响。
        return bool(self.find("schemacraft_lv_assets", threshold=0.7))

    def find(self, name: str, area=None, threshold=0.84, scale=1):
        variants = self.template_variants(name)
        if area is None:
            # 新版这两个标题在 720p 画面上移约 72 像素，超出默认的 30 像素搜索范围。
            model = "normal" if name in ("battle_reward_pack_choice_assets", "respite_title_assets") else "clam"
            for template, box in variants:
                point, score = ImageUtils.match_template(self.gray, template, tuple(coord // 2 for coord in box), model)
                if score >= threshold:
                    self.matched_boxes[name] = box
                    return tuple(coord * 2 for coord in point)
            return None
        left, top, right, bottom = (coord // 2 for coord in area)
        crop = self.gray[top:bottom, left:right]
        if name.endswith("_node"):
            crop = image_edges(crop)
        for template, _ in variants:
            if name.endswith("_node"):
                template = image_edges(template)
            if scale != 1:
                template = cv2.resize(template, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            matches = ImageUtils.match_template_with_multiple_targets(crop, template, threshold, min_dist=45)
            if matches:
                return [(2 * (x + left), 2 * (y + top)) for x, y in matches]
        return []

    def blue_fraction(self, box):
        left, top, right, bottom = (coord // 2 for coord in box)
        red, green, blue = self.color[top:bottom, left:right].astype(np.int16).transpose(2, 0, 1)
        return np.mean((blue > 125) & (blue - red > 50) & (blue - green > 45))

    def blue_button_center(self, box=(1960, 1040, 2520, 1400)):
        left, top, right, bottom = (coord // 2 for coord in box)
        red, green, blue = self.color[top:bottom, left:right].astype(np.int16).transpose(2, 0, 1)
        mask = ((blue > 125) & (blue - red > 50) & (blue - green > 45)).astype(np.uint8)
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
        candidates = [
            (int(area), int(x), int(y), int(w), int(h))
            for x, y, w, h, area in stats[1:]
            if area >= 1500 and w >= 80 and h >= 20 and w > h * 1.5
        ]
        if not candidates:
            return None
        _, x, y, w, h = max(candidates)
        return (round(2 * (left + x + w / 2)), round(2 * (top + y + h / 2)))

    def bottom_right_button_ready(self, box=None):
        if box is not None:
            return self.blue_fraction(box) > 0.35
        return self.blue_fraction((2110, 1240, 2450, 1360)) > 0.35 or self.blue_button_center() is not None

    def bright_fraction(self, name):
        left, top, right, bottom = (coord // 2 for coord in self.box(name))
        return np.mean(self.gray[top:bottom, left:right] > 170)

    def selected_tab(self, box):
        left, top, right, bottom = (coord // 2 for coord in box)
        tab = self.color[top:bottom, left:right].astype(np.int16)
        return np.mean(tab[:, :, 2] - tab[:, :, 0]) > 9

    def _pill_metrics(self, center):
        cx, cy = center
        height, width = self.gray.shape
        left = max(0, (cx - 56) // 2)
        right = min(width, (cx + 56) // 2)
        top = max(0, (cy - 18) // 2)
        bottom = min(height, (cy + 18) // 2)
        gray = self.gray[top:bottom, left:right]
        if gray.size == 0:
            return 0.0, 0.0
        color = self.color[top:bottom, left:right].astype(np.int16)
        rim = np.concatenate((gray[:3, :], gray[-3:, :]), axis=0)
        return float(np.mean(color[:, :, 2] - color[:, :, 0])), float(np.mean(rim))

    def card_tab_selected(self, target, other):
        target_blue, target_rim = self._pill_metrics(target)
        other_blue, other_rim = self._pill_metrics(other)
        return target_blue - other_blue > 9 or target_rim > other_rim + 8

    def read_ocr(self, box):
        left, top, right, bottom = (coord // 2 for coord in box)
        crop = Image.fromarray(self.color[top:bottom, left:right])
        crop = crop.resize((crop.width * 3, crop.height * 3), Image.Resampling.LANCZOS)
        return ocr.run(crop)

    def read_lobby_weekly_exp(self):
        # 首页的撕裂特效会打乱“/1000”和说明文字，但没有打乱过蓝色的当前值，所以只读蓝色像素。
        left, top, right, bottom = (coord // 2 for coord in LOBBY_WEEKLY_EXP_BOX)
        crop = self.color[top:bottom, left:right].astype(np.int16)
        blue = (crop[:, :, 2] - crop[:, :, 0] > 40) & (crop[:, :, 2] > 120)
        mask = Image.fromarray(np.where(blue, 0, 255).astype(np.uint8))
        mask = mask.resize((mask.width * 3, mask.height * 3), Image.Resampling.LANCZOS)
        numbers = findall(r"\d+", "".join(ocr.run(mask).txts or ()))
        return int(numbers[0]) if len(numbers) == 1 else None

    def read_text(self, box):
        result = self.read_ocr(box)
        if not result.txts:
            return ""
        if result.boxes is None:
            return " ".join(result.txts)
        items = sorted(
            ((float(y), float(x), text) for text, (x, y) in zip(result.txts, np.asarray(result.boxes).mean(axis=1))),
            key=lambda item: (item[0], item[1]),
        )
        rows: list[list[tuple[float, float, str]]] = []
        for item in items:
            if rows and abs(item[0] - rows[-1][0][0]) <= 30:
                rows[-1].append(item)
            else:
                rows.append([item])
        return " ".join(text for row in rows for _, _, text in sorted(row, key=lambda item: item[1]))

    def text_positions(self, box):
        left, top = (coord // 2 for coord in box[:2])
        result = self.read_ocr(box)
        if not result.txts or result.boxes is None:
            return []
        return [
            (text, (round(2 * (left + x / 3)), round(2 * (top + y / 3))))
            for text, (x, y) in zip(result.txts, np.asarray(result.boxes).mean(axis=1))
        ]

    def schema_number(self):
        left, top, right, bottom = (coord // 2 for coord in (392, 68, 460, 148))
        # 楼层数字是半透明的，保留文字边缘以减少移动背景的影响。
        crop = cv2.GaussianBlur(self.gray[top:bottom, left:right].astype(np.float32), (3, 3), 0)
        edges = image_edges(crop)
        scores = [
            cv2.matchTemplate(edges, self.template(name)[0].astype(np.float32), cv2.TM_CCOEFF_NORMED).max()
            for name in ("schema_1_assets", "schema_2_assets", "schema_3_assets")
        ]
        schema = max(range(len(scores)), key=scores.__getitem__)
        if scores[schema] > 0.55 and scores[schema] - sorted(scores)[-2] > 0.12:
            return schema + 1
        if self.find("map_info_assets", threshold=0.92):
            title = self.read_text((60, 60, 385, 190))
            if floor := search(r"第\s*([123一二三])", title):
                return "123一二三".index(floor[1]) % 3 + 1
        return None

    def has_empty_counter(self, category):
        name = f"reward_{category}_zero_assets"
        template, box = self.template(name)
        left, top, right, bottom = (coord // 2 for coord in box)
        crop = self.gray[top - 2 : bottom + 2, left - 2 : right + 2]
        _, score = ImageUtils.match_template(crop, template, None)
        return score > 0.9

    def map_route_above(self):
        # 蓝色竖线抵达画面上边时，优先把上方节点拉进显示区域。
        red, green, blue = self.color[12:70, 40:1235].astype(np.int16).transpose(2, 0, 1)
        mask = (blue > 125) & (blue - red > 50) & (blue - green > 45)
        return np.count_nonzero(mask.mean(axis=0) > 0.34) >= 6


@dataclass
class NodeTiming:
    floor: int
    started_at: float
    route_seconds: float | None
    kind: str = "未确认"
    outcome: str | None = None
    battle_started_at: float | None = None
    battle_ended_at: float | None = None
    foreground_wait: float = 0


@dataclass
class RewardChoice:
    label: str
    position: tuple[int, int]
    category: str
    count_before: int
    deadline: float


class SchemacraftRunner:
    def __init__(self, on_status: Callable[[str], None] | None = None):
        self._on_status = on_status
        self.completed_rounds = 0
        self.stop_requested = Event()
        self.waiting_for_battle = False
        self.reward_picks = set()
        self.missed_reward_picks = set()
        self.pending_reward: RewardChoice | None = None
        self.pending_sliver_tab: tuple[int, int] | None = None
        self.reward_team_full = False
        self.keep_existing_team = False
        self.team_sliver_tab: tuple[int, int] | None = None
        self.keep_existing_ego = False
        self.ego_sliver_tab: tuple[int, int] | None = None
        self.respite_picked = False
        self.schema = None
        self.route = FloorMap()
        self.regular_wins = 0
        self.reward_counted = False
        self.boss_encounter = False
        self.entering_encounter = False
        self.settle_at_map = False
        self.settlement_confirmed = False
        self.round_exp = None
        self.empty_runs = 0
        self.weekly_limit_reached = False
        self.checked_lobby_limit = False
        self.reset_map_roll()
        self.entering_event = False
        self.event_confirm = None
        self.run_id = time_ns()
        self.node_number = 0
        self.node_timing: NodeTiming | None = None
        self.map_since: float | None = None
        self.inactive_since: float | None = None

    def _emit_status(self, message: str) -> None:
        if self._on_status is not None:
            self._on_status(message)

    def run(self):
        try:
            self._play()
        except Exception as error:
            log.exception("图式构筑运行出错")
            self._emit_status(f"图式构筑已停止（{error}）")
        finally:
            self.log_node(interrupted=True)

    def _play(self):
        hwnd = None
        if cfg.simulator:
            from tasks.base.script_task_scheme import init_game

            self._emit_status("正在连接模拟器")
            init_game()
            require_foreground = False
            log.info("图式构筑：已连接模拟器，使用截图和触控")
        else:
            hwnd = screen.handle.init_handle(screen.title)
            if not hwnd:
                raise RuntimeError("请先打开 Windows 游戏客户端")
            auto.init_input()
            require_foreground = not cfg.background_click or cfg.win_input_type == "foreground"
            if screen.handle.isMinimized:
                screen.handle.restore()
            if require_foreground and not screen.handle.isActive:
                try:
                    screen.handle.setForeground()
                except win32gui.error:
                    self._emit_status("请将游戏切到前台")
            log.info(
                "图式构筑：已连接 Windows 客户端，输入=%s，后台截图=%s",
                type(auto.input_handler).__name__,
                bool(cfg.background_click),
            )
            ensure_game_window_16_9()
        if auto.check_pause():
            raise RuntimeError("请先恢复 AALC 的输入")
        path_manager.initialize_paths(reset_eliminations=False)
        templates = {}
        timeout = get_task_stall_timeout()

        last_action = None
        last_progress = monotonic()
        last_click = last_progress
        last_connection_check = last_progress
        battle_turn = 0
        self._emit_status("正在识别游戏画面")
        while not self.stop_requested.is_set():
            if hwnd is not None and (screen.handle.hwnd != hwnd or not win32gui.IsWindow(hwnd)):
                raise RuntimeError("游戏窗口已关闭")
            if require_foreground and not screen.handle.isActive:
                if self.inactive_since is None:
                    self.inactive_since = monotonic()
                    log.info("图式构筑：等待游戏窗口回到前台")
                    self._emit_status("等待游戏窗口回到前台")
                self.stop_requested.wait(0.75)
                continue
            if self.inactive_since is not None:
                foreground_wait = monotonic() - self.inactive_since
                last_progress += foreground_wait
                if self.node_timing is not None:
                    self.node_timing.foreground_wait += foreground_wait
                if self.pending_reward is not None:
                    self.pending_reward.deadline += foreground_wait
                self.inactive_since = None
                self._emit_status("继续识别游戏画面")
            frame = None
            if (image := auto.take_screenshot(gray=False, interval=0)) is not None:
                width, height = image.size
                if hwnd is not None and (width, height) != (screen.handle.width(True), screen.handle.height(True)):
                    raise RuntimeError(
                        f"请让游戏窗口完整显示在同一块屏幕上（截图 {width}x{height}，"
                        f"窗口客户区 {screen.handle.width(True)}x{screen.handle.height(True)}）"
                    )
                if abs(width * 9 - height * 16) > 16:
                    raise RuntimeError(f"请将游戏画面设为 16:9（当前截图 {width}x{height}）")
                was_in_battle = self.waiting_for_battle
                frame = SchemacraftFrame(image, templates)
                action = self.next_action(frame)
                if was_in_battle and not self.waiting_for_battle:
                    battle_turn = 0
                    last_progress = monotonic()
                # 战后界面先显示按钮，过场结束后才接收点击。
                repeat_click = (
                    action
                    and (
                        last_connection_check > last_click
                        or action[1]
                        in (
                            MAP_SETTINGS,
                            REPORT_CONFIRM,
                            RESULT_CONFIRM,
                            PASS_CONFIRM,
                            REWARD_CONFIRM,
                            TEAM_LIMIT_CANCEL,
                            SCHEMA_CONFIRM,
                            START_CRAFT,
                        )
                        or action[0]
                        in (
                            "进入遭遇节点",
                            "进入事件节点",
                            "确认事件选项",
                            "开始自动战斗，等待报告",
                            "关闭 E.G.O. 详情，继续战斗",
                            "战斗失利，返回地图结算本局",
                            "关闭遭遇面板，准备结算",
                            "选择中间奖励包",
                            "打开选中的奖励包",
                            "选择重抽次数和罪人包",
                            "选择第一位罪人的奖励包",
                            "关闭图式构筑教程",
                            "跳过精英奖励",
                            "确认精英奖励",
                            "确认放弃精英奖励",
                            "切换到碎片奖励",
                            "队伍已满，改领人格碎片",
                            "保留已有 E.G.O.",
                            "改领 E.G.O. 碎片",
                            "招募新的人格",
                            "选取人格碎片",
                            "选取 E.G.O.",
                            "选择额外投掷次数",
                            "确认休整奖励",
                            "确认未领取奖励提示",
                            "前往相邻的新节点",
                            "沿最短路回到已通关节点",
                            "确认移动到已通关节点",
                            "关闭节点详情，重新选路",
                            "投掷骰子",
                        )
                        or action[0].endswith("层首领节点")
                    )
                    and monotonic() - last_click > 2
                )
                if action and (action != last_action or repeat_click):
                    label, position = action
                    if position is None:
                        log.info(f"图式构筑：{label}")
                        self._emit_status(label)
                        return
                    if self.stop_requested.is_set():
                        break
                    if hwnd is None or (screen.handle.hwnd == hwnd and (not require_foreground or screen.handle.isActive)):
                        self.perform_action(position, width, height, steam=hwnd is not None)
                        self._emit_status(label)
                        log.info(f"图式构筑：{label}")
                        last_click = monotonic()
                        # 战后弹窗和奖励选项间的往返不代表流程已推进。
                        if (
                            action != last_action
                            and position not in (REWARD_CONFIRM, TEAM_LIMIT_CANCEL)
                            and label not in ("保留已有 E.G.O.", "改领 E.G.O. 碎片")
                        ):
                            last_progress = last_click
                        last_action = action
            now = monotonic()
            check_connection = now - max(last_progress, last_connection_check) >= 10
            if (check_connection or now - last_progress > timeout) and self.waiting_for_battle:
                if frame is not None and frame.find("battle_pause_assets"):
                    turn = search(r"\bturn\s*(\d+)\b", frame.read_text((1120, 1015, 1440, 1090)), flags=IGNORECASE)
                    if turn and int(turn[1]) > battle_turn:
                        battle_turn = int(turn[1])
                        last_progress = monotonic()
                        continue
            if check_connection:
                if self.stop_requested.is_set():
                    break
                now = monotonic()
                if retry() is False:
                    raise RuntimeError("连接超时，游戏已重启。请从主界面继续")
                last_connection_check = monotonic()
                last_progress += last_connection_check - now
            if monotonic() - last_progress > timeout:
                raise RuntimeError(f"等待下一步超过 {timeout} 秒。请查看游戏当前画面，再点开始可继续")
            self.stop_requested.wait(0.75)
        self._emit_status("图式构筑已停止")

    def perform_action(self, position, width, height, *, steam):
        x = round(position[0] * width / 2560)
        y = round(position[1] * height / 1440)
        if position in (SCAN_MAP, SCAN_MAP_UP):
            distance = height // (3 if self.map_scans else 2)
            auto.mouse_drag(x, y, 0.3, 0, distance if position == SCAN_MAP_UP else -distance)
        elif position != CLEAR_MAP_HOVER:
            auto.mouse_click(x, y)
        if steam and (not cfg.background_click or cfg.win_input_type == "foreground" or screen.handle.isActive):
            # 点击会还原鼠标，拖动也可能让图标移到鼠标下；悬停高亮会破坏下一帧的模板匹配。
            left, top, _, _ = screen.handle.rect(True)
            px = round(CLEAR_MAP_HOVER[0] * width / 2560)
            py = round(CLEAR_MAP_HOVER[1] * height / 1440)
            auto.mouse_to_blank((left + px, top + py))

    @staticmethod
    def has_wrapped_results(frame: SchemacraftFrame) -> bool:
        # 新版英文结算标题分为两行。先检查标题、经验和确认按钮的蓝色区域，避免每帧调用 OCR。
        title_box = (40, 32, 310, 155)
        if (
            frame.blue_fraction(title_box) < 0.07
            or frame.blue_fraction((306, 82, 670, 122)) < 0.10
            or not frame.bottom_right_button_ready((2110, 1240, 2450, 1360))
        ):
            return False
        return "".join(frame.read_text(title_box).lower().split()) == "finalbattleresults"

    def next_action(self, frame: SchemacraftFrame):
        if self.respite_picked and not frame.find("respite_title_assets"):
            self.respite_picked = False
        if position := (
            frame.find("tutorial_back_assets", threshold=0.93)
            or frame.find("tutorial_back_mobile_assets", threshold=0.93)
            or self.find_overlay_tutorial_back(frame)
        ):
            return "关闭图式构筑教程", position
        if frame.find("choose_elite_reward_assets", threshold=0.91):
            if self.node_timing is not None:
                self.node_timing.kind = "精英战"
            if frame.find("unclaimed_elite_rewards_assets", threshold=0.92):
                return "确认放弃精英奖励", (1480, 916)
            if position := frame.find("confirm_elite_reward_assets", threshold=0.85):
                if frame.bright_fraction("confirm_elite_reward_assets") > 0.16:
                    return "确认精英奖励", position
            if position := frame.find("decline_elite_reward_assets", threshold=0.88):
                return "跳过精英奖励", position
            return None
        if frame.find("pass_level_up_assets"):
            return "确认通行证经验", PASS_CONFIRM
        if frame.find("final_battle_results_assets") or self.has_wrapped_results(frame):
            self.log_node()
            self.waiting_for_battle = False
            self.checked_lobby_limit = False
            if self.round_exp is None:
                exp = search(r"[+＋]\s*(\d+)", frame.read_text((442, 82, 880, 122)))
                if exp is None:
                    return None
                self.round_exp = int(exp[1])
                self.completed_rounds += 1
                self.empty_runs = 0 if self.round_exp else self.empty_runs + 1
                status = self.weekly_limit_status(frame, RESULT_LIMIT_BOXES)
                if status is not None:
                    self.weekly_limit_reached = status == "reached"
            return f"本局获得 {self.round_exp} 点通行证经验", RESULT_CONFIRM
        if frame.find("forfeit_schemacraft_dialog_assets"):
            self.settlement_confirmed = True
            return "确认按当前进度结算", (1480, 916)
        if frame.find("schemacraft_pass_assets"):
            return self.handle_pass_screen(frame)
        if self.settlement_confirmed:
            return None
        if frame.find("forfeit_schemacraft_assets"):
            return "结束本局并结算经验", (1280, 780)
        if frame.find("change_team_and_retry_assets"):
            return self.leave_defeat()
        if frame.find("replace_ego_assets"):
            # 不同版本的取消按钮高度不同，只识别弹窗左侧的按钮。
            for text, position in frame.text_positions((960, 1000, 1210, 1140)):
                if search(r"\bcancel\b|取\s*消", text, flags=IGNORECASE):
                    self.keep_existing_ego = True
                    return "保留已有 E.G.O.", position
            return None
        if frame.find("team_limit_exceeded_assets"):
            self.reward_team_full = True
            self.keep_existing_team = True
            self.team_sliver_tab = None
            self.skip_pending_reward()
            return "保留现有队伍", TEAM_LIMIT_CANCEL
        if frame.find("battle_report_assets"):
            self.end_node_battle("胜利")
            self.waiting_for_battle = False
            self.entering_encounter = False
            return "确认战斗报告", REPORT_CONFIRM
        schema_clear = bool(frame.find("schema_clear_rewards_assets"))
        if schema_clear or frame.find("sinner_packs_assets"):
            self.settle_at_map |= schema_clear
            self.reset_reward_choices()
            if frame.bottom_right_button_ready():
                return ("确认本层通关奖励" if schema_clear else "确认罪人奖励包"), SCHEMA_CONFIRM
            if schema_clear:
                return "选择重抽次数和罪人包", (358, 536)
            return "选择第一位罪人的奖励包", (370, 360)
        if frame.find("battle_reward_pack_choice_assets"):
            self.reset_reward_choices()
            self.record_regular_win()
            if frame.bottom_right_button_ready():
                return "打开选中的奖励包", (2330, 1319)
            return "选择中间奖励包", (1268, 550)
        boss_reward = frame.find("boss_clear_reward_assets")
        if boss_reward or frame.find("clear_reward", (240, 27, 840, 89), threshold=0.88):
            if not boss_reward:
                self.record_regular_win()
            if full := frame.find("team_full", (300, 520, 2110, 720), threshold=0.77):
                self.reward_team_full = True
                self.keep_existing_team = False
                self.team_sliver_tab = None
                self.skip_pending_reward()
                x, _ = full[0]
                self.pending_sliver_tab = (x + 82, 384)
                return "队伍已满，改领人格碎片", self.pending_sliver_tab
            if self.keep_existing_team:
                # 取消超员弹窗后满员人格仍处于选中态，将同一张卡改为碎片后再确认。
                if self.team_sliver_tab is None:
                    id_area = self._id_tab_area(frame)
                    for x, y in self._id_sliver_tabs(frame, id_area):
                        if (
                            frame.blue_fraction((x - 145, 405, x + 45, 427)) > 0.15
                            and frame.card_tab_selected((x - 144, y), (x, y))
                        ):
                            self.team_sliver_tab = (x, y)
                            break
                if self.team_sliver_tab is None:
                    return None
                x, y = self.team_sliver_tab
                if not frame.card_tab_selected((x, y), (x - 144, y)):
                    return "队伍已满，改领人格碎片", self.team_sliver_tab
                self.keep_existing_team = False
                self.team_sliver_tab = None
            if self.keep_existing_ego:
                # 取消弹窗后替换选项仍然选中，将同一张卡改为碎片后再确认。
                if self.ego_sliver_tab is None:
                    for text, (x, y) in frame.text_positions((1470, 340, 2350, 413)):
                        if (
                            search(r"sliver|残片", text, flags=IGNORECASE)
                            and frame.blue_fraction((x - 145, 405, x + 45, 427)) > 0.15
                            and frame.card_tab_selected((x - 144, y), (x, y))
                        ):
                            self.ego_sliver_tab = (x, y)
                            break
                if self.ego_sliver_tab is None:
                    return None
                x, y = self.ego_sliver_tab
                if not frame.card_tab_selected((x, y), (x - 144, y)):
                    return "改领 E.G.O. 碎片", self.ego_sliver_tab
                self.keep_existing_ego = False
                self.ego_sliver_tab = None
            # 战后奖励按钮右侧显示选取计数，只检测左侧确认区域的蓝底。
            if frame.bottom_right_button_ready((2165, 1250, 2338, 1374)):
                return "领取战后奖励", REWARD_CONFIRM
            return self.choose_reward(frame)
        if frame.find("ego_passives_assets", threshold=0.91):
            # 移动端可能打开技能详情并暂停战斗，关闭后让当前战斗继续。
            self.waiting_for_battle = True
            return "关闭 E.G.O. 详情，继续战斗", (690, 280)
        if frame.find("battle_pause_assets"):
            self.waiting_for_battle = True
            if self.node_timing is not None and self.node_timing.battle_started_at is None:
                self.node_timing.kind = "首领战" if self.boss_encounter else "普通战"
                self.node_timing.battle_started_at = monotonic()
            return None
        if frame.find("respite_title_assets"):
            self.entering_encounter = False
            self.reset_map_roll()
            if self.node_timing is not None:
                self.node_timing.kind = "休整"
            if search(
                r"未领取|unclaimed",
                frame.read_text((900, 450, 1750, 580)),
                flags=IGNORECASE,
            ):
                if self.node_timing is not None:
                    self.node_timing.outcome = "完成"
                return "确认未领取奖励提示", (1480, 916)
            if not self.respite_picked:
                self.respite_picked = True
                return "选择额外投掷次数", (2134, 538)
            if position := frame.blue_button_center():
                if self.node_timing is not None:
                    self.node_timing.outcome = "完成"
                return "确认休整奖励", position
            return "选择额外投掷次数", (2134, 538)
        if position := frame.find("to_battle_assets", threshold=0.78):
            if frame.blue_fraction(frame.box("to_battle_assets")) > 0.15:
                self.waiting_for_battle = True
                return "开始自动战斗，等待报告", position
        if position := frame.find("enter_representation_assets"):
            return self.enter_node(frame, position)
        if frame.find("map_info_assets", threshold=0.92):
            if self.entering_encounter:
                return None
            self.log_node()
            if self.map_since is None:
                self.map_since = monotonic()
            self.event_confirm = None
            self.update_schema(frame)
            if self.should_settle():
                self.settle_at_map = True
                return "打开地图设置，准备结算", MAP_SETTINGS
            if self.schema is None:
                return None
            return self.next_map_action(frame)
        if self.entering_event and self.route.entered:
            if self.event_confirm:
                for text, position in frame.text_positions((2080, 720, 2470, 950)):
                    if text.replace(" ", "").lower() in ("confirm", "确认", "确定"):
                        if self.node_timing is not None:
                            self.node_timing.kind = "事件"
                            self.node_timing.outcome = "跳过"
                        return "确认事件选项", position
            else:
                for text, position in frame.text_positions((1570, 395, 2460, 790)):
                    if search(r"\b(decline|leave|walk away|do nothing)\b|拒绝|离开|什么也不做", text, flags=IGNORECASE):
                        self.event_confirm = True
                        self.entering_encounter = False
                        return "选择离开事件", position
        if frame.find("starting_team_assets"):
            if not frame.selected_tab((880, 94, 1080, 110)):
                return "切换到随机队伍", (975, 84)
            if frame.bottom_right_button_ready():
                self.schema = 1
                return "使用随机队伍开局", START_CRAFT
        if position := frame.find("schemacraft_entry_assets"):
            return "打开图式构筑", position
        if position := frame.find("home/drive_assets") or frame.find("drive_assets"):
            return "打开 Drive", position
        if frame.is_lobby() or self.looks_like_pass_screen(frame):
            return self.handle_pass_screen(frame)
        if self.is_defeat_retry(frame):
            return self.leave_defeat()
        if not self.waiting_for_battle and (self.route.target is not None or frame.schema_number() is not None):
            button = frame.text_positions((2070, 1200, 2450, 1350))
            label = " ".join(text for text, _ in button)
            if search(r"\bunreachable\b|无法到达|不可到达", label, flags=IGNORECASE):
                self.route.reject_target()
                self.entering_event = False
                return "关闭节点详情，重新选路", (720, 430)
            if search(r"\benter (representation|event)\b|进入\s*(表象|事件)", label, flags=IGNORECASE):
                return self.enter_node(frame, button[0][1])
        return None

    @staticmethod
    def find_overlay_tutorial_back(frame: SchemacraftFrame):
        position = frame.find("tutorial_back_overlay_assets", threshold=0.93)
        # 首页和罪人卡包页的返回箭头与教程页同形，误点会退出图式构筑或退回奖励选择。
        if position and (frame.is_lobby() or frame.find("sinner_packs_assets")):
            return None
        return position

    def looks_like_pass_screen(self, frame):
        text = frame.read_text((1880, 160, 2420, 290))
        return bool(search(r"经验\s*上限|每周经验|周经验|weekly", text, flags=IGNORECASE))

    def handle_pass_screen(self, frame):
        self.waiting_for_battle = False
        self.log_node(interrupted=True)
        if not self.checked_lobby_limit:
            exp = frame.read_lobby_weekly_exp()
            # 读不出时照常开局，真到上限会由 empty_runs 停下。
            if exp is not None and exp >= WEEKLY_EXP_CAP:
                self.weekly_limit_reached = True
            self.checked_lobby_limit = True
        if self.weekly_limit_reached:
            return "本周图式构筑通行证经验已达上限", None
        if self.empty_runs >= 2:
            return "连续两局未获得通行证经验，已停止", None
        self.schema = None
        self.route = FloorMap()
        self.node_number = 0
        self.map_since = None
        self.regular_wins = 0
        self.reward_counted = False
        self.boss_encounter = False
        self.entering_encounter = False
        self.settle_at_map = False
        self.settlement_confirmed = False
        self.round_exp = None
        self.reset_map_roll()
        self.entering_event = False
        self.event_confirm = None
        self.reset_reward_choices()
        return "进入图式构筑或开始下一局", (2173, 1216)

    def is_defeat_retry(self, frame):
        # Chinese UI has no localized change_team_and_retry template yet.
        text = frame.read_text((2050, 1200, 2460, 1360))
        return bool(search(r"重试|retry", text, flags=IGNORECASE))

    def leave_defeat(self):
        self.end_node_battle("失败")
        self.waiting_for_battle = False
        self.entering_encounter = False
        self.settle_at_map = True
        # 点击地图格之间的空白，关闭战败后的遭遇面板。
        return "战斗失利，返回地图结算本局", (1115, 556)

    def update_schema(self, frame):
        schema = frame.schema_number()
        if self.schema is not None and schema is not None and schema < self.schema:
            return
        if schema is not None and schema != self.schema:
            if self.schema is not None:
                self.regular_wins = 0
                self.route = FloorMap()
                self.reset_map_roll()
            self.schema = schema
            self.node_number = 0
            log.info(f"图式构筑：进入第 {schema} 层")

    def begin_node(self):
        if self.node_timing is None and self.schema is not None:
            started_at = monotonic()
            route_seconds = started_at - self.map_since if self.map_since is not None else None
            self.node_timing = NodeTiming(self.schema, started_at, route_seconds)
            self.map_since = None

    def end_node_battle(self, outcome):
        node = self.node_timing
        if node is not None and node.outcome is None:
            node.kind = "首领战" if self.boss_encounter else "普通战"
            node.outcome = outcome
            node.battle_ended_at = monotonic()
        elif node is not None and outcome == "失败":
            # 失败也会先显示战报，稍后出现重试界面。
            node.outcome = outcome

    def log_node(self, *, interrupted=False):
        node = self.node_timing
        if node is None:
            return
        self.node_timing = None
        self.node_number += 1
        now = monotonic()
        battle = after_battle = "-"
        if node.battle_ended_at is not None:
            after_battle = f"{now - node.battle_ended_at:.2f}"
            if node.battle_started_at is not None:
                battle = f"{node.battle_ended_at - node.battle_started_at:.2f}"
        foreground_wait = node.foreground_wait
        if self.inactive_since is not None:
            foreground_wait += now - self.inactive_since
        log.info(
            "图式构筑节点 运行=%s 局=%s 层=%s 节点=%s 类型=%s 结果=%s "
            "选路秒=%s 节点秒=%.2f 战斗秒=%s 战后秒=%s 前台等待秒=%.2f",
            self.run_id,
            self.completed_rounds + 1,
            node.floor,
            self.node_number,
            node.kind,
            "中断" if interrupted else (node.outcome or "中断"),
            f"{node.route_seconds:.2f}" if node.route_seconds is not None else "-",
            now - node.started_at,
            battle,
            after_battle,
            foreground_wait,
        )

    def should_settle(self):
        return self.settle_at_map or (self.schema is not None and self.schema >= 2)

    def next_map_action(self, frame):
        rolled = frame.blue_fraction((2434, 1060, 2442, 1110)) >= 0.5
        if self.route.entered:
            # 移动过场可能先露出旧地图，等本次投掷的高亮收起再更换地图原点。
            if rolled:
                return None
            self.route.arrive()
            self.entering_event = False
        view = read_map(frame, self.route.current)
        if view is None and not cfg.simulator and not self.map_hover_cleared:
            self.map_hover_cleared = True
            self.map_scan_at = 0
            return "移开鼠标，重新识别地图", CLEAR_MAP_HOVER
        if view is not None:
            self.map_hover_cleared = False
        if view is not None and (target := self.route.choose(view)) is not None:
            self.route.target = target
            kind = self.route.kinds[target]
            self.entering_event = kind in ("event_node", "new")
            if kind == "boss_node":
                label = "选择第 1 层首领节点"
            elif kind == "cleared_node":
                label = "沿最短路回到已通关节点"
            else:
                label = "前往相邻的新节点"
            return label, view.nodes[target].point

        if not rolled and not (view and any(view.roads.values())):
            if frame.blue_fraction((2234, 1060, 2330, 1106)) > 0.45:
                self.route.rejected.clear()
                self.reset_map_roll()
                return "投掷骰子", ROLL_DICE
            return None

        now = monotonic()
        if not self.map_scan_at:
            self.map_scan_at = now + 2
        elif now >= self.map_scan_at:
            if self.map_scans is None:
                self.map_scans = (SCAN_MAP_UP, SCAN_MAP) if frame.map_route_above() else (SCAN_MAP, SCAN_MAP_UP)
            if self.map_scans:
                position, self.map_scans = self.map_scans[0], self.map_scans[1:]
                self.map_scan_at = now + 4
                log.info("图式构筑：%s，调整地图后重试", "未识别到玩家图标" if view is None else "未识别到可达路线")
                return "搜索地图上可达的节点", position
            self.save_map_failure(frame, "未识别到玩家图标" if view is None else "未识别到可达路线")
            raise RuntimeError("未识别到通往新节点的路线，已保留当前局")
        return None

    def save_map_failure(self, frame, reason):
        path = Path("cache/schemacraft") / f"{self.run_id}-map-failure.png"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(frame.color).save(path)
            log.warning(
                "图式构筑：%s，当前位置=%s，目标=%s，彩色截图=%s", reason, self.route.current, self.route.target, path
            )
        except OSError:
            log.exception("图式构筑：保存地图故障截图失败")

    def reset_map_roll(self):
        self.map_scan_at = 0
        self.map_scans = None
        self.map_hover_cleared = False

    def enter_node(self, frame, position):
        self.update_schema(frame)
        if self.should_settle():
            self.entering_encounter = False
            return "关闭遭遇面板，准备结算", (720, 430)
        if self.schema is None:
            return None
        target = self.route.target
        kind = self.route.kinds.get(target)
        visited = kind == "cleared_node" or bool(frame.find("already_visited_assets", threshold=0.90))
        title = ""
        if not visited and (not self.entering_encounter or kind == "boss_node" or target is None):
            title = frame.read_text((1770, 38, 2520, 176))
            visited = bool(search(r"\balready\s*visited\b|已访问|已探索|已通过", title, flags=IGNORECASE))
        boss = bool(frame.find("boss_encounter_assets", threshold=0.9))
        boss = boss or bool(search(r"\bboss\s+encounter\b|头目遭遇", title, flags=IGNORECASE))
        # 进入时的 CONNECTING 提示可能遮住标题，保留此节点已经核实的首领身份。
        boss = boss or (self.entering_encounter and self.route.entered and self.boss_encounter and kind == "boss_node")
        # 接手续局或跨多格点首领时，先从详情核实目标。
        if target is None and not boss:
            return "关闭节点详情，重新选路", (720, 430)
        if target is not None:
            x, y = self.route.current
            if abs(target[0] - x) + abs(target[1] - y) > 1 and not boss:
                self.route.reject_target()
                self.entering_event = False
                return "关闭节点详情，重新选路", (720, 430)
        self.route.entered = target is not None
        self.reset_map_roll()
        if target is not None and visited:
            self.route.kinds[target] = "cleared_node"
            self.entering_encounter = self.entering_event = False
            return "确认移动到已通关节点", position
        if target is not None and search(r"\bregular\s+encounter\b|普通遭遇", title, flags=IGNORECASE):
            self.route.kinds[target] = "regular_encounter_node"
            self.entering_event = False
        elif target is not None and search(r"\bevent\b|事件", title, flags=IGNORECASE):
            self.route.kinds[target] = "event_node"
            self.entering_event = True
        self.begin_node()
        self.boss_encounter = boss
        self.entering_encounter = True
        self.reward_counted = False
        return ("进入事件节点" if self.route.kinds.get(target) == "event_node" else "进入遭遇节点"), position

    def record_regular_win(self):
        if not self.boss_encounter and not self.reward_counted:
            self.regular_wins += 1
            self.reward_counted = True
            log.info(f"图式构筑：第 {self.schema or '?'} 层已赢 {self.regular_wins} 场普通战")

    @staticmethod
    def parse_weekly_limit(text):
        compact = text.replace(" ", "").replace(",", "").replace("，", "")
        for slash in ("／", "∕", "⁄", "|", "｜"):
            compact = compact.replace(slash, "/")
        pairs = findall(r"(\d+)/(\d+)", compact)
        if len(pairs) != 1:
            return None
        current, total = int(pairs[0][0]), int(pairs[0][1])
        if total <= 0 or current > total:
            return None
        return current, total

    def weekly_limit_status(self, frame, boxes):
        pairs = [self.parse_weekly_limit(frame.read_text(box)) for box in boxes]
        if any(pair is None for pair in pairs) or len(set(pairs)) != 1:
            return None
        current, total = pairs[0]
        return "reached" if current >= total else "below"

    def reset_reward_choices(self):
        self.reward_picks.clear()
        self.missed_reward_picks.clear()
        self.pending_reward = None
        self.pending_sliver_tab = None
        self.reward_team_full = False
        self.keep_existing_team = False
        self.team_sliver_tab = None
        self.keep_existing_ego = False
        self.ego_sliver_tab = None

    def skip_pending_reward(self):
        if self.pending_reward is not None:
            self.missed_reward_picks.add((self.pending_reward.label, self.pending_reward.position[0]))
            self.pending_reward = None

    @staticmethod
    def _id_tab_area(frame: SchemacraftFrame, ego_pips: list[tuple[int, int]] | None = None):
        if ego_pips is None:
            raw_ego = frame.find("ego_reward_pips", (1100, 410, 2350, 690), threshold=0.83)
            ego_pips = sorted(raw_ego) if isinstance(raw_ego, list) else []
        return (280, 340, min((x for x, _ in ego_pips), default=2200), 414)

    def _id_sliver_tabs(self, frame: SchemacraftFrame, id_area) -> list[tuple[int, int]]:
        raw = frame.find("sliver_tab", id_area, threshold=0.84)
        tabs: list[tuple[int, int]] = sorted(raw) if isinstance(raw, list) else []
        if self.pending_sliver_tab is not None:
            px, py = self.pending_sliver_tab
            if id_area[0] <= px <= id_area[2] and not any(abs(px - x) < 40 for x, _ in tabs):
                tabs.insert(0, (px, py))
        if not tabs:
            tabs = sorted(
                pos
                for text, pos in frame.text_positions(id_area)
                if search(r"sliver|残片", text, flags=IGNORECASE)
                and not search(r"e\.?g\.?[o0]", text, flags=IGNORECASE)
            )
        return tabs

    def _reward_candidates(self, frame: SchemacraftFrame, label: str, id_area, ego_pips: list[tuple[int, int]]):
        if label == "招募新的人格":
            if self.reward_team_full:
                return []
            raw = frame.find("team_tab", id_area, threshold=0.82)
            return sorted(raw) if isinstance(raw, list) else []
        if label == "选取 E.G.O.":
            return ego_pips
        return self._id_sliver_tabs(frame, id_area)

    def choose_reward(self, frame: SchemacraftFrame):
        counts = {category: (0, 1) for category in ("ID", "EGO") if frame.has_empty_counter(category.lower())}
        pending = self.pending_reward
        if not counts or (pending is not None and pending.category not in counts):
            text = frame.read_text((2344, 1276, 2497, 1358)).upper().replace(".", "").replace(" ", "")
            for category, count, total in findall(r"(ID|人格|EG[O0])(\d+)[/／](\d+)", text):
                key = "ID" if category in ("ID", "人格") else "EGO"
                counts[key] = int(count), int(total)
        if pending is not None:
            counter = counts.get(pending.category)
            if counter is not None and counter[0] > pending.count_before:
                self.reward_picks.add(pending.position[0])
                self.pending_reward = None
            elif monotonic() < pending.deadline:
                return (pending.label, pending.position) if counter is not None else None
            else:
                self.skip_pending_reward()

        raw_ego = frame.find("ego_reward_pips", (1100, 410, 2350, 690), threshold=0.83)
        ego_pips: list[tuple[int, int]] = sorted(raw_ego) if isinstance(raw_ego, list) else []
        id_area = self._id_tab_area(frame, ego_pips)
        for label, category, x_offset in (
            ("招募新的人格", "ID", 83),
            ("选取 E.G.O.", "EGO", 95),
            ("选取人格碎片", "ID", -83),
        ):
            count, total = counts.get(category, (0, 0))
            if count >= total:
                continue
            for x, y in self._reward_candidates(frame, label, id_area, ego_pips):
                position = (x + x_offset, 600)
                if any(abs(position[0] - picked) < 170 for picked in self.reward_picks):
                    continue
                if any(
                    label == missed_label and abs(position[0] - missed_x) < 30
                    for missed_label, missed_x in self.missed_reward_picks
                ):
                    continue
                if frame.blue_fraction((position[0] - 110, 405, position[0] + 110, 427)) > 0.15:
                    continue
                if label == "选取人格碎片":
                    if not frame.card_tab_selected((x, y), (x - 144, y)):
                        self.pending_sliver_tab = (x, y)
                        return "切换到碎片奖励", (x, y)
                    if self.pending_sliver_tab is not None and abs(x - self.pending_sliver_tab[0]) < 40:
                        self.pending_sliver_tab = None
                self.pending_reward = RewardChoice(label, position, category, count, monotonic() + 8)
                return label, position
        return None
