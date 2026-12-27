"""切磋啄春特训：基于 AALC 原生能力的无头视觉识别。"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from module.automation import auto
from module.config import cfg
from module.logger import log
from utils.image_utils import ImageUtils
from utils.path_manager import path_manager

BASE_WIDTH = 2560
BASE_HEIGHT = 1440

DAY_ROI = (273, 127, 553, 200)
EXAM_DAY_ROI = (1947, 147, 2440, 307)
SLOT_TEXT_ROIS = {
    1: (1733, 380, 1947, 567),
    2: (1947, 380, 2160, 567),
    3: (2160, 380, 2373, 567),
}
SLOT_TEXT_UNION_ROI = (1733, 380, 2373, 507)
SLOT_TEXT_X_EDGES = ((1733, 1947), (1947, 2160), (2160, 2373))
SELECT_BUTTON_UNION_ROI = (1840, 1269, 2500, 1413)
SPEED_MAX_ROI = (2247, 47, 2500, 167)
CLASS_LABEL_ROI = (987, 53, 1240, 173)
NOTICE_CONFIRM_ROI = (1093, 953, 1480, 1100)
ALREADY_DONE_ROI = (733, 573, 1867, 787)
EVENT_CLEAR_ROI = (1760, 187, 2360, 327)
STORY_TOPRIGHT_ROI = (1653, 27, 2533, 173)
STORY_SKIP_ROI = (1687, 33, 1820, 167)
STORY_CONFIRM_ROI = (1253, 920, 1760, 1067)
BATTLE_GEAR_ROI = (2408, 27, 2533, 133)
BATTLE_GONG_ROI = (640, 1093, 2080, 1407)

SPEED_MAX_THRESHOLD = 0.75
SPEED_MAX_CONFIRM_THRESHOLD = 0.90
CLASS_DAY_LABEL_THRESHOLD = 0.70
NOTICE_CONFIRM_THRESHOLD = 0.85
ALREADY_DONE_THRESHOLD = 0.85
EVENT_CLEAR_THRESHOLD = 0.85
STORY_MENU_THRESHOLD = 0.75
STORY_CONFIRM_THRESHOLD = 0.75
STORY_EXPANDED_THRESHOLD = 0.75
BATTLE_GONG_THRESHOLD = 0.70
BATTLE_GEAR_GREEN_MIN = 0.05
BATTLE_GEAR_HOLD_SECONDS = 4.0

COURSE_NAMES_BY_LANG: dict[str, dict[str, tuple[str, ...]]] = {
    "zh_cn": {
        "李箱": ("对通过镜子所见的自我与世界的形而上学探究", "形而上学探究"),
        "堂吉诃德": ("热情与梦想!-收尾人武勇传", "热情与梦想", "收尾人武勇传"),
        "格里高尔": ("我的战争故事", "战争故事"),
        "默尔索": ("封锁判断",),
        "良秀": ("看·孩·法:看护孩子的方法", "看护孩子的方法", "看·孩·法"),
        "希斯克利夫": ("打架靠啥?气势咯", "打架靠啥", "气势咯"),
        "浮士德": ("都市工程学理解与实践", "都市工程学"),
        "以实玛利": ("对未知的探险与克服 - 江湖游记", "对未知的探险与克服", "江湖游记"),
        "鸿璐": ("鸿园生存指南", "鸿园"),
        "奥提斯": ("情报获取法 - 如何压迫你的敌人", "情报获取法", "如何压迫你的敌人"),
        "罗佳": ("关于扑克脸的一切", "扑克脸"),
        "醉手夜客": ("醉手野话",),
    },
    "en": {
        "李箱": (
            "Metaphysical Approach to Ego and the Reflected World",
            "Metaphysical Approach",
            "Reflected World",
            "Metaphysical",
            "Reflected",
        ),
        "堂吉诃德": (
            "Be Passionate & Dream on! - Fixer tales",
            "Be Passionate",
            "Dream on",
            "Fixer tales",
            "Passionate",
            "Fixer",
        ),
        "格里高尔": ("My War Tales", "War Tales"),
        "默尔索": ("Judgement Containment", "Judgment Containment", "Containment", "Judgement", "Judgment"),
        "良秀": ("T.C.O.C. : Taking Care Of Children", "Taking Care Of Children", "Taking Care", "Children", "T.C.O.C"),
        "希斯克利夫": ("Fightin's All About Morale", "All About Morale", "Fightins", "Fightin", "Morale"),
        "浮士德": ("Understanding of City Engineering and its Practices", "City Engineering", "Engineering"),
        "以实玛利": (
            "Exploring and Overcoming the Unknown: Jianghu Journeys",
            "Overcoming the Unknown",
            "Jianghu Journeys",
            "Unknown",
            "Jianghu",
            "Journeys",
        ),
        "鸿璐": ("Surviving Hongyuan", "Hongyuan"),
        "奥提斯": (
            "Intelligence Acquisition - Corner Your Enemy",
            "Intelligence Acquisition",
            "Corner Your Enemy",
            "Intelligence",
            "Acquisition",
            "Enemy",
        ),
        "罗佳": ("All About the Poker Face", "Poker Face", "Poker"),
        "醉手夜客": ("Rambling Tales from the Drunken Palm", "Drunken Palm", "Rambling Tales", "Drunken", "Rambling"),
    },
}

EMPTY_SLOT_TEXTS_BY_LANG: dict[str, tuple[str, ...]] = {
    "zh_cn": ("为此时间段选择一门课程", "为此时间段", "选择一门课程"),
    "en": ("Select",),
}

_SUPPORTED_LANGS = ("zh_cn", "en")
DAY_REGEX_BY_LANG: dict[str, str] = {"zh_cn": r"第\s*(\d+)\s*天", "en": r"\bday\s*(\d+)\b"}
_STORY_CORE_RATIO = 0.62
_STORY_EXPANDED_MIN_STD = 6.0


@dataclass
class SlotReading:
    index: int
    teacher: str | None
    status: str


def scale_point(point: tuple[float, float], frame_size: tuple[int, int]) -> tuple[int, int]:
    """将 2560x1440 基准坐标按实际帧尺寸缩放。"""
    w, h = frame_size
    return round(point[0] * w / BASE_WIDTH), round(point[1] * h / BASE_HEIGHT)


def scale_roi(roi: tuple[int, int, int, int], frame_size: tuple[int, int]) -> tuple[int, int, int, int]:
    """将 2560x1440 基准 ROI 按实际帧尺寸缩放。"""
    w, h = frame_size
    sx, sy = w / BASE_WIDTH, h / BASE_HEIGHT
    x1, y1, x2, y2 = roi
    return round(x1 * sx), round(y1 * sy), round(x2 * sx), round(y2 * sy)


def norm_text(text: str) -> str:
    """去除空白与标点，便于关键字包含匹配。"""
    return "".join(ch for ch in str(text) if ch.isalnum()).casefold()


def _candidate_languages(lang: str | None) -> tuple[str, ...]:
    if lang in _SUPPORTED_LANGS:
        return (lang,)
    if lang is None:
        current = getattr(path_manager, "current_language", None)
        return (current,) if current in _SUPPORTED_LANGS else _SUPPORTED_LANGS
    return ()


def is_empty_slot_text(text: str, lang: str | None = None) -> bool:
    """判断文字是否为空槽提示；未知语言时先中后英。"""
    norm = norm_text(text)
    if not norm:
        return False
    for candidate in _candidate_languages(lang):
        normalized = [t for t in (norm_text(s) for s in EMPTY_SLOT_TEXTS_BY_LANG.get(candidate, ())) if t]
        if not normalized:
            continue
        min_reverse_len = 3 if candidate == "zh_cn" else 6
        if any(c in norm for c in normalized) or (len(norm) >= min_reverse_len and norm in normalized[0]):
            return True
    return False


def teacher_from_text(text: str, lang: str | None = None) -> str | None:
    """根据课程名文字反查老师名，按最长关键字优先。"""
    norm = norm_text(text)
    if not norm:
        return None
    for candidate in _candidate_languages(lang):
        best: tuple[int, str] | None = None
        for teacher, keywords in COURSE_NAMES_BY_LANG.get(candidate, {}).items():
            for keyword in keywords:
                kw = norm_text(keyword)
                if kw and kw in norm and (best is None or len(kw) > best[0]):
                    best = (len(kw), teacher)
        if best is not None:
            return best[1]
    return None


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _has_latin(text: str) -> bool:
    return any("a" <= ch <= "z" for ch in text.casefold())


def _first_integer(texts: Sequence[str]) -> int | None:
    for text in texts:
        if match := re.search(r"(\d+)", str(text)):
            return int(match.group(1))
    return None


def _parse_day_fallback(texts: Sequence[str], joined: str, lang: str, *, exam: bool) -> int | None:
    if lang == "zh_cn":
        if _has_latin(joined) or (exam and "天" not in joined and "夭" not in joined):
            return None
    elif lang == "en":
        if _has_cjk(joined) or (exam and not re.search(r"\bday\b", joined, re.IGNORECASE)):
            return None
    else:
        return None
    return _first_integer(texts)


def parse_day_text(texts: Sequence[str], *, exam: bool = False, lang: str | None = None) -> int | None:
    """解析天数文字；保留中英正则、考试日兜底并避免跨语言误解析。"""
    items = [str(t) for t in (texts or ())]
    if not items or (lang is not None and lang not in _SUPPORTED_LANGS):
        return None
    joined = " ".join(items)
    current = lang if lang in _SUPPORTED_LANGS else getattr(path_manager, "current_language", None)
    if current in _SUPPORTED_LANGS:
        if match := re.search(DAY_REGEX_BY_LANG[current], joined, re.IGNORECASE):
            return int(match.group(1))
        return _parse_day_fallback(items, joined, current, exam=exam)
    for candidate in _SUPPORTED_LANGS:
        if match := re.search(DAY_REGEX_BY_LANG[candidate], joined, re.IGNORECASE):
            return int(match.group(1))
    if exam:
        if ("天" in joined or "夭" in joined) and not _has_latin(joined):
            return _parse_day_fallback(items, joined, "zh_cn", exam=True)
        if re.search(r"\bday\b", joined, re.IGNORECASE) and not _has_cjk(joined):
            return _parse_day_fallback(items, joined, "en", exam=True)
        return None
    return _first_integer(items) if not _has_cjk(joined) and not _has_latin(joined) else None


def _classify_slot(index: int, text: str, lang: str | None = None) -> SlotReading:
    joined = str(text or "").strip()
    if not joined:
        return SlotReading(index, None, "unknown")
    if is_empty_slot_text(joined, lang=lang):
        return SlotReading(index, None, "empty")
    teacher = teacher_from_text(joined, lang=lang)
    return SlotReading(index, teacher, "filled" if teacher else "unknown")


def _unknown_readings() -> list[SlotReading]:
    return [SlotReading(i, None, "unknown") for i in (1, 2, 3)]


def split_union_slot_ocr(
    txts,
    boxes,
    frame_size: tuple[int, int],
    *,
    lang: str | None = None,
) -> list[SlotReading]:
    """将三槽并集 OCR 结果按基准 X 边界分桶，按行、列排序后分类。"""
    if boxes is None or txts is None:
        return _unknown_readings()
    try:
        w, h = int(frame_size[0]), int(frame_size[1])
        if w <= 0 or h <= 0 or len(txts) == 0:
            return _unknown_readings()
        scale_x = w / BASE_WIDTH
        row_band = max(1.0, 14.0 * 4.0 / 3.0 * (h / BASE_HEIGHT))
        x0 = SLOT_TEXT_UNION_ROI[0]
        buckets: dict[int, list[tuple[int, float, str]]] = {1: [], 2: [], 3: []}
        for text, box in zip(txts, boxes):
            pts = np.asarray(box, dtype=np.float64).reshape(-1, 2)
            if pts.size == 0:
                continue
            cx, cy = float(pts[:, 0].mean()), float(pts[:, 1].mean())
            gx = x0 + cx / scale_x
            for idx, (lo, hi) in enumerate(SLOT_TEXT_X_EDGES, start=1):
                if lo <= gx < hi:
                    buckets[idx].append((round(cy / row_band), cx, str(text)))
                    break
        return [
            _classify_slot(
                idx,
                "".join(t for _, _, t in sorted(buckets[idx], key=lambda item: (item[0], item[1]))).strip(),
                lang=lang,
            )
            for idx in (1, 2, 3)
        ]
    except Exception as exc:
        log.debug(f"并集槽位切分失败：{exc}")
        return _unknown_readings()


def _template_target(tpl_name: str) -> str:
    name = tpl_name if tpl_name.endswith(".png") else f"{tpl_name}.png"
    return name if name.startswith("curriculum/") else f"curriculum/{name}"


def _gray_image(frame) -> Image.Image | None:
    if frame is None:
        return None
    if hasattr(frame, "mode") and hasattr(frame, "convert") and hasattr(frame, "size"):
        return frame if frame.mode == "L" else frame.convert("L")
    if isinstance(frame, np.ndarray) and frame.size > 0:
        arr = cv2.cvtColor(frame[:, :, :3], cv2.COLOR_RGB2GRAY) if frame.ndim == 3 else frame
        if arr.ndim == 2:
            return Image.fromarray(arr.astype(np.uint8), mode="L")
    return None


def _stretch_contrast(arr: np.ndarray) -> np.ndarray:
    """2%~98% 分位点拉伸，低动态范围画面原样返回。"""
    p_lo, p_hi = float(np.percentile(arr, 2.0)), float(np.percentile(arr, 98.0))
    if p_hi - p_lo < 4.0:
        return arr
    return np.clip((arr.astype(np.float32) - p_lo) * (255.0 / (p_hi - p_lo)), 0.0, 255.0).astype(np.uint8)


def _sobel_edge(arr: np.ndarray) -> np.ndarray:
    gx = cv2.Sobel(arr, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(arr, cv2.CV_32F, 0, 1, ksize=3)
    return cv2.normalize(cv2.magnitude(gx, gy), None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)


def _green_gear_mask(rgb: np.ndarray) -> np.ndarray:
    r = rgb[:, :, 0].astype(np.int16)
    g = rgb[:, :, 1].astype(np.int16)
    b = rgb[:, :, 2].astype(np.int16)
    return ((g > b + 40) & (g > r - 5)).astype(np.uint8) * 255


def _load_gray_templates(tpl_name: str, frame_height: int) -> list[np.ndarray]:
    target = _template_target(tpl_name)
    win_h = float(getattr(cfg, "set_win_size", None) or BASE_HEIGHT)
    factor = frame_height / win_h if win_h > 0 and abs(win_h - frame_height) > 1e-3 else 1.0
    interp = cv2.INTER_AREA if factor < 1 else cv2.INTER_LINEAR
    templates: list[np.ndarray] = []
    for path in ImageUtils.existing_image_paths(target) or ():
        loaded = ImageUtils.load_from_specific_path(target, path, resize=True)
        if loaded is None or loaded.size == 0:
            continue
        tpl = cv2.resize(loaded, None, fx=factor, fy=factor, interpolation=interp) if factor != 1.0 else loaded
        if tpl.size > 0:
            templates.append(tpl)
    return templates


class CurriculumVision:
    """封装 AALC 原生模板/OCR 能力，并保留两处极简视觉兜底。"""

    def __init__(self, ocr_engine=None):
        self._ocr = ocr_engine

    def _get_ocr(self):
        if self._ocr is None:
            try:
                from module.ocr import ocr as engine

                self._ocr = engine
            except Exception as exc:
                log.debug(f"加载 OCR 引擎失败：{exc}")
        return self._ocr

    @staticmethod
    def _sync_gray_screenshot(frame) -> Image.Image | None:
        gray = _gray_image(frame)
        if gray is not None:
            auto.screenshot = gray
        return gray

    def match(self, frame, tpl_name: str, roi: tuple[int, int, int, int], threshold: float) -> tuple[int, int] | None:
        orig_gray = _gray_image(frame)
        if orig_gray is None or orig_gray.size[0] <= 0 or orig_gray.size[1] <= 0:
            return None
        gray = orig_gray
        w, h = gray.size
        win_h = getattr(cfg, "set_win_size", None)
        if isinstance(win_h, (int, float)) and win_h > 0 and abs(float(win_h) - h) > 1e-3:
            target_h = int(round(float(win_h)))
            target_w = max(1, round(w * target_h / h))
            resample = Image.Resampling.LANCZOS if target_h < h else Image.Resampling.BILINEAR
            gray = orig_gray.resize((target_w, target_h), resample)
            w, h = gray.size
        scaled_roi = scale_roi(roi, (w, h))
        auto.screenshot = gray
        try:
            hit = auto.find_image_element(_template_target(tpl_name), threshold, model="aggressive", my_crop=scaled_roi)
        except Exception as exc:
            log.debug(f"模板匹配失败 {tpl_name}: {exc}")
            return None
        finally:
            auto.screenshot = orig_gray
        if hit is None:
            return None
        fx, fy = float(hit[0]) + scaled_roi[0], float(hit[1]) + scaled_roi[1]
        return round(fx * BASE_WIDTH / w), round(fy * BASE_HEIGHT / h)

    def _match_stretched(
        self, frame, tpl_name: str, roi: tuple[int, int, int, int], threshold: float
    ) -> tuple[int, int] | None:
        gray = _gray_image(frame)
        if gray is None:
            return None
        arr = np.asarray(gray)
        h, w = arr.shape[:2]
        x1, y1, x2, y2 = scale_roi(roi, (w, h))
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
        region = arr[y1:y2, x1:x2]
        if region.size == 0:
            return None
        stretched_roi = _stretch_contrast(region)
        best_score, best_pt = float("-inf"), None
        for tpl in _load_gray_templates(tpl_name, h):
            if tpl.shape[0] > stretched_roi.shape[0] or tpl.shape[1] > stretched_roi.shape[1]:
                continue
            res = np.nan_to_num(cv2.matchTemplate(stretched_roi, _stretch_contrast(tpl), cv2.TM_CCOEFF_NORMED))
            _, score, _, loc = cv2.minMaxLoc(res)
            if float(score) > best_score:
                cx, cy = x1 + int(loc[0]) + tpl.shape[1] // 2, y1 + int(loc[1]) + tpl.shape[0] // 2
                best_score, best_pt = float(score), (round(cx * BASE_WIDTH / w), round(cy * BASE_HEIGHT / h))
        return best_pt if best_pt is not None and best_score >= threshold else None

    def is_story_expanded(self, frame) -> bool:
        gray = _gray_image(frame)
        if gray is None:
            return False
        arr = np.asarray(gray)
        h, w = arr.shape[:2]
        if h < 64 or w < 64:
            return False
        x1, y1, x2, y2 = scale_roi(STORY_SKIP_ROI, (w, h))
        region = arr[max(0, y1) : min(h, y2), max(0, x1) : min(w, x2)]
        if region.size == 0 or float(region.std()) < _STORY_EXPANDED_MIN_STD:
            return False
        region_edge = _sobel_edge(region)
        for tpl in _load_gray_templates("story_skip", h):
            th, tw = tpl.shape[:2]
            kh, kw = max(1, int(th * _STORY_CORE_RATIO)), max(1, int(tw * _STORY_CORE_RATIO))
            core = tpl[(th - kh) // 2 : (th - kh) // 2 + kh, (tw - kw) // 2 : (tw - kw) // 2 + kw]
            tpl_edge = _sobel_edge(core)
            if region_edge.shape[0] < tpl_edge.shape[0] or region_edge.shape[1] < tpl_edge.shape[1]:
                continue
            res = np.nan_to_num(cv2.matchTemplate(region_edge, tpl_edge, cv2.TM_CCOEFF_NORMED))
            if float(cv2.minMaxLoc(res)[1]) >= STORY_EXPANDED_THRESHOLD:
                return True
        return False

    def confirm_hit(self, frame) -> tuple[int, int] | None:
        return self.match(frame, "story_confirm", STORY_CONFIRM_ROI, STORY_CONFIRM_THRESHOLD)

    def story_hit(self, frame) -> tuple[str, tuple[int, int]] | None:
        if confirm := self.confirm_hit(frame):
            return ("confirm", confirm)
        if menu := self._match_stretched(frame, "story_menu", STORY_TOPRIGHT_ROI, STORY_MENU_THRESHOLD):
            return ("menu", menu)
        return None

    def notice_hit(self, frame) -> tuple[int, int] | None:
        return self.match(frame, "notice_confirm", NOTICE_CONFIRM_ROI, NOTICE_CONFIRM_THRESHOLD)

    def is_already_done(self, frame) -> bool:
        return self.match(frame, "event_overwrite_prompt", ALREADY_DONE_ROI, ALREADY_DONE_THRESHOLD) is not None

    def is_event_clear(self, frame) -> bool:
        return self.match(frame, "event_clear", EVENT_CLEAR_ROI, EVENT_CLEAR_THRESHOLD) is not None

    def gear_green_ratio(self, frame) -> float | None:
        if frame is None:
            return None
        try:
            if isinstance(frame, Image.Image):
                if frame.mode == "L":
                    return None
                rgb = np.asarray(frame if frame.mode == "RGB" else frame.convert("RGB"))
            elif isinstance(frame, np.ndarray) and frame.ndim == 3 and frame.shape[2] >= 3:
                rgb = frame[:, :, :3]
            else:
                return None
            h, w = rgb.shape[:2]
            x1, y1, x2, y2 = scale_roi(BATTLE_GEAR_ROI, (w, h))
            roi_area = (x2 - x1) * (y2 - y1)
            if roi_area <= 0:
                return None
            regions = ImageUtils.match_color_regions(rgb, _green_gear_mask, roi=BATTLE_GEAR_ROI, min_area=20, min_dist=1)
            if regions is None:
                return None
            return sum(float(r[2]) for r in regions) / float(roi_area)
        except Exception as exc:
            log.debug(f"齿轮绿色占比计算失败：{exc}")
            return None

    def is_battle(self, frame) -> bool:
        if frame is None:
            return False
        ratio = self.gear_green_ratio(frame)
        if ratio is not None and ratio >= BATTLE_GEAR_GREEN_MIN:
            return True
        return self.match(frame, "gong", BATTLE_GONG_ROI, BATTLE_GONG_THRESHOLD) is not None

    def is_class(self, frame) -> bool:
        return bool(
            self.match(frame, "speed_max_btn", SPEED_MAX_ROI, SPEED_MAX_THRESHOLD)
            or self.match(frame, "class_day_label", CLASS_LABEL_ROI, CLASS_DAY_LABEL_THRESHOLD)
        )

    def _find_language_text(self, frame, zh_text: str, en_text: str, roi) -> bool:
        gray = self._sync_gray_screenshot(frame)
        if gray is None or gray.size[0] <= 0 or gray.size[1] <= 0:
            return False
        try:
            return bool(auto.find_language_text(zh_text, en_text, my_crop=scale_roi(roi, gray.size)))
        except Exception as exc:
            log.debug(f"语言文本识别失败 {zh_text}/{en_text}: {exc}")
            return False

    def is_schedule(self, frame) -> bool:
        return self._find_language_text(frame, "课程开始", "Class", SELECT_BUTTON_UNION_ROI)

    def is_exam_prep(self, frame) -> bool:
        if frame is None:
            return False
        if self._find_language_text(frame, "中期检查", "Midterm", SELECT_BUTTON_UNION_ROI):
            return True
        if self.is_schedule(frame):
            return False
        return parse_day_text(self._ocr_texts(frame, EXAM_DAY_ROI), exam=True) is not None

    def is_next_stage(self, frame) -> bool:
        if frame is None:
            return False
        return bool(
            self.story_hit(frame) is not None
            or self.notice_hit(frame) is not None
            or self.is_schedule(frame)
            or self.is_exam_prep(frame)
        )

    def class_transition(self, frame) -> bool:
        if frame is None:
            return True
        return bool(self.is_battle(frame) or self.notice_hit(frame) is not None or not self.is_class(frame))

    def detect_stage(self, frame) -> str:
        if frame is None:
            return "UNKNOWN"
        try:
            in_class = self.is_class(frame)
            if not in_class and self.story_hit(frame) is not None:
                return "STORY"
            if self.notice_hit(frame) is not None:
                return "NOTICE"
            if self.is_battle(frame):
                return "BATTLE"
            if in_class:
                return "CLASS"
            if self.is_schedule(frame):
                return "SELECT"
            if self.is_exam_prep(frame):
                return "EXAM_PREP"
            return "UNKNOWN"
        except Exception:
            return "UNKNOWN"

    def _ocr_texts(self, frame, roi) -> tuple[str, ...]:
        engine, gray = self._get_ocr(), _gray_image(frame)
        if engine is None or gray is None or gray.size[0] <= 0 or gray.size[1] <= 0:
            return ()
        try:
            crop = gray.crop(scale_roi(roi, gray.size))
            if crop.size[0] <= 0 or crop.size[1] <= 0:
                return ()
            res = engine.run(crop)
            txts = getattr(res, "txts", None) if res is not None else None
            return tuple(str(t) for t in txts) if txts is not None else ()
        except Exception as exc:
            log.debug(f"OCR 失败 ROI={roi}: {exc}")
            return ()

    def read_day(self, frame, *, exam_first: bool = False) -> int | None:
        if frame is None:
            return None
        order = ((EXAM_DAY_ROI, True), (DAY_ROI, False)) if exam_first else ((DAY_ROI, False), (EXAM_DAY_ROI, True))
        for roi, exam in order:
            if (day := parse_day_text(self._ocr_texts(frame, roi), exam=exam)) is not None:
                return day
        return None

    def read_slots(self, frame) -> list[SlotReading]:
        engine, gray = self._get_ocr(), _gray_image(frame)
        if engine is None or gray is None or gray.size[0] <= 0 or gray.size[1] <= 0:
            return _unknown_readings()
        try:
            union = gray.crop(scale_roi(SLOT_TEXT_UNION_ROI, gray.size))
            if union.size[0] <= 0 or union.size[1] <= 0:
                return [self.read_slot(frame, i) for i in (1, 2, 3)]
            res = engine.run(union)
            txts = getattr(res, "txts", None) if res is not None else None
            boxes = getattr(res, "boxes", None) if res is not None else None
            if txts is None or len(txts) == 0 or boxes is None:
                return [self.read_slot(frame, i) for i in (1, 2, 3)]
            return split_union_slot_ocr(txts, boxes, gray.size)
        except Exception as exc:
            log.debug(f"并集读槽失败，回退逐槽 OCR：{exc}")
            return [self.read_slot(frame, i) for i in (1, 2, 3)]

    def read_slot(self, frame, slot_idx: int) -> SlotReading:
        if slot_idx not in SLOT_TEXT_ROIS:
            return SlotReading(slot_idx, None, "unknown")
        txts = self._ocr_texts(frame, SLOT_TEXT_ROIS[slot_idx])
        return _classify_slot(slot_idx, " ".join(txts)) if txts else SlotReading(slot_idx, None, "unknown")
