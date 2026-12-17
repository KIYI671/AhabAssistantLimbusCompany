"""从截图里找敌方技能框，最多返回三个。

先找头、手等部位标记，再到它们下面找技能框，最后检查哪些结果足够可靠。
这里只看图片，不操作游戏；每次调用都会重新找目标，素材图片可以重复使用。
"""

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from tasks.battle._skill_frame import (
    complete_row,
    frame_side_scores,
    locate_frames_from_parts,
    select_skill_targets,
    separate_frame,
)


@lru_cache(maxsize=4)
def _templates(scale, shrink):
    """准备不同大小的部位素材，方便在不同分辨率的截图里寻找相同图案。

    scale 表示截图的大小比例，shrink 表示查找时把图片缩小多少。
    每种素材都准备“原图用”和“缩小图用”两套，最近四组结果留着重复使用。
    """
    # 1. 根据截图大小准备几种素材尺寸，避免只能识别某一种大小的图标。
    widths = sorted({max(10, round(w * scale)) for w in range(30, 46)})
    # 在缩小图上先大致找位置，尺寸不用准备得太多，可以省些计算时间。
    coarse_widths = sorted({max(4, round(w * scale / shrink)) for w in (30, 34, 38, 42, 46)})
    bank = []
    def resized(raw_img, width):
        """把当前素材改成指定宽度，高度跟着调整，保持图案不变形。"""
        height = max(4, round(raw_img.shape[0] * width / raw_img.shape[1]))
        return cv2.resize(raw_img, (width, height), interpolation=cv2.INTER_AREA)

    # 2. 依次读取素材，并和截图一样转成灰度图。
    folder = Path("assets/images/default/share/battle/creature_parts")
    for path in sorted(folder.glob("*.png")):
        with Image.open(path) as image:
            raw = np.array(image.convert("L"))

        # 3. 将素材名称和两套尺寸放在一起，后续查找时直接取用。
        bank.append((path.stem, [resized(raw, w) for w in widths], [resized(raw, w) for w in coarse_widths]))
    # 素材缺失就明确报错，方便与“画面里没找到目标”区分。
    if not bank:
        raise FileNotFoundError(f"缺少技能部位模板：{folder}")
    return bank


def _suppress(items, distance):
    """去掉重复找到的位置：两个结果靠得太近时，只保留分数较高的那个。"""
    kept = []
    # 先处理更像素材的结果，让它们优先留下。
    for item in sorted(items, key=lambda d: d["score"], reverse=True):
        x, y = item["center"]
        # 距离已有结果都足够远，才把它当作另一个目标。
        if all((x - other["center"][0]) ** 2 + (y - other["center"][1]) ** 2 > distance**2 for other in kept):
            kept.append(item)
    return kept


def _coarse_responses(gray, bank):
    """拿部位素材和缩小后的截图比较，给每个位置打一个“有多像”的分数。

    大小相同的素材共用一部分计算结果，减少重复工作。
    每算好一种素材，就把它的名称、大小和各位置的分数交给后续步骤。
    """
    # 1. 将大小相同的素材放在一组；素材比截图还大就跳过。
    groups = {}
    for name, _, templates in bank:
        for template in templates:
            if all(a >= b for a, b in zip(gray.shape, template.shape)):
                groups.setdefault(template.shape, []).append((name, template))
    # 2. 提前算好图片的亮度信息，后面换素材时就不用从头再算。
    integral, squared = cv2.integral2(gray, sdepth=cv2.CV_64F)
    image = gray.astype(np.float32)
    for (height, width), templates in groups.items():
        # 3. 看截图各处的明暗变化，为接下来的比较做好准备。
        total = (
            integral[height:, width:]
            - integral[:-height, width:]
            - integral[height:, :-width]
            + integral[:-height, :-width]
        )
        variance = (
            squared[height:, width:]
            - squared[:-height, width:]
            - squared[height:, :-width]
            + squared[:-height, :-width]
        )
        # 几乎一片纯色的地方没有多少可辨认的图案，不让它得到有效分数。
        floor = np.minimum(0.5, 10 * np.finfo(np.float32).eps * variance)
        variance -= total * total / (height * width)
        np.maximum(variance, 0, out=variance)
        valid = variance > floor
        del total, floor
        np.sqrt(variance, out=variance)
        inverse = np.zeros(variance.shape, np.float32)
        np.divide(1.0, variance, out=inverse, where=valid)
        del variance, valid
        for name, template in templates:
            # 4. 比较图案的明暗变化，减少整体变亮、变暗对结果的影响。
            mean, std = cv2.meanStdDev(template)
            norm = float(std[0, 0] * np.sqrt(template.size))
            if norm < np.finfo(np.float64).eps:
                continue  # 素材如果是纯色，也没有图案可供比较。
            centered = (template.astype(np.float32) - float(mean[0, 0])) / norm
            scores = cv2.matchTemplate(image, centered, cv2.TM_CCORR) * inverse
            # 5. 处理计算中可能出现的异常分数，再交给下一步挑选位置。
            scores[np.abs(scores) >= 1.125] = 0
            np.clip(scores, -1, 1, out=scores)
            yield name, height, width, scores


