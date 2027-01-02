from dataclasses import dataclass
from pathlib import Path
from re import IGNORECASE, findall, search
from threading import Event
from time import monotonic, time_ns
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
from tasks.tools.schemacraft_map import GRID_SPACING, FloorMap, _read_remaining_rolls, image_edges, read_map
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
REVEAL_ABOVE = (1200, 520)
REVEAL_BELOW = (1200, 960)
CLEAR_MAP_HOVER = (1920, 70)  # 顶栏空白，避开地图节点和右侧功能按钮。
FAST_REPEAT_POSITIONS = (MAP_SETTINGS, REPORT_CONFIRM, RESULT_CONFIRM, PASS_CONFIRM, SCHEMA_CONFIRM, START_CRAFT)
FAST_REPEAT_LABELS = (
    "进入遭遇节点",
    "进入事件节点",
    "确认事件选项",
    "开始自动战斗，等待报告",
    "关闭 E.G.O. 详情，继续战斗",
    "战斗失利，返回地图结算本局",
    "关闭遭遇面板，准备结算",
    "打开选中的奖励包",
    "关闭图式构筑教程",
    "跳过精英奖励",
    "确认精英奖励",
    "确认放弃精英奖励",
    "确认休整奖励",
    "确认未领取奖励提示",
    "前往新节点",
    "沿最短路回到已通关节点",
    "确认移动到已通关节点",
    "关闭节点详情，重新选路",
    "结束本局并结算经验",
    "确认按当前进度结算",
)


