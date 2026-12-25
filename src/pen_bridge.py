"""Đo lại bút hai tông trên ảnh mới. Không cập nhật mẫu hoặc bộ nhớ SAM2."""
import cv2
import numpy as np

from src.marker_return import _render
from src.pen_occlusion import skin_pixels


def upright(hsv, pen, now, hand):
    """Đo nắp đứng trong chuyển động ngang hoặc khi tay che một phần."""
    ref, direction, point = pen.pose
    held = hand is not None and 0 < now-hand[1] < .16 and now-hand[0] < 2.1
    if held:
        _, _, tip, direction, ref, width = hand
        point = tip-direction*2.35*ref
    if direction[1] < .92 or ref < 48 or (not held and now-pen.confirmed > .25):
        return None
    blue = cv2.inRange(hsv, (int(pen.hue)-17, 37 if not held else 75, 48),
                       (int(pen.hue)+15, 255, 255))
    blobs = [c for c in cv2.findContours(blue, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
             if cv2.contourArea(c) > .045*ref**2]
    if len(blobs) != 1:
        return None
    x, y, w, h = cv2.boundingRect(blobs[0])
    if not .3*ref < w < 1.32*ref or not .49*ref < h < 1.34*ref:
        return None
    center = np.array([x+.5*w, y+.5*ref])
    if np.linalg.norm(center-point) > (.47 if held else 3.95)*ref:
        return None
    roi = hsv[y:y+h, x:x+w]
    if np.mean(blue[y:y+h, x:x+w] > 0) < .48:
        return None
    hue, sat, _ = np.median(roi[h//6:h//2, w//4:3*w//4], axis=(0, 1))
    if abs(hue-pen.signature[0]) > (6 if held else 13) or sat < (104 if held else 42):
        return None
    if held:
        if now-pen.confirmed < .3 or not .62*width < w < 1.56*width:
            return None
        skin = skin_pixels(hsv[y+h:y+h+int(.9*ref), x:x+w])
        if not skin.size or skin.mean() < .42:
            return None
        axis = direction
    else:
        if w < .48*ref or h < .8*ref or abs(center[1]-point[1]) > ref:
            return None
        # Dải xanh nhòe phải nối với thân sáng có độ tương phản hai bên.
        axis = np.array([0., 1.])
        width = .39*ref
        yy = np.rint(center[1]+np.linspace(.72, 2.35, 14)*ref).astype(int)
        xx = np.rint(center[0]+np.array([-.85, 0., .85])*ref).astype(int)
        if yy[-1] >= hsv.shape[0] or xx[0] < 0 or xx[-1] >= hsv.shape[1]:
            return None
        strip = hsv[yy[:, None], xx]
        bright = strip[:, :, 2].astype(int)
        core = (strip[:, 1, 1] < 48) & (bright[:, 1] > 95)
        contrast = bright[:, 1, None]-bright[:, [0, 2]]
        clear = core & (contrast.min(1) > 12)
        # Khi đi qua tay hoặc tóc, một cạnh thân có thể tối hơn nền.
        blurred = (core & (np.abs(contrast).min(1) > 9)
                   & (contrast.max(1) > 15))
        if clear.sum() < 10 and not (w > .7*ref and core.sum() >= 11 and blurred.sum() >= 7):
            return None
    box, mask = _render(hsv, now, center, axis, ref, width, 2.35*ref, False).hit
    if held:
        mask[y+h:] = False
    else:
        # Chỉ hiển thị ô khi ảnh nhòe, không suy diễn mặt nạ.
        mask[:] = False
    return (box, mask), (hand[0], now, center+2.35*ref*axis, axis, ref, width) if held else None
