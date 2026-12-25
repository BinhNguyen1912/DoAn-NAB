"""Đo đoạn thân trắng lộ ra dưới tay khi vừa mất nắp."""
import cv2
import numpy as np


def skin_pixels(hsv):
    hue, sat, val = np.moveaxis(hsv, -1, 0)
    return ((hue < 24) | (hue > 165)) & (sat > 34) & (val > 40)


def hand_over_body(hsv, center, axis, size):
    line = center + np.linspace(.72, 2.18, 16)[:, None]*axis*size
    x, y = np.rint(line).astype(int).T
    h, w = hsv.shape[:2]
    valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
    return valid.all() and skin_pixels(hsv[y, x]).sum() >= 6


def exposed_shaft(frame, tail, direction, size, width, elapsed):
    """Tìm cạnh thân gần đuôi cũ, kiểm tra vệt bóng ngang và bàn tay sát đầu kia."""
    middle = tail - .82*size*direction
    x, y = np.maximum(0, (middle-2.85*size).astype(int))
    crop = frame[y:int(middle[1]+2.85*size), x:int(middle[0]+2.85*size)]
    if min(crop.shape[:2]) < size:
        return None
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    edges = cv2.createLineSegmentDetector(0, .8, .6, 1., 20).detect(gray)[0]
    if edges is None:
        return None
    a, b = edges.reshape(-1, 2, 2).transpose(1, 0, 2)
    length = np.linalg.norm(b-a, axis=1)
    keep = (.48*size < length) & (length < 2.4*size) & (abs((b-a) @ direction) > .72*length)
    if not keep.any() or keep.sum() > 20:
        return None
    axis = (b-a)[keep] / length[keep, None]
    axis[axis @ direction < 0] *= -1
    # Thử hai phía của cạnh. So nhiều lát cắt để loại đường trên tường và ngón tay.
    normal = np.stack([-axis[:, 1], axis[:, 0]], axis=1)
    mid = (a+b)[keep]*.5
    centers = mid[:, None] + np.array([-.62, -.49, -.31, .31, .49, .62])[None, :, None]*width*normal[:, None]
    centers = centers.reshape(-1, 2)
    axis = axis.repeat(6, axis=0)
    normal = normal.repeat(6, axis=0)
    along = np.arange(-17, 18)*.085*size
    points = centers[:, None] + along[None, :, None]*axis[:, None]
    cross = np.array([-.75, -.38, -.17, 0., .17, .38, .75])*width
    grid = points[:, :, None] + cross[None, None, :, None]*normal[:, None, None]
    u, v = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
    ch, cw = crop.shape[:2]
    valid = (u.min(2) >= 0) & (v.min(2) >= 0) & (u.max(2) < cw) & (v.max(2) < ch)
    sample = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)[v.clip(0, ch-1), u.clip(0, cw-1)]
    val = sample[..., 2].astype(float)
    core = val[..., 2:5].mean(2)
    dark = np.minimum(val[..., 1], val[..., 5])
    rim = np.maximum(abs(val[..., 0]-val[..., 1]), abs(val[..., 6]-val[..., 5]))
    white = (sample[..., 2:5, 1].max(2) < 32) & (core > 83)
    shaft = valid & white & (core-dark > 9) & (rim > 12)
    shade = abs(val[..., 2]-val[..., 4])
    both = (abs(core-val[..., 0]) > 10) & (abs(core-val[..., 6]) > 10)
    hand = valid & (skin_pixels(sample[..., 1:6, :]).sum(2) >= 3)
    # Nếu thấy rõ cả hai biên, chấp nhận vệt bóng mờ hơn.
    shaft |= valid & white & both & (core-dark > 5)
    radius = min(2.6, .9+8*elapsed)*size
    found = []
    for i in np.flatnonzero(shaft.sum(1) >= 9):
        hits = np.flatnonzero(shaft[i])
        # Bỏ các điểm lẻ ở hai đầu. Không nối qua vệt nền giữa hai đoạn trắng.
        gaps = np.flatnonzero(np.diff(hits) > 3)
        if gaps.size:
            parts = np.split(hits, gaps+1)
            hits = max(parts, key=len)
            if len(hits) < 9 or sum(len(p) >= 4 for p in parts) > 1:
                continue
        start, stop = hits[0], hits[-1]
        if (np.count_nonzero((shade[i, hits] >= 5) | both[i, hits]) < .52*len(hits)
                or stop-start > 24 or len(hits) < .64*(stop-start+1)
                or hand[i, max(0, start-9):start].sum() < 4):
            continue
        tip = points[i, stop] + (x, y)
        if np.linalg.norm(tip-tail) < radius and abs((tip-tail) @ direction) < 1.12*size:
            found.append((len(hits), tip, axis[i], points[i, start]+(x, y)))
    if not found:
        return None
    score, tip, axis, start = max(found, key=lambda item: item[0])
    if any(np.linalg.norm(tip-other[1]) > .65*size and other[0] >= .8*score for other in found):
        return None
    close = [p[1] for p in found if np.linalg.norm(tip-p[1]) < .45*size and p[0] >= .75*score]
    offset = np.mean(close, axis=0) - tip
    return tip+offset, axis, start+offset
