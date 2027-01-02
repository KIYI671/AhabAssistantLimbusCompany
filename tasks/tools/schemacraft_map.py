from collections import deque
from dataclasses import dataclass
from math import ceil, floor

import cv2
import numpy as np

Point = tuple[int, int]
MAP_AREA = (64, 148, 2496, 1160)  # 2560×1440，排除顶栏和队伍栏。
GRID_SPACING = 328


@dataclass(frozen=True)
class MapNode:
    kind: str
    point: Point
    highlighted: bool
    score: float = 0.0
    # 实际命中框（左、上、右、下，2560×1440）。格心仍用于连路和点击。
    match_box: tuple[int, int, int, int] | None = None


@dataclass
class MapView:
    nodes: dict[Point, MapNode]
    # 每条边只记录一次。True 是本骰点亮的连线，False 是可见的普通连线。
    roads: dict[tuple[Point, Point], bool]
    roll: int | None = None
    spacing: float = GRID_SPACING
    boss_direction: Point | None = None
    remaining_rolls: int | None = None

    def hidden_road(self, frame, current, visited):
        """亮线或被顶栏遮住的高亮格只触发拖图，移动仍须重读节点和亮线。"""
        if not self.roll:
            return 0
        for cell, node in self.nodes.items():
            if not node.highlighted or cell in visited:
                continue
            x, y = node.point
            for direction in (-1, 1):
                other = (cell[0], cell[1] + direction)
                if other in visited or other in self.nodes:
                    continue
                if abs(other[0] - current[0]) + abs(other[1] - current[1]) > self.roll:
                    continue
                if MAP_AREA[1] <= y + direction * self.spacing <= MAP_AREA[3]:
                    continue
                other_y = round(y + direction * self.spacing)
                mid = (y + other_y) // 2
                scale = self.spacing / GRID_SPACING
                if (
                    round(60 * scale) < mid < 1440 - round(60 * scale)
                    and _lit_road(frame, (x, y), (x, other_y), scale)
                ):
                    return direction
                if 30 < mid < 1410 and frame.blue_fraction((x - 5, mid - 25, x + 5, mid + 25)) > 0.65:
                    return direction
                # 战后提示会遮住正上方的整段路线，格心仍可见。排除左侧楼层和右侧菜单。
                if direction < 0 and 900 <= x <= 1660 and _top_highlight(frame, x, y - self.spacing):
                    return direction
        return 0


def _top_highlight(frame, x, y):
    if not 0 <= y < MAP_AREA[1]:
        return False
    cx, cy = round(x / 2), round(y / 2)
    r, g, b = frame.color[max(0, cy - 29) : cy + 29, cx - 29 : cx + 29].astype(np.int16).transpose(2, 0, 1)
    blue = (b > 125) & (b - r > 50) & (b - g > 45)
    red = (r > 100) & (r - b > 60) & (r - g > 60)
    return blue.mean() > 0.35 or red.mean() > 0.10


def _lit_road(frame, a, b, scale):
    """检查两格之间是否存在本骰点亮的蓝线，兼容边缘红色首领指示的压暗效果。"""
    x, y = (a[0] + b[0]) // 2, (a[1] + b[1]) // 2
    length, width = round(48 * scale), max(2, round(6 * scale))
    horizontal = a[1] == b[1]
    rx, ry = (length, width) if horizontal else (width, length)
    if frame.blue_fraction((x - rx, y - ry, x + rx, y + ry)) > 0.60:
        return True
    offset = max(4, round(9 * scale))
    cross = frame.color if horizontal else frame.color.transpose(1, 0, 2)
    along, across = (x // 2, y // 2) if horizontal else (y // 2, x // 2)
    start, end = along - length // 2, along + length // 2
    if start < 0 or end > cross.shape[1] or across - offset < 0 or across + offset >= cross.shape[0]:
        return False
    strip = cross[across - offset : across + offset + 1, start:end].astype(np.int16)
    blue = strip[:, :, 2] - strip[:, :, :2].max(axis=2)
    core = blue[offset - 1 : offset + 2].mean(axis=0)
    return bool(
        np.mean(core > 50) > 0.25 and np.mean((core > 15) & (core > np.maximum(blue[0], blue[-1]) + 22)) > 0.75
    )


def _road(frame, a, b, scale):
    """检查两格之间的线段，避免把并排但没有道路的节点连起来。"""
    if _lit_road(frame, a, b, scale):
        return True
    x, y = (a[0] + b[0]) // 2, (a[1] + b[1]) // 2
    length = round(48 * scale)
    horizontal = a[1] == b[1]
    offset = max(4, round(9 * scale))
    along, across = (x // 2, y // 2) if horizontal else (y // 2, x // 2)
    start, end = along - length // 2, along + length // 2
    # 灰白色道路也是实边，中心笔画应当连续且比两侧背景亮。
    gray = frame.gray if horizontal else frame.gray.T
    strip = gray[:, start:end]
    center = strip[across - 1 : across + 2].mean(axis=0)
    upper, lower = strip[across - offset], strip[across + offset]
    sides = (upper.astype(float) + lower) / 2
    if center.mean() > max(upper.mean(), lower.mean()) + 8 and np.mean(center > sides + 10) > 0.70:
        return False
    return None


def _best_match(image, template):
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED))
    return score, (x, y)