def _find_parts(gray, scale, cropped):
    """先大致找出头、手等部位标记，再回到原图仔细确认位置。

    cropped 表示传入的图片是否已经裁剪过。
    返回每个标记的中心、大小和分数；这些位置还不是最终要点击的技能框。
    """
    # 1. 完整截图只看敌方通常出现的区域；已经裁剪过的图片则全部查找。
    height, width = gray.shape
    x0, y0, x1, y1 = (
        (0, 0, width, height)
        if cropped
        else (round(width * 0.05), round(height * 0.03), round(width * 0.95), round(height * 0.70))
    )
    roi = gray[y0:y1, x0:x1]
    # 2. 大图先缩小，再找大致位置，速度会更快。
    shrink = max(1.0, scale * 2)
    small = (
        cv2.resize(
            roi,
            (max(1, round(roi.shape[1] / shrink)), max(1, round(roi.shape[0] / shrink))),
            interpolation=cv2.INTER_AREA,
        )
        if shrink != 1
        else roi
    )
    # 记住缩小了多少，找到位置后还要换回原图坐标。
    sx, sy = roi.shape[1] / small.shape[1], roi.shape[0] / small.shape[0]
    bank = _templates(scale, shrink)
    proposals = {name: [] for name, _, _ in bank}
    kernel = np.ones((9, 9), np.uint8)
    # 3. 先留下比较像素材、而且比周围位置更像的点，之后再仔细检查。
    for name, th, tw, scores in _coarse_responses(small, bank):
        yy, xx = np.where((scores >= 0.45) & (scores >= cv2.dilate(scores, kernel)))
        # 将找到的位置换算成原图上的图标中心。
        proposals[name].extend(
            {
                "center": [round(x0 + (int(x) + tw / 2) * sx), round(y0 + (int(y) + th / 2) * sy)],
                "score": float(scores[y, x]),
            }
            for x, y in zip(xx, yy)
        )
    found = []
    # 4. 回原图，在刚才找到的位置附近尝试不同大小的素材，找出最像的位置。
    tolerance = max(5, round(8 * scale))
    for name, templates, _ in bank:
        # 靠得太近的位置先合并，避免围着同一个图标反复查找。
        for proposal in _suppress(proposals[name], 14 * scale):
            cx, cy = proposal["center"]
            best = None
            for template in templates:
                th, tw = template.shape
                rx0, ry0 = max(x0, cx - tw // 2 - tolerance), max(y0, cy - th // 2 - tolerance)
                rx1, ry1 = min(x1, cx - tw // 2 + tolerance + tw), min(y1, cy - th // 2 + tolerance + th)
                patch = gray[ry0:ry1, rx0:rx1]
                if patch.shape[0] < th or patch.shape[1] < tw:
                    continue
                _, score, _, offset = cv2.minMaxLoc(cv2.matchTemplate(patch, template, cv2.TM_CCOEFF_NORMED))
                # 只留下分数达标的最佳结果，记录它的中心和大小。
                if score >= 0.60 and (best is None or score > best["score"]):
                    best = {
                        "center": [rx0 + offset[0] + tw // 2, ry0 + offset[1] + th // 2],
                        "size": [tw, th],
                        "score": score,
                    }
            if best:
                found.append(best)
    # 5. 不同素材可能找到同一个图标，最后再把重复的位置去掉。
    return _suppress(found, 20 * scale)


def _proximity(gray, scale, thresholds=(40, 100)):
    """找出画面里的边线，并给边线附近的位置打分，供后面寻找技能外框。

    越靠近边线分数越高，这样找框时稍微偏一两个像素，也还有机会对上。
    thresholds 调低后，较淡的边线也能被找出来。
    """
    # 1. 稍微模糊一下图片，减少细碎干扰，再找出边线。
    blurred = cv2.GaussianBlur(gray, (3, 3), 0 if scale >= 0.99 else max(0.4, 0.8 * scale))
    edges = cv2.Canny(blurred, *thresholds)
    # 2. 一条边线都没有，就返回一张全是零分的图。
    if not edges.any():
        return np.zeros(gray.shape, np.float32)
    # 3. 看每个位置离最近的边线有多远，再换成“越近越高”的分数。
    distance = cv2.distanceTransform(255 - edges, cv2.DIST_L2, 3)
    return np.exp(-distance / max(0.75, 1.5 * scale)).astype(np.float32)


def find_enemy_skills(gray, *, screen_size=None):
    """从灰度截图里找技能框，返回评分最高的至多三个，没找到就返回空列表。

    gray 是已转成二维 uint8 数组的灰度图。完整截图直接传入即可；
    如果只传截图的一部分，还要用 screen_size=(原图宽, 原图高) 告知原尺寸。
    每个结果包含 center=[中心x, 中心y]、bbox=[左上角x, 左上角y, 宽, 高]
    和 score。分数表示外框有多像，不是识别正确率。
    返回位置以传入图片为准；裁剪图需要调用者自己加回裁剪位置的偏移。
    """
    # 1. 先防止传错图片格式
    if not isinstance(gray, np.ndarray) or gray.ndim != 2 or gray.dtype != np.uint8:
        raise ValueError("需要 uint8 灰度截图")
    # 图片为空或太小，就不用继续找了。
    if min(gray.shape) < 16:
        return []
    # 2. 根据原图分辨率调整查找时使用的大小；图片尺寸原本按“高、宽”排列。
    width, height = screen_size if screen_size is not None else gray.shape[::-1]
    if width < gray.shape[1] or height < gray.shape[0]:
        raise ValueError("原截图尺寸不能小于裁剪图")
    scale = min(width / 2560, height / 1440)
    # 3. 先找头、手等部位标记；一个都找不到，就没有依据继续找技能框。
    parts = _find_parts(gray, scale, screen_size is not None)
    if not parts:
        return []
    # 4. 找出画面里的边线，再到部位标记下面寻找形状像技能框的位置。
    proximity = _proximity(gray, scale)
    frames = locate_frames_from_parts(parts, proximity)
    # 5. 看看哪些部位已经找到了框，哪些还没有，接下来只补找遗漏的。
    matched = {tuple(frame["label"]["center"]) for frame in frames}
    missing = [part for part in parts if tuple(part["center"]) not in matched]
    if missing:
        # 再试着找较淡的边线，避免因为框不够明显而漏掉。
        weak = _proximity(gray, scale, (20, 50))
        # 淡线也可能是背景，因此要求整体够像，而且至少五条边都能对上。
        for frame in locate_frames_from_parts(missing, weak, 0.65):
            if sum(score >= 0.50 for score in frame_side_scores(weak, frame["bbox"])) >= 5:
                # 确认不是之前已经找到的框，再加进结果。
                if separate_frame(frame, frames):
                    frames.append(frame)
    # 6. 看同一排框的中间、两端有没有漏掉的；猜到位置后仍要在图里确认有框。
    frames = complete_row(frames, proximity)
    frames = complete_row(frames, proximity, ends=True)
    # 7. 仔细检查这些框的边线方向、调整位置，去掉重复结果，最后最多留下三个。
    selected = select_skill_targets(gray, frames, scale)
    # 8. 把中心位置、框的范围和分数交回去，供守备流程选择点击目标。
    return [{"center": frame["center"], "bbox": frame["bbox"], "score": frame["oriented_score"]} for frame in selected]
