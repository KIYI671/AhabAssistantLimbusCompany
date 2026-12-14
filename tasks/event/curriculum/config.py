"""切磋啄春特训：坐标常量、资源加载与 30 天课表配置。"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

try:
    import yaml as _yaml
except Exception:  # pragma: no cover
    _yaml = None

# 基准分辨率（运行时按实际截图尺寸线性缩放）
BASE_WIDTH = 1920
BASE_HEIGHT = 1080

# 天数识别区域
DAY_ROI = (205, 95, 365, 145)
EXAM_DAY_ROI = (1460, 110, 1830, 230)
DAY_REGEX = r"第\s*(\d+)\s*天"

# 右上三个课程槽位（点击中心与课程名文字区）
NUM_SLOTS = 3
SLOT_CENTERS = {1: (1379, 345), 2: (1539, 345), 3: (1697, 345)}
SLOT_TEXT_ROIS = {
    1: (1300, 285, 1460, 425),
    2: (1460, 285, 1620, 425),
    3: (1620, 285, 1780, 425),
}
# 三槽并集文字区（y 下限 380 避开下方属性行）
SLOT_TEXT_UNION_ROI = (1300, 285, 1780, 380)
SLOT_TEXT_X_EDGES = ((1300, 1460), (1460, 1620), (1620, 1780))
EMPTY_SLOT_TEXT = "为此时间段选择一门课程"

# 按钮与界面判定区域
COURSE_START_CENTER = (1682, 1000)
EXAM_CHECK_CENTER = (1695, 997)
SELECT_BUTTON_UNION_ROI = (1380, 952, 1875, 1060)
TEXT_COURSE_START = "课程开始"
TEXT_EXAM_CHECK = "中期检查"

DIALOGUE_CENTER = (960, 860)
SPEED_CENTER = (1776, 83)
SPEED_MAX_ROI = (1685, 35, 1875, 125)
CLASS_LABEL_ROI = (740, 40, 930, 130)

NOTICE_CONFIRM_ROI = (820, 715, 1110, 825)
NOTICE_CONFIRM_CENTER = (957, 770)

ALREADY_DONE_ROI = (550, 430, 1400, 590)
EVENT_CLEAR_ROI = (1410, 140, 1770, 235)

# 剧情跳过区域与固定三步点击坐标（菜单 ☰ -> 快进 ►► -> 确认 ✔）
STORY_TOPRIGHT_ROI = (1240, 20, 1900, 130)
STORY_SKIP_ROI = (1265, 25, 1365, 125)
STORY_CONFIRM_ROI = (940, 690, 1320, 800)
STORY_MENU_CLICK = (1785, 73)
STORY_SKIP_ARROW_CLICK = (1314, 73)
STORY_CONFIRM_CLICK = (1132, 741)

# 战斗判定区域（右上绿色齿轮第一级 + 底部锣）
BATTLE_GEAR_ROI = (1806, 20, 1900, 100)
BATTLE_GEAR_GREEN_MIN = 0.05
BATTLE_GEAR_GREEN_BIAS_B = 40
BATTLE_GEAR_GREEN_BIAS_R = -5
BATTLE_GEAR_HOLD_SECONDS = 4.0
BATTLE_GONG_ROI = (480, 820, 1560, 1055)

# 老师卡 6x2 固定网格
GRID_ROWS_Y = (875, 985)
GRID_COLS_X = (145, 322, 500, 677, 854, 1030)
ROW1_NAMES = ("李箱", "堂吉诃德", "格里高尔", "默尔索", "良秀", "希斯克利夫")
ROW2_NAMES = ("浮士德", "以实玛利", "鸿璐", "奥提斯", "罗佳", "醉手夜客")

TEACHER_POINTS: dict[str, tuple[int, int]] = {
    **{name: (GRID_COLS_X[i], GRID_ROWS_Y[0]) for i, name in enumerate(ROW1_NAMES)},
    **{name: (GRID_COLS_X[i], GRID_ROWS_Y[1]) for i, name in enumerate(ROW2_NAMES)},
}

# 课程名关键字内置兜底（优先从 assets/curriculum/course_names.yaml 加载）
FALLBACK_COURSE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "李箱": ("对通过镜子所见的自我与世界的形而上学探究", "形而上学探究"),
    "堂吉诃德": ("热情与梦想", "收尾人武勇传"),
    "格里高尔": ("我的战争故事", "战争故事"),
    "默尔索": ("封锁判断",),
    "良秀": ("看护孩子的方法", "看·孩·法"),
    "希斯克利夫": ("打架靠啥", "气势咯"),
    "浮士德": ("都市工程学",),
    "以实玛利": ("对未知的探险与克服", "江湖游记"),
    "鸿璐": ("鸿园生存指南", "鸿园"),
    "奥提斯": ("情报获取法", "如何压迫你的敌人"),
    "罗佳": ("关于扑克脸的一切", "扑克脸"),
    "醉手夜客": ("醉手野话",),
}


def teacher_point(name: str) -> tuple[int, int] | None:
    """返回老师卡在基准 1080p 下的点击中心，未知老师返回 None。"""
    return TEACHER_POINTS.get(name)


def scale_point(point: tuple[float, float], frame_size: tuple[int, int]) -> tuple[int, int]:
    """将 1920x1080 基准坐标按实际帧宽高缩放。"""
    w, h = frame_size
    return round(point[0] * w / BASE_WIDTH), round(point[1] * h / BASE_HEIGHT)


def scale_roi(
    roi: tuple[float, float, float, float], frame_size: tuple[int, int]
) -> tuple[int, int, int, int]:
    """将 1920x1080 基准 ROI 按实际帧宽高缩放。"""
    w, h = frame_size
    sx, sy = w / BASE_WIDTH, h / BASE_HEIGHT
    x1, y1, x2, y2 = roi
    return round(x1 * sx), round(y1 * sy), round(x2 * sx), round(y2 * sy)


# ---------------------------------------------------------------------------
# 资源路径与模板缓存
# ---------------------------------------------------------------------------
def resolve_assets_dir() -> Path:
    """定位 assets 目录，兼容 PyInstaller 打包（exe 同级 assets）与源码运行。"""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "assets")
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "assets")
    candidates.append(Path(__file__).resolve().parents[3] / "assets")
    candidates.append(Path.cwd() / "assets")
    for cand in candidates:
        if cand.exists():
            return cand
    return candidates[0]


def curriculum_dir() -> Path:
    """返回 assets/curriculum 目录路径。"""
    return resolve_assets_dir() / "curriculum"


_tpl_cache: dict[str, object] = {}
_kw_cache: dict[str, object] = {"loaded": False, "value": None}


def load_template(name: str):
    """按文件名加载 assets/curriculum/<name>.png 为灰度数组（带缓存），缺失返回 None。"""
    if name in _tpl_cache:
        return _tpl_cache[name]
    path = curriculum_dir() / (name if name.endswith(".png") else f"{name}.png")
    value = None
    if path.exists():
        try:
            import numpy as np
            from PIL import Image

            with Image.open(path) as img:
                value = np.array(img.convert("L"))
        except Exception:
            value = None
    _tpl_cache[name] = value
    return value


def clear_caches() -> None:
    """清空模板与课程名字典缓存。"""
    _tpl_cache.clear()
    _kw_cache["loaded"] = False
    _kw_cache["value"] = None


def norm_text(text: str) -> str:
    """去除空白和常见标点，便于关键字包含匹配。"""
    skip = "·:：!！?？-—_、,，.。'\"“”‘’()（）[]【】"
    return "".join(ch for ch in str(text) if not ch.isspace() and ch not in skip)


def load_course_keywords() -> dict[str, tuple[str, ...]]:
    """读取老师名到课程名关键字的映射（优先读 course_names.yaml，失败用内置兜底）。"""
    if _kw_cache["loaded"]:
        return _kw_cache["value"]  # type: ignore[return-value]
    result: dict[str, tuple[str, ...]] | None = None
    path = curriculum_dir() / "course_names.yaml"
    if _yaml is not None and path.exists():
        try:
            data = _yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            teachers = data.get("teachers") or {}
            built = {
                str(name): tuple(norm_text(k) for k in (kws or []) if str(k).strip())
                for name, kws in teachers.items()
            }
            built = {k: v for k, v in built.items() if v}
            if built:
                result = built
        except Exception:
            result = None
    if result is None:
        result = {
            name: tuple(norm_text(k) for k in kws) for name, kws in FALLBACK_COURSE_KEYWORDS.items()
        }
    _kw_cache["loaded"] = True
    _kw_cache["value"] = result
    return result


# ---------------------------------------------------------------------------
# 30 天课表配置
# ---------------------------------------------------------------------------
@dataclass
class DayPlan:
    day: int
    type: str  # "courses" | "exam"
    courses: list[str] | None = None
    note: str | None = None
    preset: list[int] | None = None  # 游戏自动预填的槽位（1 起）


@dataclass
class CurriculumPlan:
    event: str = ""
    days: dict[int, DayPlan] = field(default_factory=dict)

    def get(self, day: int) -> DayPlan | None:
        return self.days.get(day)

    def is_exam(self, day: int) -> bool:
        dp = self.days.get(day)
        return bool(dp and dp.type == "exam")

    def expected(self, day: int) -> list[str] | None:
        dp = self.days.get(day)
        if not dp or dp.type != "courses" or not dp.courses:
            return None
        return list(dp.courses[:NUM_SLOTS])

    def preset_slots(self, day: int) -> list[int]:
        dp = self.days.get(day)
        return list(dp.preset or []) if dp else []

    def manual_slots(self, day: int) -> list[tuple[int, str]]:
        """返回需要手动点选的 (槽号1起, 老师名)，跳过游戏自动预填的槽位。"""
        expected = self.expected(day)
        if not expected:
            return []
        preset = set(self.preset_slots(day))
        return [(i + 1, name) for i, name in enumerate(expected) if (i + 1) not in preset]

    def sorted_days(self) -> list[int]:
        return sorted(self.days)

    @classmethod
    def load(cls, path: str | Path | None = None) -> CurriculumPlan:
        resolved = Path(path) if path is not None else (curriculum_dir() / "curriculum_plan.yaml")
        if not resolved.exists():
            raise FileNotFoundError(f"未找到选课计划文件: {resolved}")
        text = resolved.read_text(encoding="utf-8")
        if _yaml is not None:
            return cls._from_mapping(_yaml.safe_load(text) or {})
        return cls._from_text(text)

    @classmethod
    def _from_mapping(cls, data: dict) -> CurriculumPlan:
        plan = cls(event=str(data.get("event", "")))
        for key, value in (data.get("days") or {}).items():
            day = int(key)
            val = value or {}
            plan.days[day] = DayPlan(
                day=day,
                type=str(val.get("type", "courses")),
                courses=list(val["courses"]) if val.get("courses") else None,
                note=val.get("note"),
                preset=[int(v) for v in val["preset"]] if val.get("preset") else None,
            )
        return plan

    _LINE_RE = re.compile(r"^\s*(\d+)\s*:\s*\{(.*)\}\s*$")
    _TYPE_RE = re.compile(r"type\s*:\s*([A-Za-z_]+)")
    _COURSES_RE = re.compile(r"courses\s*:\s*\[([^\]]*)\]")
    _PRESET_RE = re.compile(r"preset\s*:\s*\[([^\]]*)\]")
    _NOTE_RE = re.compile(r'note\s*:\s*"([^"]*)"')

    @classmethod
    def _from_text(cls, text: str) -> CurriculumPlan:
        plan = cls()
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].rstrip()
            if not line:
                continue
            if not plan.event and line.strip().startswith("event:"):
                plan.event = line.split(":", 1)[1].strip().strip("'\"")
                continue
            m = cls._LINE_RE.match(line)
            if not m:
                continue
            day, body = int(m.group(1)), m.group(2)
            tm = cls._TYPE_RE.search(body)
            cm = cls._COURSES_RE.search(body)
            pm = cls._PRESET_RE.search(body)
            nm = cls._NOTE_RE.search(body)
            plan.days[day] = DayPlan(
                day=day,
                type=tm.group(1) if tm else "courses",
                courses=[c.strip().strip("'\"") for c in cm.group(1).split(",") if c.strip()] if cm else None,
                note=nm.group(1) if nm else None,
                preset=[int(v) for v in pm.group(1).split(",") if v.strip()] if pm else None,
            )
        return plan
