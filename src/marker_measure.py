"""Đo lại bút trên ảnh hiện tại. SAM2 chỉ giới hạn vùng tìm kiếm."""
import cv2
import numpy as np


def measure_marker(frame, box, pen, *, delayed=False):
    x, y, r, b = box
    scale = max(r-x, b-y)
    if (min(r-x, b-y) < 6 or not .40*pen.length <= scale <= 2.3*pen.length
            or pen.conflict is not None or pen.veto_pair is not None):
        return None
    pad = round(.65*scale)
    left, top = max(0, x-pad), max(0, y-pad)
    roi = frame[top:b+pad, left:r+pad]
    if not roi.size:
        return None
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    blue = cv2.inRange(hsv, (pen.hue-12, max(72, pen.sat), 45), (pen.hue+12, 255, 255))
    kernel = np.ones((3, 3), np.uint8)
    caps = cv2.findContours(cv2.morphologyEx(blue, cv2.MORPH_OPEN, kernel),
                            cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    candidates = [c for c in caps if cv2.contourArea(c) > .009*scale**2]
    if len(candidates) != 1:
        return None
    cap = candidates[0]
    center, (w, h), angle = cv2.minAreaRect(cap)
    length, width = max(w, h), min(w, h)
    if (not .21*scale <= length <= .53*scale or not 1.25*width < length < 4.6*width
            or cv2.contourArea(cap) < .53*w*h):
        return None

    # Thân và tay có thể dính thành một vùng sáng. Đo dọc trục từ nắp,
    # yêu cầu hai bên thân tối hơn, thay vì lấy bao của cả vùng sáng.
    theta = np.deg2rad(angle + (90 if w < h else 0) + np.arange(-24, 25, 6))
    axis = np.stack((np.cos(theta), np.sin(theta)), axis=1)
    axis = np.vstack((axis, -axis))
    normal = np.stack((-axis[:, 1], axis[:, 0]), axis=1)
    along = np.linspace(.68, 2.45, 16)
    across = np.array([-.90, -.20, 0, .20, .90])
    pts = (center + axis[:, None, None]*along[None, :, None, None]*length
           + normal[:, None, None]*across[None, None, :, None]*width)
    px, py = np.rint(pts).astype(int).transpose(3, 0, 1, 2)
    inside = (px >= 0) & (px < roi.shape[1]) & (py >= 0) & (py < roi.shape[0])
    sample = hsv[py.clip(0, roi.shape[0]-1), px.clip(0, roi.shape[1]-1)].astype(int)
    core = sample[:, :, 1:4]
    white = ((core[..., 1] < 58) & (core[..., 2] >= pen.brightness)).sum(axis=2) >= 2
    contrast = core[..., 2].mean(axis=2) - sample[:, :, ::4, 2].max(axis=2)
    valid = white & inside.all(axis=2)
    strong = valid & (contrast > 18)
    score = valid.sum(axis=1) + strong.sum(axis=1)
    best = score.argmax()
    if (score[best] < 15 or strong[best].sum() < 4 or valid[best, :5].sum() < 3
            or score[(best+len(theta)) % len(axis)] >= 13):
        return None
    # Bỏ điểm sáng lẻ sau khoảng trống, giữ phần thân liên tục.
    adjacent = np.flatnonzero(valid[best, 1:] & valid[best, :-1])
    if not adjacent.size:
        return None
    end = along[adjacent[-1] + 1]
    if end < 1.55:
        return None
    tip = center + axis[best]*length*end
    side = normal[best]*width*.46
    hull = cv2.convexHull(np.vstack((cap[:, 0], tip-side, tip+side)).round().astype(np.int32))
    u, v, w, h = cv2.boundingRect(hull)
    u, v = u+left, v+top
    if (abs(2*u+w-x-r) > 1.35*scale or abs(2*v+h-y-b) > 1.35*scale
            or not .57*scale <= max(w, h) <= 1.45*scale):
        return None
    if not delayed and (u >= r or v >= b or u+w <= x or v+h <= y):
        return None
    mask = np.zeros(frame.shape[:2], np.uint8)
    cv2.fillConvexPoly(mask, hull + (left, top), 1)
    return (u, v, u+w-1, v+h-1), mask.view(bool)