def pack_counts(gray):
    """三个卡包的可选人格数。混合包的左边是人格，右边是 E.G.O.。"""
    counts = []
    for center in (316, 635, 952):
        strip = gray[396:452, center - 83 : center + 44] > 144
        stats = cv2.connectedComponentsWithStats(strip.astype(np.uint8))[2][1:]
        numbers = sorted((x, y, w, h) for x, y, w, h, area in stats if 21 <= h <= 34 and 5 <= w <= 18 and area >= 78)
        if not numbers:
            return None  # 标题出现后卡包还需要一段时间才会展开
        x, y, w, h = numbers[0]
        # 字体中的 1 较窄，2 的左下角有竖笔，3 的左下角留空。
        left = strip[y + h * 2 // 3 : y + h - 4, x : x + w // 2]
        counts.append(1 if w <= 9 else 2 if left.mean() > 0.55 else 3)
    return counts


def card_cost(frame, x, y):
    """匹配蓝色费用菱形里的数字。未知费用排在已知费用后面。"""
    digits = np.hsplit(frame.template("cost_digits")[0], 5)
    roi = frame.gray[y - 13 : y + 14, x - 12 : x + 13]
    if roi.shape != (27, 25):
        return -1
    scores = [cv2.matchTemplate(roi, digit, cv2.TM_CCOEFF_NORMED).max() for digit in digits]
    return int(np.argmax(scores)) if max(scores) >= 0.61 else -1
WEEKLY_EXP_CAP = 1000
LAST_SCHEMA = 1
RESULT_LIMIT_BOXES = ((1250, 120, 1750, 220), (1280, 100, 1720, 190))
# 1 层战后奖励固定卡槽坐标（2560×1440，对应 #1106）：
# 5 人格包与 3 人格+2 E.G.O. 混合包的右上角“残片+1”标签与卡心均按 16:9 固定比例分布。
ID_SLIVER_TABS_5 = ((690, 384), (1024, 384), (1356, 384), (1690, 384), (2024, 384))
ID_SLIVER_TABS_MIXED = ((670, 384), (1004, 384), (1338, 384))
EGO_SLOTS_MIXED = ((1611, 600), (1945, 600))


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

    def has_ego_divider(self) -> bool:
        # 3 人格 + 2 E.G.O. 混合包在卡牌下方（y=520..560, x=729..738）有固定金色竖线分隔，
        # 实测 103 帧混合包峰值 84.6~84.7、全人格包仅 0.3~0.4，可免模板免 OCR 区分版式。
        strip = self.gray[520:560, 729:738].astype(np.float32)
        return max(float((strip[:, c] - 0.5 * (strip[:, c - 2] + strip[:, c + 2])).mean()) for c in range(2, 7)) > 35.0

    def read_ocr(self, box):
        left, top, right, bottom = (coord // 2 for coord in box)
        crop = Image.fromarray(self.color[top:bottom, left:right])
        crop = crop.resize((crop.width * 3, crop.height * 3), Image.Resampling.LANCZOS)
        return ocr.run(crop)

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
            if floor := search(r"(?:第|schema)\s*([123一二三])", title, flags=IGNORECASE):
                return "123一二三".index(floor[1]) % 3 + 1
        return None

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


class SchemacraftRunner:
    def __init__(self, on_status: Callable[[str], None] | None = None):
        self._on_status = on_status
        self.completed_rounds = 0
        self.stop_requested = Event()
        self.waiting_for_battle = False
        self.battle_turn = 0
        self.reward_seen_at = None
        self.reward_team_full = False
        self.keep_existing_team = False
        self.team_sliver_tab: tuple[int, int] | None = None
        self.keep_existing_ego = False
        self.ego_sliver_tab: tuple[int, int] | None = None
        self.respite_picked = False
        self.schema = None
        self.floor_cleared = False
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
        self.reset_map_roll()
        self.entering_event = False
        self.event_confirm = None
        self.confirm_screen = None
        self.confirm_clicked_at = 0
        self.run_id = time_ns()
        self.node_number = 0
        self.node_timing: NodeTiming | None = None
        self.map_since: float | None = None
        self.defeat_map_since: float | None = None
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
        if auto.check_pause():
            raise RuntimeError("请先恢复 AALC 的输入")
        path_manager.initialize_paths(reset_eliminations=False)
        templates = {}
        timeout = get_task_stall_timeout()

        last_action = None
        last_progress = monotonic()
        last_click = last_progress
        last_connection_check = last_progress
        self.battle_turn = 0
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
                self.inactive_since = None
                self._emit_status("继续识别游戏画面")
            frame = None
            if (image := auto.take_screenshot(gray=False, interval=0)) is not None:
                width, height = image.size
                if hwnd is not None and (width, height) != (screen.handle.width(True), screen.handle.height(True)):
                    raise RuntimeError("请让游戏窗口完整显示在同一块屏幕上")
                if abs(width * 9 - height * 16) > 16:
                    raise RuntimeError("请将游戏画面设为 16:9")
                was_in_battle = self.waiting_for_battle
                frame = SchemacraftFrame(image, templates)
                action = self.next_action(frame)
                if was_in_battle and not self.waiting_for_battle:
                    self.battle_turn = 0
                    last_progress = monotonic()
                # 战后界面与地图节点常在淡入或掷骰收尾时吞掉首击。
                # 非消耗型确认/导航按钮用 0.55s 短间隔补点，投骰/选卡等状态变更操作仍保持长冷却。
                fast_repeat = bool(
                    action
                    and (
                        action[1] in FAST_REPEAT_POSITIONS
                        or action[0] in FAST_REPEAT_LABELS
                        or action[0].endswith("层首领节点")
                    )
                )
                repeat_delay = (
                    0.55
                    if fast_repeat
                    else (1.2 if action and action[1] == REWARD_CONFIRM else 2.0)
                )
                repeat_click = (
                    action
                    and (
                        last_connection_check > last_click
                        or fast_repeat
                        or action[1] in (REWARD_CONFIRM, TEAM_LIMIT_CANCEL)
                        or action[0]
                        in (
                            "选择离开事件",
                            "选择人格数量最多的奖励包",
                            "选择重抽次数和罪人包",
                            "选择第一位罪人的奖励包",
                            "切换到碎片奖励",
                            "队伍已满，改领人格碎片",
                            "保留已有 E.G.O.",
                            "改领 E.G.O. 碎片",
                            "招募新的人格",
                            "选取人格碎片",
                            "选取 E.G.O.",
                            "休整领取额外骰子",
                            "投掷骰子",
                            "重投避开精英战",
                            "重投直达首领",
                            "重投跳过低点数",
                        )
                    )
                    and monotonic() - last_click > repeat_delay
                )
                if action and (action != last_action or repeat_click):
                    label, position = action
                    if position is None:
                        log.info(f"图式构筑：{label}")
                        self._emit_status(label)
                        return
                    if self.stop_requested.is_set():
                        break
                    if hwnd is None or (
                        screen.handle.hwnd == hwnd and (not require_foreground or screen.handle.isActive)
                    ):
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
                    if turn and int(turn[1]) > self.battle_turn:
                        self.battle_turn = int(turn[1])
                        last_progress = monotonic()
                        continue
                    # 战斗暂停图标仍在画面上且尚未停滞 30 秒，跳过每 10 秒一次的 14 模板断连排查。
                    if now - last_progress < 30:
                        last_connection_check = now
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
            # 非战斗界面使用短轮询压缩选路与战后领奖耗时，战斗中 0.50s 兼顾低截屏与战报响应速度。
            self.stop_requested.wait(0.50 if self.waiting_for_battle else 0.14)
        self._emit_status("图式构筑已停止")

    def perform_action(self, position, width, height, *, steam):
        x = round(position[0] * width / 2560)
        y = round(position[1] * height / 1440)
        if position in (REVEAL_ABOVE, REVEAL_BELOW):
            # 按骰点幅度拖图，掷 3 点时单次拖动即可将画面外第 3 格拉进可点击区域并保留玩家锚点。
            distance = round(height * self.reveal_distance / 1440)
            auto.mouse_drag(x, y, 0.25, 0, distance if position == REVEAL_ABOVE else -distance)
        elif position in (SCAN_MAP, SCAN_MAP_UP):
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
        # 战斗期间优先短路：只检查暂停/战报/误触 E.G.O. 详情，避免每帧空跑 20+ 个非战斗模板。
        if self.waiting_for_battle:
            if frame.find("battle_pause_assets"):
                if self.node_timing is not None and self.node_timing.battle_started_at is None:
                    self.node_timing.kind = self.battle_kind()
                    self.node_timing.battle_started_at = monotonic()
                return None
            if frame.find("battle_report_assets"):
                self.end_node_battle()
                self.waiting_for_battle = False
                self.entering_encounter = False
                return "确认战斗报告", REPORT_CONFIRM
            if frame.find("ego_passives_assets", threshold=0.91):
                return "关闭 E.G.O. 详情，继续战斗", (690, 280)
        if self.respite_picked and not frame.find("respite_title_assets"):
            self.respite_picked = False
        if position := (
            frame.find("tutorial_back_assets", threshold=0.93)
            or frame.find("tutorial_back_mobile_assets", threshold=0.93)
            or frame.find("tutorial_back_overlay_assets", threshold=0.93)
        ):
            # 首页和罪人卡包页也有相似的返回箭头，三种教程模板都需要排除这两页（PR #1175）。
            if not (frame.is_lobby() or frame.find("schemacraft_pass_assets") or frame.find("sinner_packs_assets")):
                return "关闭图式构筑教程", position
        if self.map_since is not None and not self.entering_encounter and not self.should_settle():
            # 正常在地图选路时前置检查地图和节点详情，跳过 15+ 个战后/结算模板匹配。
            if position := frame.find("enter_representation_assets"):
                return self.enter_node(frame, position)
            if frame.find("map_info_assets", threshold=0.92):
                self.update_schema(frame)
                if self.schema is None:
                    return None
                return self.next_map_action(frame)
        if frame.find("choose_elite_reward_assets", threshold=0.91):
            self.end_node_battle("胜利")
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
        if frame.find("schemacraft_pass_assets") or frame.is_lobby():
            return self.handle_pass_screen(frame)
        # 结算后误退到驾驶席时，先重新进入图式构筑，再由首页处理结算状态（PR #1175）。
        if position := frame.find("schemacraft_entry_assets"):
            return "打开图式构筑", position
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
            return "保留现有队伍", TEAM_LIMIT_CANCEL
        if frame.find("battle_report_assets"):
            # 胜负都会显示同一份战报。这里只停止战斗计时，等到奖励或重试界面再判定。
            self.end_node_battle()
            self.waiting_for_battle = False
            self.entering_encounter = False
            return "确认战斗报告", REPORT_CONFIRM
        schema_clear = bool(frame.find("schema_clear_rewards_assets"))
        if schema_clear or frame.find("sinner_packs_assets"):
            self.end_node_battle("胜利")
            if schema_clear:
                self.floor_cleared = True
                if self.schema == LAST_SCHEMA:
                    self.settle_at_map = True
            self.reset_reward_choices()
            screen_tag = "schema_clear" if schema_clear else "sinner_packs"
            if frame.bottom_right_button_ready():
                self.confirm_screen = screen_tag
                self.confirm_clicked_at = monotonic()
                return ("确认本层通关奖励" if schema_clear else "确认罪人奖励包"), SCHEMA_CONFIRM
            if self.confirm_screen == screen_tag and monotonic() - self.confirm_clicked_at < 4.5:
                return None
            if schema_clear:
                return "选择重抽次数和罪人包", (358, 536)
            return "选择第一位罪人的奖励包", (370, 360)
        if frame.find("battle_reward_pack_choice_assets"):
            self.end_node_battle("胜利")
            self.reset_reward_choices()
            self.record_regular_win()
            if frame.bottom_right_button_ready():
                return "打开选中的奖励包", (2330, 1319)
            counts = pack_counts(frame.gray)
            if counts is None:
                return None
            index = max(range(3), key=lambda i: (counts[i], i == 1))
            log.info("图式构筑：各包人格数=%s，选择第 %s 包", counts, index + 1)
            return "选择人格数量最多的奖励包", ((628, 1268, 1908)[index], 550)
        boss_reward = frame.find("boss_clear_reward_assets")
        if boss_reward or frame.find("clear_reward", (240, 27, 840, 89), threshold=0.88):
            self.end_node_battle("胜利")
            if not boss_reward:
                self.record_regular_win()
            if self.keep_existing_team:
                # 取消超员弹窗后满员人格仍处于选中态，按固定槽位将其切到残片后再确认。
                if self.team_sliver_tab is None:
                    id_tabs = ID_SLIVER_TABS_MIXED if frame.has_ego_divider() else ID_SLIVER_TABS_5
                    for x, y in id_tabs:
                        if frame.blue_fraction((x - 193, 405, x + 27, 427)) > 0.15 and frame.card_tab_selected(
                            (x - 144, y), (x, y)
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
                # 取消弹窗后替换选项仍然选中，先按固定 E.G.O. 槽位切到残片，未命中再兜底 OCR。
                if self.ego_sliver_tab is None and frame.has_ego_divider():
                    for cx, _ in EGO_SLOTS_MIXED:
                        tab = (cx + 109, 384)
                        if frame.blue_fraction((cx - 110, 405, cx + 110, 427)) > 0.15 and frame.card_tab_selected(
                            (cx - 31, 384), tab
                        ):
                            self.ego_sliver_tab = tab
                            break
                if self.ego_sliver_tab is None:
                    # 兼容七卡包等非常规布局：最右一张的 E.G.O. 碎片标签在 x=2400 附近。
                    for text, (x, y) in frame.text_positions((1470, 340, 2520, 413)):
                        if (
                            search(r"sliver|残片|碎片", text, flags=IGNORECASE)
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
                self.confirm_screen = "reward"
                self.confirm_clicked_at = monotonic()
                return "领取战后奖励", REWARD_CONFIRM
            if self.confirm_screen == "reward" and monotonic() - self.confirm_clicked_at < 4.5:
                return None
            return self.choose_reward(frame)
        if frame.find("ego_passives_assets", threshold=0.91):
            # 移动端可能打开技能详情并暂停战斗，关闭后让当前战斗继续。
            self.waiting_for_battle = True
            return "关闭 E.G.O. 详情，继续战斗", (690, 280)
        if frame.find("battle_pause_assets"):
            self.waiting_for_battle = True
            if self.node_timing is not None and self.node_timing.battle_started_at is None:
                self.node_timing.kind = self.battle_kind()
                self.node_timing.battle_started_at = monotonic()
            return None
        if frame.find("respite_title_assets"):
            self.entering_encounter = False
            self.reset_map_roll()
            if self.node_timing is not None:
                self.node_timing.kind = "休整"
            if self.respite_picked and search(
                r"未领取|unclaimed",
                frame.read_text((900, 450, 1750, 580)),
                flags=IGNORECASE,
            ):
                # 此处只确认不使用剩余通用碎片，下一页仍要选定人格。
                return "确认未领取奖励提示", (1480, 916)
            if self.respite_picked and (position := frame.blue_button_center()):
                if self.node_timing is not None:
                    self.node_timing.outcome = "领取额外骰子"
                return "确认休整奖励", position
            if self.node_timing is not None and self.node_timing.outcome == "领取额外骰子":
                return None
            self.respite_picked = True
            return "休整领取额外骰子", (2128, 538)
        if position := frame.find("to_battle_assets", threshold=0.78):
            if frame.blue_fraction(frame.box("to_battle_assets")) > 0.15:
                self.waiting_for_battle = True
                self.battle_turn = 0
                return "开始自动战斗，等待报告", position
        if position := frame.find("enter_representation_assets"):
            return self.enter_node(frame, position)
        if frame.find("map_info_assets", threshold=0.92):
            if self.entering_encounter:
                return None
            node = self.node_timing
            if node and node.battle_ended_at is not None and node.outcome is None:
                # 失败时底图会比重试面板更早出现，也可能直接回到未通关节点的禁用骰子地图。
                if self._has_bottom_right_button(frame) and self.is_defeat_retry(frame):
                    return self.leave_defeat()
                now = monotonic()
                if self.defeat_map_since is None:
                    self.defeat_map_since = now
                    return None
                if now - self.defeat_map_since < 2.5:
                    return None
                return self.settle_defeat_on_map()
            self.defeat_map_since = None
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
                for text, position in frame.text_positions((2080, 420, 2470, 980)):
                    if text.replace(" ", "").lower() in ("confirm", "确认", "确定"):
                        if self.node_timing is not None:
                            self.node_timing.kind = "事件"
                            self.node_timing.outcome = "跳过"
                        return "确认事件选项", position
            else:
                for text, position in frame.text_positions((1570, 395, 2460, 960)):
                    if search(
                        r"^\s*(?:decline|reject|leave|walk away|do nothing|skip)\b|^\s*(?:拒绝|离开|跳过|退出|什么也不做)",
                        text,
                        flags=IGNORECASE,
                    ):
                        self.event_confirm = True
                        self.entering_encounter = False
                        return "选择离开事件", position
        if frame.find("starting_team_assets"):
            ready = frame.bottom_right_button_ready((2110, 1240, 2450, 1360))
            if self.confirm_screen == "starting_team" and monotonic() - self.confirm_clicked_at < 4.5:
                return ("使用随机队伍开局", START_CRAFT) if ready else None
            if not frame.selected_tab((880, 94, 1080, 110)):
                return "切换到随机队伍", (975, 84)
            if ready:
                self.schema = 1
                self.confirm_screen = "starting_team"
                self.confirm_clicked_at = monotonic()
                return "使用随机队伍开局", START_CRAFT
            return None
        if position := frame.find("home/drive_assets") or frame.find("drive_assets"):
            return "打开 Drive", position
        if self.schema is None and self.looks_like_pass_screen(frame):
            return self.handle_pass_screen(frame)
        if not self.waiting_for_battle and (self.schema is not None or self.route.target is not None) and self._has_bottom_right_button(frame):
            button = frame.text_positions((2050, 1200, 2460, 1360))
            label = " ".join(text for text, _ in button)
            if search(r"重试|retry", label, flags=IGNORECASE):
                return self.leave_defeat()
            if self.route.target is not None or self.schema is not None or frame.schema_number() is not None:
                if search(r"\bunreachable\b|无法到达|不可到达", label, flags=IGNORECASE):
                    self.route.reject_target()
                    self.entering_event = False
                    return "关闭节点详情，重新选路", (720, 430)
                if search(r"\benter (representation|event)\b|进入\s*(表象|事件)", label, flags=IGNORECASE):
                    return self.enter_node(frame, button[0][1])
        return None

    @staticmethod
    def _has_bottom_right_button(frame: SchemacraftFrame) -> bool:
        if frame.blue_fraction((2070, 1200, 2450, 1350)) > 0.10:
            return True
        # 排除 NOW LOADING 橙黄色进度条，避免加载过场触发 RapidOCR 阻塞数十秒。
        color = getattr(frame, "color", None)
        if isinstance(color, np.ndarray):
            bar = color[600:685, 920:1240].astype(np.int16)
            if ((bar[:, :, 0] > 180) & (bar[:, :, 1] > 100) & (bar[:, :, 2] < 70)).mean() > 0.02:
                return False
        gray = getattr(frame, "gray", None)
        return isinstance(gray, np.ndarray) and float((gray[600:675, 1035:1225] > 120).mean()) > 0.03

    def looks_like_pass_screen(self, frame):
        # 避免在黑屏/加载过场帧反复触发 RapidOCR：首页右上周经验区必须有可见亮字。
        gray = getattr(frame, "gray", None)
        if isinstance(gray, np.ndarray) and float((gray[80:145, 940:1210] > 120).mean()) < 0.015:
            return False
        text = frame.read_text((1880, 160, 2420, 290))
        return bool(search(r"经验\s*上限|每周经验|周经验|weekly", text, flags=IGNORECASE))

    def handle_pass_screen(self, frame):
        self.waiting_for_battle = False
        self.log_node(interrupted=True)
        if self.weekly_limit_reached:
            return "本周图式构筑通行证经验已达上限", None
        if self.empty_runs >= 2:
            return "连续两局未获得通行证经验，已停止", None
        self.schema = None
        self.floor_cleared = False
        self.route = FloorMap()
        self.node_number = 0
        self.map_since = None
        self.defeat_map_since = None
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
        self.confirm_screen = None
        self.confirm_clicked_at = 0
        self.reset_reward_choices()
        return "进入图式构筑或开始下一局", (2173, 1216)

    def is_defeat_retry(self, frame):
        # Chinese UI has no localized change_team_and_retry template yet.
        text = frame.read_text((2050, 1200, 2460, 1360))
        return bool(search(r"重试|retry", text, flags=IGNORECASE))

    def leave_defeat(self):
        self.end_node_battle("失败")
        self.defeat_map_since = None
        self.waiting_for_battle = False
        self.entering_encounter = False
        self.route.entered = False
        self.settle_at_map = True
        # 点击地图格之间的空白，关闭战败后的遭遇面板。
        return "战斗失利，返回地图结算本局", (1115, 556)

    def settle_defeat_on_map(self):
        self.end_node_battle("失败")
        self.log_node()
        self.defeat_map_since = None
        self.waiting_for_battle = False
        self.entering_encounter = False
        self.route.entered = False
        self.settle_at_map = True
        return "战斗失利，打开地图设置结算本局", MAP_SETTINGS

    def update_schema(self, frame):
        if self.schema is not None and not self.floor_cleared:
            return
        schema = frame.schema_number()
        if self.floor_cleared:
            # 同一奖励画面可能出现多帧，只在下一张地图到达时换层一次。
            self.floor_cleared = False
            if self.schema is not None:
                schema = self.schema + 1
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

    def battle_kind(self):
        if self.boss_encounter:
            return "首领战"
        return "精英战" if self.route.kinds.get(self.route.target) == "elite_node" else "普通战"

    def end_node_battle(self, outcome=None):
        node = self.node_timing
        if node is None:
            return
        if node.battle_ended_at is None:
            node.kind = self.battle_kind()
            node.battle_ended_at = monotonic()
        if outcome is not None:
            node.outcome = outcome
            self.defeat_map_since = None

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
        return self.settle_at_map or (self.schema is not None and self.schema > LAST_SCHEMA)

    def next_map_action(self, frame):
        rolled = frame.blue_fraction((2434, 1060, 2442, 1110)) >= 0.5
        if self.route.entered:
            # 移动过场可能先露出旧地图，等本次投掷的高亮收起再更换地图原点。
            if rolled:
                return None
            self.route.arrive()
            self.entering_event = False
        # 1 步相邻节点（如贴脸首领）无需长镜头平移，0.65s 即可补点；2~3 步远节点留 1.25s 给镜头平移。
        target_wait = 0.65 if len(self.route.path) <= 2 else 1.25
        if self.route.target is not None and monotonic() - self.target_at < target_wait:
            # 点下后镜头会向目标平移。此时不能用过渡帧另选落点或改写路径。
            return None
        if self.reroll_expected_below is not None:
            # 重投动画尚未扣减剩余次数前，只做 0.1ms 像素读数，跳过整张地图的边缘与节点匹配。
            color = getattr(frame, "color", None)
            remaining = _read_remaining_rolls(frame) if isinstance(color, np.ndarray) else None
            if remaining is not None and remaining >= self.reroll_expected_below and monotonic() - self.reroll_at < 3.0:
                return None
        if not rolled and self.reroll_expected_below is None:
            # 未投骰时直接检查投骰条与剩余次数，免去整张地图的节点分类。
            color = getattr(frame, "color", None)
            remaining = _read_remaining_rolls(frame) if isinstance(color, np.ndarray) else None
            if frame.blue_fraction((2234, 1060, 2330, 1106)) > 0.45 or remaining == 0:
                self.route.rejected.clear()
                self.reset_map_roll()
                return "投掷骰子", ROLL_DICE
        view = read_map(frame, self.route.current)
        if self.reroll_expected_below is not None:
            if (
                view is None
                or view.roll is None
                or view.remaining_rolls is None
                or view.remaining_rolls >= self.reroll_expected_below
            ):
                if monotonic() - self.reroll_at < 3.0:
                    return None
                self.reroll_expected_below = None
            else:
                self.reroll_expected_below = None
                self.roll_seen_at = 0
                self.reveals = 0
                self.reveal_distance = GRID_SPACING
                self.map_scan_at = 0
                self.map_scans = None
        if view is None and not cfg.simulator and not self.map_hover_cleared:
            self.map_hover_cleared = True
            self.map_scan_at = 0
            return "移开鼠标，重新识别地图", CLEAR_MAP_HOVER
        if view is not None:
            self.map_hover_cleared = False
        need_fight = self.regular_wins == 0
        if view is not None and (target := self.route.choose(view, need_fight=need_fight)) is not None:
            self.dice_disabled_since = None
            # 亮路由近及远展开，等远处的首领或非战斗推进格亮起，避免提前点下近处的普通战。
            kind = self.route.landing_kind(target)
            steps = len(self.route.path) - 1
            if self.route.target is None and kind != "boss_node":
                if not self.roll_seen_at:
                    self.roll_seen_at = monotonic()
                if (view.roll is None or steps < view.roll) and monotonic() - self.roll_seen_at < 0.45:
                    return None
                if self.reveals < 2 and view.roll and (steps < view.roll or (self.reveals == 0 and view.boss_direction)):
                    direction = view.hidden_road(frame, self.route.current, self.route.visited)
                    if direction and (steps < view.roll or direction * view.boss_direction[1] > 0):
                        if self.reveals == 0:
                            self.reveal_distance = (
                                (465 if direction < 0 else 575) if view.roll >= 3 else GRID_SPACING
                            )
                        else:
                            self.reveal_distance = 220
                        self.reveals += 1
                        label = "查看画面外的亮路" if self.reveals == 1 else "继续查看画面外的亮路"
                        return label, REVEAL_ABOVE if direction < 0 else REVEAL_BELOW
                if reroll_label := self.route.should_reroll(view, target, need_fight=need_fight):
                    log.info(
                        "图式构筑：%s（当前骰点=%s，剩余次数=%s，候选落点=%s）",
                        reroll_label,
                        view.roll,
                        view.remaining_rolls,
                        kind,
                    )
                    self.reroll_expected_below = view.remaining_rolls
                    self.reroll_at = monotonic()
                    self.map_scan_at = 0
                    self.map_scans = None
                    return reroll_label, ROLL_DICE
            if self.route.target != target:
                log.info("图式构筑：骰点=%s 路径=%s 落点=%s", view.roll, self.route.path, kind)
                self.target_at = monotonic()
            self.route.target = target
            self.entering_event = kind in ("event_node", "new")
            if kind == "boss_node":
                label = f"选择第 {self.schema} 层首领节点"
            elif kind == "cleared_node":
                label = "沿最短路回到已通关节点"
            else:
                label = "前往新节点"
            return label, view.nodes[target].point

        if not rolled and not (view and any(view.roads.values())):
            # 剩余免费次数归零时骰子条会变黑并亮起红色畸变提示，此时仍需允许投掷以完成本层。
            if frame.blue_fraction((2234, 1060, 2330, 1106)) > 0.45 or (view is not None and view.remaining_rolls == 0):
                self.route.rejected.clear()
                self.reset_map_roll()
                return "投掷骰子", ROLL_DICE
            if view is not None and view.roll is None and view.remaining_rolls is not None and view.remaining_rolls > 0:
                now = monotonic()
                if self.dice_disabled_since is None:
                    self.dice_disabled_since = now
                elif now - self.dice_disabled_since >= 5.0:
                    self.dice_disabled_since = None
                    self.settle_at_map = True
                    return "当前节点未通关且无法投骰，打开地图设置结算本局", MAP_SETTINGS
            else:
                self.dice_disabled_since = None
            return None
        self.dice_disabled_since = None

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
        self.target_at = 0
        self.roll_seen_at = 0
        self.reveals = 0
        self.reveal_distance = GRID_SPACING
        self.map_scan_at = 0
        self.map_scans = None
        self.map_hover_cleared = False
        self.reroll_expected_below = None
        self.reroll_at = 0
        self.dice_disabled_since = None

    def enter_node(self, frame, position):
        self.update_schema(frame)
        if self.should_settle():
            self.entering_encounter = False
            return "关闭遭遇面板，准备结算", (720, 430)
        if self.schema is None:
            return None
        target = self.route.target
        kind = self.route.kinds.get(target)
        visited = (
            target in self.route.visited
            or kind == "cleared_node"
            or bool(frame.find("already_visited_assets", threshold=0.90))
        )
        boss = bool(frame.find("boss_encounter_assets", threshold=0.9))
        title = ""
        if not visited and (
            target is None or kind in (None, "new") or (kind == "boss_node" and not boss)
        ):
            title = frame.read_text((1770, 38, 2520, 176))
            visited = bool(search(r"\balready\s*visited\b|已访问|已探索|已通过", title, flags=IGNORECASE))
        boss = boss or bool(search(r"\bboss\s+encounter\b|头目遭遇", title, flags=IGNORECASE))
        # 进入时的 CONNECTING 提示可能遮住标题，保留此节点已经核实的首领身份。
        boss = boss or (self.entering_encounter and self.route.entered and self.boss_encounter and kind == "boss_node")
        # 只确认本骰沿亮路选中的目标。接手续局时仍允许确认已打开的首领。
        if target is None and not boss:
            return "关闭节点详情，重新选路", (720, 430)
        if target is not None and (
            not self.route.path or self.route.path[-1] != target or (kind == "boss_node" and not boss)
        ):
            self.route.reject_target()
            self.entering_event = False
            return "关闭节点详情，重新选路", (720, 430)
        self.route.entered = target is not None
        self.reset_map_roll()
        if target is not None and visited:
            self.route.visited.add(target)
            self.entering_encounter = self.entering_event = False
            return "确认移动到已通关节点", position
        if target is not None and search(r"\bregular\s+encounter\b|普通遭遇", title, flags=IGNORECASE):
            self.route.kinds[target] = "regular_encounter_node"
            self.entering_event = False
        elif target is not None and search(r"\belite\s+encounter\b|精英遭遇|精英战|精锐遭遇", title, flags=IGNORECASE):
            self.route.kinds[target] = "elite_node"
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
        if self.battle_kind() == "普通战" and not self.reward_counted:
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
        if total != WEEKLY_EXP_CAP or current > total:
            return None
        return current, total

    def weekly_limit_status(self, frame, boxes):
        pairs = [self.parse_weekly_limit(frame.read_text(box)) for box in boxes]
        if any(pair is None for pair in pairs) or len(set(pairs)) != 1:
            return None
        current, total = pairs[0]
        return "reached" if current >= total else "below"

    def reset_reward_choices(self):
        self.reward_seen_at = None
        self.reward_team_full = False
        self.keep_existing_team = False
        self.team_sliver_tab = None
        self.keep_existing_ego = False
        self.ego_sliver_tab = None
        if self.confirm_screen == "reward":
            self.confirm_screen = None

    def choose_reward(self, frame: SchemacraftFrame):
        # 牌从左到右逐张翻开，等翻牌完成后直接按 16:9 固定槽位坐标切残片/选卡（对应 #1106）。
        if self.reward_seen_at is None:
            self.reward_seen_at = monotonic()
        if monotonic() - self.reward_seen_at < (0.45 if self.should_settle() else 0.65):
            return None
        mixed = frame.has_ego_divider()
        id_tabs = ID_SLIVER_TABS_MIXED if mixed else ID_SLIVER_TABS_5
        selected_ids = [sx for sx, _ in id_tabs if frame.blue_fraction((sx - 193, 405, sx + 27, 427)) > 0.15]
        # 混合包（3 人格 + 2 E.G.O.）固定需选 1 人格 + 1 E.G.O.；5 人格包持续补选直至确认变蓝。
        if not mixed or not selected_ids:
            # 首场普通战仅做 1 次 team_tab 匹配招募第 5 人（保证 1 层首领胜率与速度，且绝不误点“替换人格”）；
            # 之后本局所有选卡全部直接按固定槽位先切“残片+1”再选（对应 #1106），零模板零弹窗。
            if (
                self.regular_wins == 1
                and not self.reward_team_full
                and not selected_ids
                and not self.should_settle()
            ):
                raw_teams = frame.find("team_tab", (400, 350, 2100, 415), threshold=0.82)
                team_xs = [tx for tx, _ in (raw_teams if isinstance(raw_teams, list) else ())]
                recruit_slots = [(sx, sy) for sx, sy in id_tabs if any(abs(tx - (sx - 130)) < 35 for tx in team_xs)]
                if recruit_slots:
                    sx, _ = max(recruit_slots, key=lambda tab: card_cost(frame, tab[0] // 2 + 30, 234))
                    return "招募新的人格", (sx - 83, 600)
            for sx, sy in id_tabs:
                cx = sx - 83
                if sx in selected_ids:
                    continue
                if not frame.card_tab_selected((sx, sy), (sx - 144, sy)):
                    return "切换到碎片奖励", (sx, sy)
                return "选取人格碎片", (cx, 600)
        if mixed:
            for cx, cy in EGO_SLOTS_MIXED:
                if frame.blue_fraction((cx - 110, 405, cx + 110, 427)) > 0.15:
                    continue
                # 已装备的 E.G.O. 上方会出现蓝底替换/残片双标签，先切到残片可避免弹出替换确认框。
                left_tab, right_tab = (cx - 31, 384), (cx + 109, 384)
                if max(frame._pill_metrics(left_tab)[0], frame._pill_metrics(right_tab)[0]) > 12:
                    if not frame.card_tab_selected(right_tab, left_tab):
                        return "改领 E.G.O. 碎片", right_tab
                return "选取 E.G.O.", (cx, cy)
        return None