def _player(frame):
    left, top, right, bottom = (i // 2 for i in MAP_AREA)
    crop = frame.gray[top:bottom, left:right]
    marker = frame.template("player_marker")[0]
    # 常规移动后镜头自动回中，拖图或缩放时再搜全图。
    score, (x, y) = _best_match(frame.gray[310:410, 590:690], marker)
    if score >= 0.72:
        h, w = marker.shape
        return (2 * (590 + x + w // 2), 2 * (310 + y + h // 2)), score, 1
    for scale in (1, 0.9, 0.8, 0.7, 0.6, 0.5):
        template = cv2.resize(marker, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        score, (x, y) = _best_match(crop, template)
        if score < 0.65:
            continue
        h, w = template.shape
        if score < 0.72:
            # 二层起点的红色底图会干扰外圈。在同一候选位置复核中心图案，不能单独用小图找玩家。
            pad = round(18 * scale)
            center = template[pad:-pad, pad:-pad]
            patch = crop[y + pad : y + h - pad, x + pad : x + w - pad]
            if _best_match(patch, center)[0] < 0.76:
                continue
        point = (2 * (left + x + w // 2), 2 * (top + y + h // 2))
        return point, score, scale
    # 竖向拖图的惯性可能把玩家下沿压到编队栏。只在画面中线复核上部，并要求向上有亮路。
    h, w = marker.shape
    score, (x, y) = _best_match(frame.gray[510:628, 590:690], marker[: round(h * 0.65)])
    if score >= 0.78:
        point = (2 * (590 + x + w // 2), 2 * (510 + y + h // 2))
        if _road(frame, point, (point[0], point[1] - GRID_SPACING), 1) is True:
            return point, score, 1
    # 向上大幅拖图（掷 3 点查看下方三格）可能把玩家上沿压到顶栏。在中线复核下部并要求向下有亮路。
    cut = round(h * 0.35)
    score, (x, y) = _best_match(frame.gray[45:165, 590:690], marker[cut:])
    if score >= 0.78:
        point = (2 * (590 + x + w // 2), 2 * (45 + y - cut + h // 2))
        if _road(frame, point, (point[0], point[1] + GRID_SPACING), 1) is True:
            return point, score, 1
    return None


def _read_roll(frame):
    # 只读骰子本身，右侧是剩余投掷次数。问号和滚动动画不作为跨格依据。
    crop = frame.gray[514:570, 1050:1088]
    score, value = max((_best_match(crop, frame.template(f"dice_{n}")[0])[0], n) for n in (1, 2, 3))
    return value if score >= 0.88 else None


def _read_remaining_rolls(frame):
    # 读取剩余免费投掷次数（0~9）。先识读数字框并剔除左侧文字残片，仅在未读出白字时以整条畸变红幅兜底，
    # 避免简中“剩余投掷次数”的“次”字边缘撑宽包围框，也避免首领节点红光误判成图式畸变。
    roi = frame.color[520:563, 1165:1208].astype(np.int16)
    white = (roi[:, :, 0] > 195) & (roi[:, :, 1] > 195) & (roi[:, :, 2] > 195)
    red = (roi[:, :, 0] > 165) & (roi[:, :, 0] - roi[:, :, 1] > 75) & (roi[:, :, 0] - roi[:, :, 2] > 75)
    mask = white.astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    clean = np.zeros_like(mask)
    for idx in range(1, count):
        cx, _, _, cbh, _ = stats[idx]
        if cx == 0 and cbh < 15:
            continue
        clean[labels == idx] = 1
    if red.sum() > 40 and red.sum() >= clean.sum():
        return 0
    x, y, bw, bh = cv2.boundingRect(clean)
    if 19 <= bh <= 28 and 4 <= bw <= 16:
        if bw <= 7:
            return 1
        m = clean[y : y + bh, x : x + bw]
        top = m[:4, 2:-2].mean(axis=1).max() > 0.60
        mid = m[bh // 2 - 3 : bh // 2 + 4, 2:-2].mean(axis=1).max() > 0.55
        bot = m[-4:, 2:-2].mean(axis=1).max() > 0.60
        ul = m[4 : bh // 2 - 1, :3].mean() > 0.40
        ur = m[4 : bh // 2 - 1, -3:].mean() > 0.40
        ll = m[bh // 2 + 2 : -4, :3].mean() > 0.40
        lr = m[bh // 2 + 2 : -4, -3:].mean() > 0.40
        if not top and not bot:
            return 4
        if top and not mid and not bot:
            return 7
        if not mid:
            return 0
        if not ul and ll and not lr:
            return 2
        if not ul and not ll and lr:
            return 3
        if ul and not ur and not ll and lr:
            return 5
        if ul and not ur and ll and lr:
            return 6
        if ul and ur and ll and lr:
            return 8
        if ul and ur and not ll and lr:
            return 9
    warn = frame.color[475:509, 1024:1235].astype(np.int16)
    wred = (warn[:, :, 0] > 110) & (warn[:, :, 0] - warn[:, :, 1] > 45) & (warn[:, :, 0] - warn[:, :, 2] > 45)
    if wred[:, :60].mean() > 0.03 and wred[:, 60:150].mean() > 0.03 and wred[:, 150:].mean() > 0.03:
        return 0
    return None


def _boss_direction(frame, edges, player):
    """屏幕边缘的小首领图标指示方向，不是可点击的地图格。"""
    marker = cv2.resize(image_edges(frame.template("boss_node")[0]), None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA)
    score, (x, y) = _best_match(edges[90:536], marker)
    if score < 0.48:
        return None
    return 2 * x + marker.shape[1] - player[0], 2 * (90 + y) + marker.shape[0] - player[1]


def image_edges(image):
    gray = image.astype(np.float32)
    return gray - cv2.GaussianBlur(gray, (7, 7), 0)


@dataclass(frozen=True)
class _NodeTemplate:
    kind: str
    threshold: float
    image: np.ndarray
    mask: np.ndarray | None
    offset: Point
    coarse: tuple[np.ndarray, np.ndarray] | None = None


def _node_templates(frame, scale):
    cache = getattr(frame, "templates", None)
    key = ("_node_templates", scale)
    if isinstance(cache, dict) and key in cache:
        return cache[key]
    built = []
    for kind, name, threshold in (
        # 已走过的菱形中仍可见原图标，先检查状态。
        ("cleared_node", "cleared_node", 0.50),
        ("event_node", "event_node", 0.48),
        ("respite_node", "respite_node", 0.60),
        ("elite_node", "elite_emblem_node", 0.55),
        ("elite_node", "elite_node", 0.54),
        ("regular_encounter_node", "regular_encounter_node", 0.50),
        ("boss_node", "boss_node", 0.51),
        ("boss_node", "boss_warning_node", 0.62),
    ):
        edges = image_edges(frame.template(name)[0])
        template = cv2.resize(edges, None, fx=2 * scale, fy=2 * scale, interpolation=cv2.INTER_CUBIC)
        h, w = template.shape
        if kind == "cleared_node":
            built.append(_NodeTemplate(kind, threshold, template, None, (-(w // 2), -(h // 2))))
            continue
        # 掩膜和图标模板同分辨率。贴着图标裁出小框，框内的蓝底、镂空处也不参与评分。
        mask = cv2.resize(frame.template(f"{name}_mask")[0], (w, h), interpolation=cv2.INTER_NEAREST)
        x, y, width, height = cv2.boundingRect(mask)
        box = np.s_[y : y + height, x : x + width]
        coarse = None
        if scale == 1:
            # 原尺寸先排除明显不匹配的格子。缩小地图时笔画太细，直接精匹配。
            half = cv2.resize(template[box], (width // 2, height // 2), interpolation=cv2.INTER_AREA)
            coarse = (half, mask[box][::2, ::2].copy())
        built.append(_NodeTemplate(kind, threshold, template[box], mask[box], (x - w // 2, y - h // 2), coarse))
    result = tuple(built)
    if isinstance(cache, dict):
        cache[key] = result
    return result


def _classify(edges, detail, templates, point, scale):
    # 搜索余量只用于校正格心偏移，每个候选位置只比较模板大小的区域。
    margin = round(12 * scale)
    best, kind, match_box = 0.0, "new", None
    for template in templates:
        h, w = template.image.shape
        x, y = point[0] + template.offset[0], point[1] + template.offset[1]
        left, top = max(0, x - margin), max(0, y - margin)
        right, bottom = x + w + margin, y + h + margin
        roi = detail[top:bottom, left:right]
        if roi.shape[0] < h or roi.shape[1] < w:
            continue
        if template.coarse is not None:
            small, mask = template.coarse
            crop = edges[top // 2 : bottom // 2, left // 2 : right // 2]
            scores = cv2.matchTemplate(crop, small, cv2.TM_CCORR_NORMED, mask=mask)
            if cv2.minMaxLoc(scores)[1] < template.threshold / 2:
                continue
        scores = cv2.matchTemplate(roi, template.image, cv2.TM_CCOEFF_NORMED, mask=template.mask)
        # 掩膜覆盖纯色区域时归一化分母为零。
        scores[~np.isfinite(scores)] = -1
        _, score, _, (dx, dy) = cv2.minMaxLoc(scores)
        if score >= template.threshold and score > best:
            best, kind = score, template.kind
            match_box = (left + dx, top + dy, left + dx + w, top + dy + h)
            if kind == "cleared_node":
                break
    return kind, best, match_box


def read_map(frame, current: Point) -> MapView | None:
    """以玩家图标对齐格位。拖动画面只改变点击坐标，不改变本层格位。"""
    player = _player(frame)
    if player is None:
        return None
    (px, py), player_score, scale = player
    spacing = GRID_SPACING * scale
    templates = _node_templates(frame, scale)
    edges = image_edges(frame.gray)
    # 统一在逻辑坐标系中搜索，保留 720p 下半像素的细线差异。
    detail = cv2.resize(edges, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    left, top, right, bottom = MAP_AREA
    radius = round(45 * scale)
    nodes = {current: MapNode("player_marker", (px, py), False, player_score)}
    for dy in range(ceil((top - py) / spacing), floor((bottom - py) / spacing) + 1):
        for dx in range(ceil((left - px) / spacing), floor((right - px) / spacing) + 1):
            x, y = round(px + dx * spacing), round(py + dy * spacing)
            if dx == dy == 0:
                continue
            # 拖图后格心会落在骰子按钮上沿，整块高亮采样区都需避开按钮。
            if x + radius >= 2048 and y + radius >= 992:
                continue
            blue_inner = frame.blue_fraction((x - radius, y - radius, x + radius, y + radius))
            highlighted = blue_inner > 0.35
            kind, score, match_box = _classify(edges, detail, templates, (x, y), scale)
            if not highlighted and kind == "elite_node" and blue_inner > 0.22:
                # 精英图标几乎填满内框，受红光干扰时内框蓝占比会跌到 0.31~0.35，补查外圈蓝底。
                outer = round(75 * scale)
                highlighted = frame.blue_fraction((x - outer, y - outer, x + outer, y + outer)) > 0.40
            if kind != "new" or highlighted:
                nodes[current[0] + dx, current[1] + dy] = MapNode(kind, (x, y), bool(highlighted), score, match_box)

    roads = {}
    for (x, y), node in nodes.items():
        for other in ((x + 1, y), (x, y + 1)):
            if other in nodes:
                lit = _road(frame, node.point, nodes[other].point, scale)
                if lit is not None:
                    roads[((x, y), other)] = lit
    # 无图标、无连线的蓝斑很可能是界面装饰，不写入本层地图。
    connected = {cell for edge in roads for cell in edge}
    nodes = {cell: node for cell, node in nodes.items() if node.kind != "new" or cell in connected}
    direction = None
    if any(roads.values()) and not any(n.kind == "boss_node" for n in nodes.values()):
        direction = _boss_direction(frame, edges, (px, py))
    return MapView(nodes, roads, _read_roll(frame), spacing, direction, _read_remaining_rolls(frame))


class FloorMap:
    def __init__(self):
        self.current = (0, 0)
        self.kinds = {self.current: "start"}
        self.visited = {self.current}
        self.passed: set[Point] = set()
        self.roads: dict[Point, set[Point]] = {}
        self.surveyed: set[Point] = set()
        self.path: tuple[Point, ...] = ()
        self.target: Point | None = None
        self.entered = False
        self.rejected: set[Point] = set()

    def landing_kind(self, cell: Point) -> str:
        # 地图保留原来的遭遇类型，但再次落脚只会触发移动确认。
        return "cleared_node" if cell in self.visited else self.kinds[cell]

    def reject_target(self):
        if self.target is not None:
            self.rejected.add(self.target)
        self.target = None
        self.path = ()
        self.entered = False

    def arrive(self):
        # 点开详情不算移动。路过的格子不等于已完成遭遇。
        if self.entered and self.target is not None:
            self.passed.update(self.path[1:-1])
            self.current = self.target
            self.visited.add(self.current)
            self.rejected.clear()
            self.target = None
            self.path = ()
            self.entered = False

    def observe(self, view: MapView):
        for cell, node in view.nodes.items():
            if node.kind == "cleared_node":
                self.visited.add(cell)
            if cell not in self.kinds or (cell not in self.visited and node.kind != "new"):
                self.kinds[cell] = node.kind
        for a, b in view.roads:
            self.roads.setdefault(a, set()).add(b)
            self.roads.setdefault(b, set()).add(a)

    def _reachable(self, view: MapView):
        # 累积地图只用于规划。本次移动的每条边必须仍在画面中且已点亮。
        lit: dict[Point, set[Point]] = {}
        for (a, b), on in view.roads.items():
            if on:
                lit.setdefault(a, set()).add(b)
                lit.setdefault(b, set()).add(a)
        paths = {self.current: (self.current,)}
        landings = {}
        queue = deque([self.current])
        while queue:
            cell = queue.popleft()
            if len(paths[cell]) > (view.roll or 1):
                continue
            for other in sorted(lit.get(cell, ())):
                if other in paths or other in self.rejected:
                    continue
                node = view.nodes[other]
                # 红色特效可能遮住蓝底。此时仅允许通过已识别的战斗格前往更远的亮格，
                # 必须仍有连续亮路，不能直接点击这个未高亮的格子。
                can_land = node.highlighted or other in self.visited or node.kind == "boss_node"
                if not can_land and node.kind not in ("regular_encounter_node", "elite_node"):
                    continue
                paths[other] = (*paths[cell], other)
                if can_land:
                    landings[other] = paths[other]
                if node.kind != "boss_node":
                    queue.append(other)
        return landings

    def _towards(self, paths, goals, *, to_boss=False, need_fight=False):
        """沿已知道路反向搜索，只接受本骰确实能推进的落点。"""
        distance = dict.fromkeys(goals, 0)
        queue = deque(distance)
        while queue:
            cell = queue.popleft()
            for other in self.roads.get(cell, ()):
                if other not in distance and other not in self.rejected:
                    distance[other] = distance[cell] + 1
                    queue.append(other)
        if self.current not in distance:
            return None
        choices = [cell for cell in paths if cell in distance and distance[cell] < distance[self.current]]
        if to_boss:
            # 尚未打过首场普通战时，避免 4 人 35 级裸打首领（易拖长或翻车），先打沿路可达普通战补齐 5 人。
            direct = paths.keys() & goals
            if direct:
                if need_fight:
                    regulars = [c for c in choices if self.landing_kind(c) == "regular_encounter_node"]
                    if regulars:
                        return min(regulars, key=lambda c: (distance[c], len(paths[c]), c))
                return min(direct, key=lambda c: (len(paths[c]), c))
            if need_fight:
                return min(
                    choices,
                    key=lambda c: (self.landing_kind(c) != "regular_encounter_node", distance[c], len(paths[c]), c),
                    default=None,
                )
            return min(
                choices,
                key=lambda c: (self._stop_cost(c) >= 2, distance[c], self._stop_cost(c), len(paths[c]), c),
                default=None,
            )
        return min(choices, key=lambda c: (distance[c], c in self.visited, c), default=None)

    def _stop_cost(self, cell):
        return {"cleared_node": 0, "respite_node": 1, "event_node": 1, "elite_node": 3}.get(self.landing_kind(cell), 2)

    def choose(self, view: MapView, *, need_fight=False) -> Point | None:
        self.observe(view)
        self.path = ()
        paths = self._reachable(view)
        if not paths:
            return None
        self.surveyed.add(self.current)
        fresh = self.kinds.keys() - self.visited - self.rejected
        bosses = {cell for cell in fresh if self.kinds[cell] == "boss_node"}

        def boss_distance(cell):
            x, y = cell
            if bosses:
                return min(abs(x - a) + abs(y - b) for a, b in bosses)
            if view.boss_direction:
                dx, dy = view.boss_direction
                return -max(0, (x - self.current[0]) * dx + (y - self.current[1]) * dy)
            return 0

        target = self._towards(paths, bosses, to_boss=True, need_fight=need_fight) if bosses else None
        if target is None:
            # 首战未打时优先朝首领方向打 1 场普通战补第 5 人；首战后优先走休整/事件跳过剩余道中战。
            def rank(cell):
                x, y = cell
                backtrack = sum(c in self.visited or c in self.passed for c in paths[cell][1:-1])
                dist = boss_distance(cell)
                forward = (
                    dist < (boss_distance(self.current) if bosses else 0)
                    if (bosses or view.boss_direction)
                    else True
                )
                kind = self.landing_kind(cell)
                if need_fight:
                    prefer = forward and kind == "regular_encounter_node"
                else:
                    prefer = forward and (
                        kind in ("cleared_node", "respite_node")
                        or (kind == "event_node" and (view.remaining_rolls is None or view.remaining_rolls > 0))
                    )
                return (
                    backtrack,
                    kind == "elite_node",
                    not prefer,
                    dist,
                    -len(paths[cell]),
                    self._stop_cost(cell),
                    -(x * x + y * y),
                    cell,
                )

            unexplored = fresh - self.passed
            target = min(paths.keys() & unexplored, key=rank, default=None)
            if target is None:
                target = self._towards(paths, unexplored) or self._towards(paths, fresh)
            if target is None:
                target = self._towards(paths, self.visited - self.surveyed)
        if target is not None:
            self.path = paths[target]
        return target

    def _direct_boss_distance(self) -> int | None:
        """当前格沿已知道路到未通关首领的最短步数（仅算 1~3 步内）。"""
        fresh_bosses = {
            cell for cell in self.kinds.keys() - self.visited - self.rejected if self.kinds[cell] == "boss_node"
        }
        if not fresh_bosses:
            return None
        dist = {self.current: 0}
        queue = deque([self.current])
        while queue:
            cell = queue.popleft()
            d = dist[cell]
            if d >= 3:
                continue
            for other in self.roads.get(cell, ()):
                if other in dist or other in self.rejected:
                    continue
                if other in fresh_bosses:
                    return d + 1
                dist[other] = d + 1
                queue.append(other)
        return None

    def should_reroll(self, view: MapView, target: Point, *, need_fight=False) -> str | None:
        """利用免费剩余投掷次数直达首领或跳过低点数道中战，不触发图式畸变。"""
        if view.roll is None or view.remaining_rolls is None or view.remaining_rolls <= 0:
            return None
        kind = self.landing_kind(target)
        if kind in ("boss_node", "cleared_node"):
            return None
        if not need_fight:
            boss_dist = self._direct_boss_distance()
            if boss_dist == 2 and view.roll == 1 and view.remaining_rolls >= 1:
                return "重投直达首领"
            if boss_dist == 3 and view.roll < 3 and view.remaining_rolls >= 2:
                return "重投直达首领"
        if kind in ("respite_node", "event_node"):
            return None
        if kind == "elite_node":
            return "重投避开精英战"
        if kind == "regular_encounter_node" and view.roll == 1 and view.remaining_rolls >= 2:
            has_forward = any(other not in self.visited for other in self.roads.get(target, ()) if other != self.current)
            node = view.nodes.get(target)
            near_edge = node is not None and (
                node.point[0] - MAP_AREA[0] < view.spacing
                or MAP_AREA[2] - node.point[0] < view.spacing
                or node.point[1] - MAP_AREA[1] < view.spacing
                or MAP_AREA[3] - node.point[1] < view.spacing
            )
            if has_forward or near_edge:
                return "重投跳过低点数"
        return None
