"""根据画面中的边线寻找技能框，再检查它们的位置和形状是否可靠。

先在部位标记下面找框，再补找可能遗漏的位置，最后留下评分较高的结果。
这里只处理图片和坐标，不操作游戏。center 是中心，bbox 是 [左上角x, 左上角y, 宽, 高]。
"""

import cv2
import numpy as np

# 用这七个拐角画出参考技能框，最后一个点会连回第一个点，形成封闭外框。
# 除以 88 是为了把位置换成比例；之后乘上 size，就能画出不同大小的同一种框。
FRAME_OUTLINE = (
    np.array(
        [
            [24, 2],  # 顶边左端
            [64, 2],  # 顶边右端
            [85, 31],  # 右上角
            [78, 68],  # 右下角
            [44, 86],  # 底部尖角
            [9, 68],  # 左下角
            [2, 31],  # 左上角
        ],
        np.float32,
    )
    / 88
)


def locate_frames_from_parts(candidates, proximity, frame_threshold=0.60):
    """根据已找到的部位标记，到它们下面寻找技能框。

    proximity 记录每个位置离边线有多近，越近分数越高。
    每个部位只留下最像的一个框，分数不够就不保留；这些结果之后还要继续检查。
    """
    found = []
    for part in candidates:
        # 1. 以部位标记为参照，只看它下方的一小块区域，减少背景干扰。
        cx, cy = part["center"]
        bw, bh = part["size"]
        x0, x1 = max(0, cx - round(bw * 1.8)), min(proximity.shape[1], cx + round(bw * 1.8))
        y0, y1 = max(0, cy + round(bh * 1.3)), min(proximity.shape[0], cy + round(bh * 5))
        roi = proximity[y0:y1, x0:x1]
        best = None
        # 2. 根据部位大小尝试几种框大小；框的中心应在部位下面，不能左右偏太远。
        tolerance_x = max(2, round(bw * 0.15))
        for size in range(round(bw * 2.15), round(bw * 2.70) + 1):
            if size > roi.shape[0] or size > roi.shape[1]:
                continue
            # 3. 画一个参考框，在这块区域里移动比较：七条边越贴近真实边线，分数越高。
            outline = np.zeros((size, size), np.float32)
            cv2.polylines(outline, [np.round(FRAME_OUTLINE * size).astype(np.int32)], True, 1, 1)
            scores = cv2.matchTemplate(roi, outline, cv2.TM_CCORR) / outline.sum()
            # 左右偏得太远的位置直接排除，避免找到旁边的框或特效。
            center_x = x0 + np.arange(scores.shape[1]) + size // 2
            scores[:, np.abs(center_x - cx) > tolerance_x] = -1
            _, score, _, offset = cv2.minMaxLoc(scores)
            # 4. 记下目前最像的框，并保存它来自哪个部位，后面还会用到这个位置关系。
            if best is None or score > best["frame_score"]:
                x, y = x0 + offset[0], y0 + offset[1]
                best = {
                    "center": [x + size // 2, y + size // 2],
                    "bbox": [x, y, size, size],
                    "frame_score": score,
                    "label": part,
                }
        # 尝试完所有大小后，只有分数达标才收下这个结果。
        if best and best["frame_score"] >= frame_threshold:
            found.append(best)
    # 按从上到下、同一高度从左到右的顺序返回，方便后续处理。
    return sorted(found, key=lambda d: (d["center"][1], d["center"][0]))


def frame_side_scores(proximity, bbox):
    """给框的七条边分别打分，看看哪些边确实能在图片里对上。

    这样可以发现“只有一两条边很像”的情况，避免把背景线误当成完整技能框。
    """
    # 1. 取出框所在的图片区域，并按这个框的大小画出七个拐角。
    x, y, width, height = bbox
    patch = proximity[y : y + height, x : x + width]
    points = np.round(FRAME_OUTLINE * np.array([width, height], np.float32)).astype(np.int32)
    scores = []
    # 2. 每次只检查一条边，最后一条连接回起点；沿着这条边取平均分。
    for start, end in zip(points, np.roll(points, -1, axis=0)):
        side = np.zeros((height, width), np.uint8)
        cv2.line(side, tuple(start), tuple(end), 1, 1)
        scores.append(float(patch[side != 0].mean()))
    return scores


def _match_frame_near(proximity, center, width, frame_threshold):
    """到推测的位置附近，确认那里是否真的存在技能框。

    center 和 width 是预计的中心和宽度，允许稍微调整；没有找到可靠的框就返回 None。
    """
    # 1. 只查看预计位置附近，超出图片的部分不参与查找。
    cx, cy = center
    radius = 0.75 * width
    x0, x1 = max(0, round(cx - radius)), min(proximity.shape[1], round(cx + radius))
    y0, y1 = max(0, round(cy - radius)), min(proximity.shape[0], round(cy + radius))
    if x0 >= x1 or y0 >= y1:
        return None
    roi = proximity[y0:y1, x0:x1]
    best = None
    # 2. 预计大小不一定完全准确，因此尝试稍小、稍大的参考框。
    for size in range(max(3, round(0.88 * width)), round(1.12 * width) + 1):
        if size > roi.shape[0] or size > roi.shape[1]:
            continue
        points = np.round(FRAME_OUTLINE * size).astype(np.int32)
        outline = np.zeros((size, size), np.float32)
        cv2.polylines(outline, [points], True, 1, 1)
        scores = cv2.matchTemplate(roi, outline, cv2.TM_CCORR) / outline.sum()
        # 3. 中心也允许小幅移动，但不能跑到离预计位置很远的地方。
        xs = x0 + np.arange(scores.shape[1]) + size // 2
        ys = y0 + np.arange(scores.shape[0]) + size // 2
        scores[:, np.abs(xs - cx) > 0.18 * width] = -1
        scores[np.abs(ys - cy) > 0.18 * width, :] = -1
        _, score, _, offset = cv2.minMaxLoc(scores)
        # 4. 先看整个框像不像，再逐条检查它的边。
        if score < frame_threshold:
            continue
        x, y = x0 + offset[0], y0 + offset[1]
        side_scores = frame_side_scores(proximity, [x, y, size, size])
        # 至少五条边都要有足够的分数，不能只靠一条明显的背景线过关。
        if sum(value >= 0.50 for value in side_scores) < 5:
            continue
        # 5. 保存最像的结果；label 为 None，表示这次没有直接对应的部位标记。
        if best is None or score > best["frame_score"]:
            best = {
                "center": [x + size // 2, y + size // 2],
                "bbox": [x, y, size, size],
                "frame_score": score,
                "label": None,
            }
    return best


def _row_proposals(frames, ends):
    """根据同一排已有框的间距，猜出可能漏掉的框在哪里。

    ends=False 看中间缺口，ends=True 看两端。这里只提供待检查的位置和预计大小，
    不代表已经找到了框，也不会用这次新猜的位置继续往外猜。
    """
    # 1. 从左往右整理已有框，准备找位置接近同一排的两个框。
    ordered = sorted(frames, key=lambda frame: frame["center"][0])
    row_tolerance = 0.2 if ends else 0.25
    for index, left in enumerate(ordered):
        lx, ly = left["center"]
        lw = left["bbox"][2]
        # 高度允许有一点差别；如果没有合适的右侧框，就换下一个。
        right = next(
            (
                frame
                for frame in ordered[index + 1 :]
                if (ends or frame["center"][0] > lx)
                and abs(frame["center"][1] - ly) <= row_tolerance * (lw + frame["bbox"][2]) / 2
            ),
            None,
        )
        if right is None:
            continue
        rx, ry = right["center"]
        rw = right["bbox"][2]
        width, pitch = (lw + rw) / 2, rx - lx
        # 2. 两个框大小差得太多，就不拿它们的间距来推测其他框。
        if min(lw, rw) / max(lw, rw) < 0.8:
            continue
        if not ends:
            # 3. 间隔像是空出了一个框，就把两者中间列为待检查位置。
            if 1.6 * width < pitch < 2.6 * width:
                yield [(lx + rx) / 2, (ly + ry) / 2], width
        elif 0.85 * width <= pitch <= 1.35 * width:
            # 4. 间隔像正常相邻的两个框，就考虑按同样间距向左、向右各找一个。
            for direction, endpoint in ((-1, left), (1, right)):
                ex, ey = endpoint["center"]
                # 只有这一侧没有更多同排框时才往外找，避免在一排的中间重复猜。
                if not any(
                    direction * (frame["center"][0] - ex) > 0
                    and abs(frame["center"][1] - ey) <= 0.2 * (endpoint["bbox"][2] + frame["bbox"][2]) / 2
                    for frame in frames
                ):
                    yield [ex + direction * pitch, ey], width


def complete_row(frames, proximity, *, ends=False):
    """补找同一排中间或两端遗漏的框，必须在图片里确认，不能直接按间距补点。"""
    # 1. 保留原来找到的框，再逐个检查推测出来的位置。
    found = list(frames)
    for center, width in _row_proposals(frames, ends):
        frame = _match_frame_near(proximity, center, width, 0.65)
        # 2. 确实找到框，而且不是已有结果，才加入列表。
        if frame and separate_frame(frame, found):
            found.append(frame)
    # 3. 将原有和补找到的框一起按位置整理好。
    return sorted(found, key=lambda d: (d["center"][1], d["center"][0]))


def separate_frame(frame, others):
    """检查这个框是否与已有框分得足够开，避免把同一个框记录两次。"""
    x, y = frame["center"]
    # 框越大，判断“靠得太近”的距离也相应变大；与所有已有框都分开才返回 True。
    return all(
        (x - other["center"][0]) ** 2 + (y - other["center"][1]) ** 2
        > (0.45 * min(frame["bbox"][2], other["bbox"][2])) ** 2
        for other in others
    )


def refine_oriented(gray, detection, scale, *, upscale=False):
    """仔细检查一个框的边线方向，并微调位置和大小，让它更贴近画面中的框。

    比如参考框的顶边是横线，截图里的竖线就不能拿来充当这条边。
    upscale=True 时先放大附近的小块图片再检查；返回最佳位置和分数，是否达标由后面决定。
    """
    # 1. 只截取这个框附近的画面，不必重新检查整张截图。
    cx, cy = detection["center"]
    width = detection["bbox"][2]
    x0, y0 = max(0, round(cx - width)), max(0, round(cy - width))
    x1, y1 = min(gray.shape[1], round(cx + width)), min(gray.shape[0], round(cy + width))
    patch = gray[y0:y1, x0:x1]
    if not patch.size or width < 3:
        return None
    # 2. 需要再仔细确认时，先放大这块小图；记住实际倍率，最后还要换回原图坐标。
    factor = 1 / scale if upscale else 1.0
    if upscale:
        patch = cv2.resize(patch, None, fx=factor, fy=factor, interpolation=cv2.INTER_LINEAR)
    sx, sy = patch.shape[1] / (x1 - x0), patch.shape[0] / (y1 - y0)
    local_scale = scale * factor
    # 3. 减少细碎干扰、找出边线，再根据横向和纵向的明暗变化判断线的方向。
    blurred = cv2.GaussianBlur(patch, (3, 3), max(0.4, 0.8 * local_scale))
    edges = cv2.Canny(blurred, 20, 50)
    gx = cv2.Sobel(blurred, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(blurred, cv2.CV_32F, 0, 1)
    magnitude = np.hypot(gx, gy)
    proximities = []
    # 4. 七条参考边分别准备一张评分图，只让方向大致对得上的边线参与评分。
    for a, b in zip(FRAME_OUTLINE, np.roll(FRAME_OUTLINE, -1, axis=0)):
        dx, dy = b - a
        aligned = (edges != 0) & (np.abs(gx * dy - gy * dx) >= 0.75 * np.hypot(dx, dy) * magnitude)
        if not aligned.any():
            proximities.append(np.zeros(patch.shape, np.float32))
        else:
            # 越靠近方向相符的边线，分数越高；稍微偏一点也留些分数。
            distance = cv2.distanceTransform((~aligned).astype(np.uint8), cv2.DIST_L2, 3)
            proximities.append(np.exp(-distance / max(0.75, 1.5 * local_scale)).astype(np.float32))
    # 5. 有部位标记就尽量与它上下对齐；没有标记，就以原先找到的框中心为参照。
    local_cx, local_cy = (cx - x0) * sx, (cy - y0) * sy
    label = detection.get("label")
    label_x = (label["center"][0] - x0) * sx if label else local_cx
    best = None
    # 6. 尝试稍大、稍小的框，并在附近挪动，寻找更贴合边线的位置。
    for size in range(round(0.85 * width * factor), round(1.15 * width * factor) + 1):
        if size < 3 or size > min(patch.shape):
            continue
        # 先限制可以移动的范围，既省计算，也防止跑到旁边的目标上。
        rx0 = max(0, int(np.ceil(label_x - 0.10 * width * factor - size / 2)))
        rx1 = min(patch.shape[1] - size, int(np.floor(label_x + 0.10 * width * factor - size / 2)))
        ry0 = max(0, int(np.ceil(local_cy - 0.30 * width * factor - size / 2)))
        ry1 = min(patch.shape[0] - size, int(np.floor(local_cy + 0.30 * width * factor - size / 2)))
        if rx0 > rx1 or ry0 > ry1:
            continue
        points = np.round(FRAME_OUTLINE * size).astype(np.int32)
        responses = []
        # 每条参考边只与对应方向的评分图比较，得到这条边在各个位置的分数。
        for index, (a, b) in enumerate(zip(points, np.roll(points, -1, axis=0))):
            outline = np.zeros((size, size), np.float32)
            cv2.line(outline, tuple(a), tuple(b), 1, 1)
            roi = proximities[index][ry0 : ry1 + size, rx0 : rx1 + size]
            responses.append(cv2.matchTemplate(roi, outline, cv2.TM_CCORR) / outline.sum())
        # 7. 整体七条边占七成，最好的五条边占三成，让少数边被遮挡的框也有机会通过。
        values = np.stack(responses)
        scores = 0.7 * values.mean(axis=0) + 0.3 * np.sort(values, axis=0)[2:].mean(axis=0)
        _, score, _, offset = cv2.minMaxLoc(scores)
        if best is None or score > best["oriented_score"]:
            # 8. 保存最贴合的一次，并把局部图片里的位置换回输入原图上的位置。
            ox, oy = offset
            best = {
                **detection,
                "center": [float(x0 + (rx0 + ox + size / 2) / sx), float(y0 + (ry0 + oy + size / 2) / sy)],
                "bbox": [float(x0 + (rx0 + ox) / sx), float(y0 + (ry0 + oy) / sy), float(size / sx), float(size / sy)],
                "oriented_score": score,
            }
    return best


def distinct_frames(frames, score_key):
    """把重复的框去掉，优先留下分数高的；score_key 指定这次看哪一种分数。"""
    unique = []
    # 先处理高分框；同分时按位置排好，让结果顺序保持一致。
    for frame in sorted(frames, key=lambda d: (-d[score_key], d["center"][1], d["center"][0])):
        # 与已经留下的框太近，就认为是重复结果。
        if separate_frame(frame, unique):
            unique.append(frame)
    return unique


def select_skill_targets(gray, frames, scale):
    """检查找到的框，最后返回评分最高的至多三个，不足三个也不强行凑数。"""
    # 1. 先去掉重复位置，再逐个检查边线方向，分开保存通过和未通过的结果。
    accepted, weak = [], []
    for frame in distinct_frames(frames, "frame_score"):
        fitted = refine_oriented(gray, frame, scale)
        if fitted is None:
            continue
        if fitted["oriented_score"] >= 0.65:
            accepted.append(fitted)
        else:
            weak.append((fitted, frame))
    # 调整位置后可能又有框靠到了一起，再去掉一次重复结果。
    accepted = distinct_frames(accepted, "oriented_score")
    # 2. 如果还不够三个，而且原图较小，就把未通过的框附近放大，再检查一次。
    # 放大后仍要求分数达到 0.65，不为了凑够数量而降低要求。
    if len(accepted) < 3 and scale < 1:
        for _, original in sorted(weak, key=lambda pair: -pair[0]["oriented_score"]):
            fitted = refine_oriented(gray, original, scale, upscale=True)
            if fitted is not None and fitted["oriented_score"] >= 0.65:
                accepted.append(fitted)
        accepted = distinct_frames(accepted, "oriented_score")
    # 3. 按最终分数取前三个；即使找到更多合格框，这里也最多返回三个。
    return accepted[:3]
