"""切磋啄春特训：画面封装、模板匹配、OCR 与阶段识别。"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from . import config as C
from .input_ctrl import log_msg

# 剧情与识别阈值
STORY_EXPANDED_THRESHOLD = 0.75
STORY_EXPANDED_MIN_STD = 6.0
STORY_TOOLBAR_CORE_RATIO = 0.62
STORY_CONFIRM_THRESHOLD = 0.75
STRETCH_LO = 2.0
STRETCH_HI = 98.0


@dataclass
class SlotReading:
    index: int  # 1/2/3
    teacher: str | None
    status: str  # "empty" | "filled" | "unknown"


class ScreenView:
    """一帧截图的轻量包装：灰度直接持有，彩色按需从 PIL Image 裁剪小块转换。"""

    def __init__(self, gray, size: tuple[int, int], color=None, pil_image=None):
        self.gray = gray
        self._color = color
        self._pil_image = pil_image
        self.size = size

    @property
    def color(self):
        if self._color is None and self._pil_image is not None:
            import numpy as np

            self._color = np.array(self._pil_image)
        return self._color

    @color.setter
    def color(self, value) -> None:
        self._color = value

    def _crop_arr(self, arr, roi):
        if arr is None:
            return None
        x1, y1, x2, y2 = C.scale_roi(roi, self.size)
        h, w = arr.shape[0], arr.shape[1]
        x1, y1 = max(0, min(w, x1)), max(0, min(h, y1))
        x2, y2 = max(0, min(w, x2)), max(0, min(h, y2))
        if x2 <= x1 or y2 <= y1:
            return None
        return arr[y1:y2, x1:x2]

    def crop_gray(self, roi):
        return self._crop_arr(self.gray, roi)

    def crop_color(self, roi):
        if self._color is not None:
            return self._crop_arr(self._color, roi)
        if self._pil_image is None:
            return None
        x1, y1, x2, y2 = C.scale_roi(roi, self.size)
        w, h = int(self._pil_image.size[0]), int(self._pil_image.size[1])
        x1, y1 = max(0, min(w, x1)), max(0, min(h, y1))
        x2, y2 = max(0, min(w, x2)), max(0, min(h, y2))
        if x2 <= x1 or y2 <= y1:
            return None
        import numpy as np

        return np.array(self._pil_image.crop((x1, y1, x2, y2)))


def stretch_contrast(arr, lo: float = STRETCH_LO, hi: float = STRETCH_HI):
    """按分位点拉伸对比度到 0..255，抵消界面压暗。"""
    import numpy as np

    p_lo, p_hi = float(np.percentile(arr, lo)), float(np.percentile(arr, hi))
    if p_hi - p_lo < 4.0:
        return arr
    out = (arr.astype(np.float32) - p_lo) * (255.0 / (p_hi - p_lo))
    return np.clip(out, 0, 255).astype(np.uint8)


def _core(arr, keep: float = STORY_TOOLBAR_CORE_RATIO):
    h, w = arr.shape[:2]
    kh, kw = max(1, int(h * keep)), max(1, int(w * keep))
    y0, x0 = (h - kh) // 2, (w - kw) // 2
    return arr[y0 : y0 + kh, x0 : x0 + kw]


def _sobel_mag(arr):
    import cv2

    gx = cv2.Sobel(arr, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(arr, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    return cv2.normalize(mag, None, 0, 255, cv2.NORM_MINMAX).astype("uint8")


def teacher_from_text(text: str) -> str | None:
    """根据课程名文字反查老师名（最长关键字优先）。"""
    norm = C.norm_text(text)
    if not norm:
        return None
    best: tuple[int, str] | None = None
    for teacher, keywords in C.load_course_keywords().items():
        for kw in keywords:
            if kw and kw in norm and (best is None or len(kw) > best[0]):
                best = (len(kw), teacher)
    return best[1] if best else None


def is_empty_slot_text(text: str) -> bool:
    """判断文字是否为空槽提示。"""
    norm = C.norm_text(text)
    if not norm:
        return False
    empty = C.norm_text(C.EMPTY_SLOT_TEXT)
    return norm in empty or empty in norm or "为此时间段" in norm or "选择一门课程" in norm


def _parse_day(texts, *, exam: bool = False) -> int | None:
    joined = " ".join(str(t) for t in texts)
    m = re.search(C.DAY_REGEX, joined)
    if m:
        return int(m.group(1))
    for text in texts:
        s = str(text)
        if exam and ("天" not in s and "夭" not in s):
            continue
        m = re.search(r"(\d+)", s)
        if m:
            return int(m.group(1))
    return None


class Vision:
    """集中管理画面识别：模板缩放缓存、帧内并集 OCR 缓存与阶段判定。"""

    def __init__(self, ocr_engine=None):
        self._ocr = ocr_engine
        self._tpl_cache: dict[tuple[int, int, str], tuple[object, object]] = {}
        self._union_ocr_cache: dict[str, object] = {"view": None, "txts": ()}

    def ocr_engine(self):
        if self._ocr is None:
            try:
                from module.ocr import ocr as engine

                self._ocr = engine
            except Exception:
                return None
        return self._ocr

    # -- 模板缩放缓存 ---------------------------------------------------
    def _scaled_tpl(self, tpl, frame_h: int):
        key = (id(tpl), frame_h, "raw")
        hit = self._tpl_cache.get(key)
        if hit is not None and hit[0] is tpl:
            return hit[1]
        scale = frame_h / C.BASE_HEIGHT
        if abs(scale - 1.0) <= 1e-3:
            res = tpl
        else:
            import cv2

            res = cv2.resize(tpl, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        self._tpl_cache[key] = (tpl, res)
        return res

    def _stretched_tpl(self, tpl, frame_h: int):
        key = (id(tpl), frame_h, "stretched")
        hit = self._tpl_cache.get(key)
        if hit is not None and hit[0] is tpl:
            return hit[1]
        res = stretch_contrast(self._scaled_tpl(tpl, frame_h))
        self._tpl_cache[key] = (tpl, res)
        return res

    def _sobel_core_tpl(self, tpl, frame_h: int):
        key = (id(tpl), frame_h, "sobel_core")
        hit = self._tpl_cache.get(key)
        if hit is not None and hit[0] is tpl:
            return hit[1]
        res = _sobel_mag(_core(self._scaled_tpl(tpl, frame_h)))
        self._tpl_cache[key] = (tpl, res)
        return res

    # -- 模板匹配 -------------------------------------------------------
    def match(self, view: ScreenView | None, tpl_name: str, roi, threshold: float):
        """在指定 ROI 内匹配模板，命中返回 (基准x, 基准y, 分数)，否则 None。"""
        tpl = C.load_template(tpl_name)
        if tpl is None or view is None or view.gray is None:
            return None
        try:
            from utils.image_utils import ImageUtils

            frame = view.gray
            h, w = frame.shape[:2]
            t = self._scaled_tpl(tpl, h)
            x1, y1, x2, y2 = C.scale_roi(roi, (w, h))
            x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
            region = frame[y1:y2, x1:x2]
            if region.shape[0] < t.shape[0] or region.shape[1] < t.shape[1]:
                return None
            hit = ImageUtils.match_template(region, t, None)
            if hit is None or float(hit[1]) < threshold:
                return None
            cx, cy = x1 + hit[0][0], y1 + hit[0][1]
            return (round(cx * C.BASE_WIDTH / w), round(cy * C.BASE_HEIGHT / h), float(hit[1]))
        except Exception:
            return None

    def match_stretched(self, view: ScreenView | None, tpl_name: str, roi, threshold: float):
        """分位拉伸后再匹配，用于被背景压暗的图标（如剧情 ☰）。"""
        tpl = C.load_template(tpl_name)
        if tpl is None or view is None or view.gray is None:
            return None
        try:
            import cv2

            frame = view.gray
            h, w = frame.shape[:2]
            t = self._stretched_tpl(tpl, h)
            x1, y1, x2, y2 = C.scale_roi(roi, (w, h))
            x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
            region = frame[y1:y2, x1:x2]
            if region.shape[0] < t.shape[0] or region.shape[1] < t.shape[1]:
                return None
            res = cv2.matchTemplate(stretch_contrast(region), t, cv2.TM_CCOEFF_NORMED)
            _, mx, _, ml = cv2.minMaxLoc(res)
            if float(mx) < threshold:
                return None
            cx = x1 + ml[0] + t.shape[1] // 2
            cy = y1 + ml[1] + t.shape[0] // 2
            return (round(cx * C.BASE_WIDTH / w), round(cy * C.BASE_HEIGHT / h), float(mx))
        except Exception:
            return None

    def toolbar_shape_score(self, view: ScreenView | None) -> float:
        """剧情工具栏 ►► 展开形状相似度（内芯 + Sobel 梯度，不受悬停描边干扰）。"""
        tpl = C.load_template("story_skip")
        if tpl is None or view is None or view.gray is None:
            return 0.0
        try:
            import cv2
            import numpy as np

            frame = view.gray
            h, w = frame.shape[:2]
            if h < 64 or w < 64:
                return 0.0
            sobel_core = self._sobel_core_tpl(tpl, h)
            x1, y1, x2, y2 = C.scale_roi(C.STORY_SKIP_ROI, (w, h))
            x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
            region = frame[y1:y2, x1:x2]
            if region.shape[0] < sobel_core.shape[0] or region.shape[1] < sobel_core.shape[1]:
                return 0.0
            if float(region.std()) < STORY_EXPANDED_MIN_STD:
                return 0.0
            res = cv2.matchTemplate(_sobel_mag(region), sobel_core, cv2.TM_CCOEFF_NORMED)
            res = np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0)
            return float(cv2.minMaxLoc(res)[1])
        except Exception:
            return 0.0

    def is_story_expanded(self, view: ScreenView | None) -> bool:
        return self.toolbar_shape_score(view) >= STORY_EXPANDED_THRESHOLD

    # -- OCR 与读槽/读天 ------------------------------------------------
    def _ocr_txts(self, view: ScreenView | None, roi) -> tuple[str, ...]:
        if view is None:
            return ()
        engine = self.ocr_engine()
        crop = view.crop_gray(roi)
        if engine is None or crop is None:
            return ()
        try:
            result = engine.run(crop)
            return tuple(str(t) for t in (getattr(result, "txts", None) or ()))
        except Exception:
            return ()

    def _select_button_texts(self, view: ScreenView | None) -> tuple[str, ...]:
        """对「课程开始 / 中期检查」并集 ROI 做帧内缓存 OCR，同一帧只识别一次。"""
        if view is None:
            return ()
        if self._union_ocr_cache["view"] is view:
            return self._union_ocr_cache["txts"]  # type: ignore[return-value]
        txts = self._ocr_txts(view, C.SELECT_BUTTON_UNION_ROI)
        self._union_ocr_cache = {"view": view, "txts": txts}
        return txts

    def has_select_text(self, view: ScreenView | None, keyword: str) -> bool:
        target = keyword.replace(" ", "")
        return any(target in t.replace(" ", "") for t in self._select_button_texts(view))

    def read_day(self, view: ScreenView | None) -> int | None:
        """读取当前第几天：先查左上，再查考试日右上。"""
        if view is None:
            return None
        for roi, exam in ((C.DAY_ROI, False), (C.EXAM_DAY_ROI, True)):
            day = _parse_day(self._ocr_txts(view, roi), exam=exam)
            if day is not None:
                return day
        return None

    def read_slots(self, view: ScreenView | None) -> list[SlotReading]:
        """一次并集 OCR 读取右上三槽，失败时回退逐槽 OCR。"""
        if view is None:
            return [SlotReading(i, None, "unknown") for i in (1, 2, 3)]
        engine = self.ocr_engine()
        if engine is None:
            return [SlotReading(i, None, "unknown") for i in (1, 2, 3)]

        try:
            import numpy as np

            union = view.crop_gray(C.SLOT_TEXT_UNION_ROI)
            if union is None:
                return self._read_slots_per_roi(view, engine)
            result = engine.run(union)
            txts = list(getattr(result, "txts", None) or [])
            boxes = getattr(result, "boxes", None)
            if not txts or boxes is None:
                return self._read_slots_per_roi(view, engine)

            scale_x = view.size[0] / C.BASE_WIDTH
            x0 = C.SLOT_TEXT_UNION_ROI[0]
            buckets: dict[int, list[tuple[float, str]]] = {1: [], 2: [], 3: []}
            for text, box in zip(txts, boxes):
                try:
                    pts = np.array(box).reshape(-1, 2)
                    cx = float(pts[:, 0].mean())
                    cy = float(pts[:, 1].mean())
                except Exception:
                    continue
                gx = x0 + (cx / scale_x if scale_x > 0 else cx)
                for idx, (lo, hi) in enumerate(C.SLOT_TEXT_X_EDGES, start=1):
                    if lo <= gx < hi:
                        buckets[idx].append((cy, str(text)))
                        break

            readings: list[SlotReading] = []
            for idx in (1, 2, 3):
                joined = "".join(t for _, t in sorted(buckets[idx], key=lambda item: item[0])).strip()
                readings.append(self._classify_slot(idx, joined))
            return readings
        except Exception as exc:
            log_msg(f"并集读槽失败，回退逐槽 OCR：{exc}", level="debug")
            return self._read_slots_per_roi(view, engine)

    def _read_slots_per_roi(self, view: ScreenView, engine) -> list[SlotReading]:
        out: list[SlotReading] = []
        for idx in (1, 2, 3):
            try:
                crop = view.crop_gray(C.SLOT_TEXT_ROIS[idx])
                res = engine.run(crop) if crop is not None else None
                text = " ".join(str(t) for t in (getattr(res, "txts", None) or []))
                out.append(self._classify_slot(idx, text))
            except Exception:
                out.append(SlotReading(idx, None, "unknown"))
        return out

    @staticmethod
    def _classify_slot(idx: int, text: str) -> SlotReading:
        if not text:
            return SlotReading(idx, None, "unknown")
        if is_empty_slot_text(text):
            return SlotReading(idx, None, "empty")
        teacher = teacher_from_text(text)
        return SlotReading(idx, teacher, "filled" if teacher else "unknown")

    # -- 各阶段判据 -----------------------------------------------------
    def confirm_best(self, view: ScreenView | None):
        """匹配剧情确认框非悬停/悬停双模板，返回 (最佳命中, 非悬停分, 悬停分)。"""
        if view is None:
            return None, None, None
        best = None
        scores: list[float | None] = []
        for name in ("story_confirm", "story_confirm_hover"):
            hit = self.match(view, name, C.STORY_CONFIRM_ROI, -1.0)
            scores.append(None if hit is None else hit[2])
            if hit is not None and hit[2] >= STORY_CONFIRM_THRESHOLD:
                if best is None or hit[2] > best[2]:
                    best = hit
        return best, scores[0], scores[1]

    def story_hit(self, view: ScreenView | None):
        if view is None:
            return None
        confirm = self.confirm_best(view)[0]
        if confirm:
            return ("confirm", (confirm[0], confirm[1]), confirm[2])
        menu = self.match_stretched(view, "story_menu", C.STORY_TOPRIGHT_ROI, 0.75)
        if menu:
            return ("menu", (menu[0], menu[1]), menu[2])
        return None

    def notice_hit(self, view: ScreenView | None):
        return self.match(view, "notice_confirm", C.NOTICE_CONFIRM_ROI, 0.85)

    def gear_green_ratio(self, view: ScreenView | None) -> float | None:
        """计算右上齿轮区域内的绿色像素占比，无彩色数据时返回 None。"""
        try:
            if view is None:
                return None
            crop = view.crop_color(C.BATTLE_GEAR_ROI)
            if crop is None or crop.ndim != 3 or crop.shape[2] < 3:
                return None
            import numpy as np

            r = crop[:, :, 0].astype(np.int16)
            g = crop[:, :, 1].astype(np.int16)
            b = crop[:, :, 2].astype(np.int16)
            mask = (g > b + C.BATTLE_GEAR_GREEN_BIAS_B) & (g > r + C.BATTLE_GEAR_GREEN_BIAS_R)
            return float(mask.mean())
        except Exception:
            return None

    def is_battle(self, view: ScreenView | None) -> bool:
        """即时判断是否为战斗界面：绿色齿轮 -> 底部锣。"""
        if view is None:
            return False
        ratio = self.gear_green_ratio(view)
        if ratio is not None and ratio >= C.BATTLE_GEAR_GREEN_MIN:
            return True
        return self.match(view, "gong", C.BATTLE_GONG_ROI, 0.7) is not None

    def is_class(self, view: ScreenView | None) -> bool:
        return bool(
            self.match(view, "speed_max_btn", C.SPEED_MAX_ROI, 0.75)
            or self.match(view, "class_day_label", C.CLASS_LABEL_ROI, 0.7)
        )

    def is_schedule(self, view: ScreenView | None) -> bool:
        return self.has_select_text(view, C.TEXT_COURSE_START)

    def is_exam_prep(self, view: ScreenView | None) -> bool:
        if view is None:
            return False
        if self.has_select_text(view, C.TEXT_EXAM_CHECK):
            return True
        if self.has_select_text(view, C.TEXT_COURSE_START):
            return False
        return _parse_day(self._ocr_txts(view, C.EXAM_DAY_ROI), exam=True) is not None

    def is_already_done(self, view: ScreenView | None) -> bool:
        return self.match(view, "event_overwrite_prompt", C.ALREADY_DONE_ROI, 0.85) is not None

    def is_event_clear(self, view: ScreenView | None) -> bool:
        return self.match(view, "event_clear", C.EVENT_CLEAR_ROI, 0.85) is not None

    def is_next_stage(self, view: ScreenView | None) -> bool:
        if view is None:
            return False
        return (
            self.story_hit(view) is not None
            or self.notice_hit(view) is not None
            or self.is_schedule(view)
            or self.is_exam_prep(view)
        )

    def class_transition(self, view: ScreenView | None) -> bool:
        if view is None:
            return True
        return self.is_battle(view) or self.notice_hit(view) is not None or not self.is_class(view)

    def detect_stage(self, view: ScreenView | None) -> str:
        """在一帧上判定当前阶段。"""
        if view is None:
            return "UNKNOWN"
        try:
            in_class = self.is_class(view)
            if not in_class and self.story_hit(view) is not None:
                return "STORY"
            if self.notice_hit(view) is not None:
                return "NOTICE"
            if self.is_battle(view):
                return "BATTLE"
            if in_class:
                return "CLASS"
            if self.is_schedule(view):
                return "SELECT"
            if self.has_select_text(view, C.TEXT_EXAM_CHECK):
                return "EXAM_PREP"
            return "UNKNOWN"
        except Exception:
            return "UNKNOWN"

    def diagnose(self, view: ScreenView | None) -> str:
        """开启 debug 日志时输出各判据得分，未开启时直接跳过。"""
        try:
            from module.logger import log

            if not log.isEnabledFor(logging.DEBUG):
                return "（debug 未开启）"
        except Exception:
            return "（debug 未开启）"
        if view is None:
            return "无截图"
        try:
            def sc(name, roi, thr):
                hit = self.match(view, name, roi, thr)
                return f"{hit[2]:.2f}" if hit else "0"

            ratio = self.gear_green_ratio(view)
            gear = "无彩色" if ratio is None else f"{ratio * 100:.1f}%"
            return (
                f"倍速={sc('speed_max_btn', C.SPEED_MAX_ROI, 0.75)} "
                f"标签={sc('class_day_label', C.CLASS_LABEL_ROI, 0.7)} "
                f"通知={sc('notice_confirm', C.NOTICE_CONFIRM_ROI, 0.85)} "
                f"齿轮={gear} 锣={sc('gong', C.BATTLE_GONG_ROI, 0.7)} "
                f"中期检查={'有' if self.has_select_text(view, C.TEXT_EXAM_CHECK) else '无'} "
                f"课程开始={'有' if self.has_select_text(view, C.TEXT_COURSE_START) else '无'}"
            )
        except Exception as exc:
            return f"诊断异常：{exc}"
