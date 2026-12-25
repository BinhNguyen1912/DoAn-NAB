"""Đo độc lập bút bi xanh trên ảnh hiện tại khi SAM2 lệch hoặc bút bị nhòe."""
import cv2
import numpy as np

from src.pen_ends import PenEnds


def _segments(hsv, hue, length, vivid=False):
    # Nối những phần đứt dọc theo ruột mực, giữ riêng hai bút gần nhau.
    color = cv2.inRange(hsv, (hue-17, 55 if vivid else 29, 42), (hue+17, 255, 255))
    clean = cv2.morphologyEx(color, cv2.MORPH_OPEN, np.ones((4, 3), np.uint8))
    close = clean if vivid else cv2.morphologyEx(clean, cv2.MORPH_CLOSE, np.ones((10, 3), np.uint8))
    parts = []
    for c in cv2.findContours(close, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(c)
        if not (.072*length <= h <= 1.28*length and 4 <= w <= .38*length):
            continue
        if cv2.contourArea(c) < .0016*length**2:
            continue
        parts.append((x+w/2, y, w, h))
    return color, parts


def measure(frame, hue, length, faces=()):
    """Hai đầu cùng màu, có dấu vết thân giữa, từ chối nhiều trục khả dĩ."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    color, parts = _segments(hsv, int(hue), length)
    points = _match(frame, hsv, length, faces, color, parts)
    if points is not None:
        return points
    # Khi lia qua mặt, ánh xanh trên nền nối liền nắp với vùng tối.
    # Tách lại hai đầu bằng màu đậm, vẫn đo thân bằng màu gốc.
    _, tips = _segments(hsv, int(hue), length, vivid=True)
    return _match(frame, hsv, length, faces, color, tips, vivid=True)


def _match(frame, hsv, length, faces, color, parts, vivid=False):
    if not parts or len(parts) > 10:
        return None
    out = []
    for x, y, w, h in parts:
        for u, v, width, height in parts:
            if v < y or (v == y and x != u):
                continue
            span = v+height-y
            clipped = v+height >= frame.shape[0]-4
            if not (.42 if clipped else .54)*length < span < 1.28*length or abs(u-x) > .36*span:
                continue
            if max(w, width) > .23*span or (v > y and y+h > v):
                continue
            if vivid and (clipped or v == y or min(h, height) < .12*span
                          or max(w, width) > .17*span or min(w, width) < .035*span):
                continue
            p = np.array([x, y+.13*span])
            q = np.array([u, y+.87*span])
            line = np.linspace(p, q, 21)
            gx = np.rint(line[:, :1]+np.arange(-3, 4)).astype(int)
            gy = np.rint(line[:, 1:]).astype(int)
            if gx.min() < 0 or gx.max() >= frame.shape[1]:
                continue
            samples = hsv[gy, gx]
            blue = color[gy, gx] > 0
            # Không ghép vệt ám xanh trên nền xám với bóng cạnh cửa.
            strong = (blue & (samples[..., 1] >= 64)).sum(1)
            if max(strong[:5].sum(), strong[-5:].sum()) < 5:
                continue
            # Không ghép nắp bút trắng với bóng xanh nhạt ở mép trên.
            if vivid or y <= 3 or max(w, width) > .16*span:
                ink = blue & (samples[..., 1] >= 55)
                if min(ink[:5].sum(), ink[-5:].sum()) < 8:
                    continue
            band = (blue & (samples[..., 1] >= 44)).sum(1) >= 3
            # Khi lia nhanh hai đầu nhòe thành dải ngắn và nhạt.
            moving = (not clipped and v > y and min(w, width) >= 6
                      and h >= .14*span and height >= .11*span and abs(u-x) <= .17*span)
            if moving:
                band = blue.sum(1) >= 2
            if band[:4].sum() < 2 or (not clipped and band[-4:].sum() < (1 if moving else 2)):
                continue
            if not any(all(not (a-4 <= tx <= a+b+4 and c-4 <= ty <= c+d+4)
                           for a, c, b, d in faces) for tx, ty in (p, q)):
                continue
            if v == y:
                # Một mảng liền phải có ruột nhạt hoặc hẹp hơn đầu bút.
                cols = np.arange(max(0, int(x-w/2)), min(frame.shape[1], int(x+w/2)))
                widths = (color[gy, cols] > 0).sum(1)
                sat = samples[:, :, 1].mean(1)
                if (np.median(widths[6:15]) >= .86*np.median(widths[:4])
                        and np.median(sat[6:15]) >= np.median(sat[:4])-14):
                    continue
            if vivid:
                # Hai mảng xanh rời trên nền ám xanh không đủ. Ruột phải
                # nổi bật so với nền hai bên trên nhiều lát cắt liên tiếp.
                margin = max(9, round(.10*span))
                mid = gx[6:15, 3]
                if mid.min() < margin or mid.max()+margin >= frame.shape[1]:
                    continue
                sides = hsv[gy[6:15], mid[:, None]+[-margin, margin], 1:].astype(int)
                core = samples[6:15, :, 1:].astype(int)
                darker = core[:, :, 1].min(1)+7 < sides[:, :, 1].mean(1)
                bluer = core[:, :, 0].max(1) > sides[:, :, 0].mean(1)+12
                if (darker | bluer).sum() < 4:
                    continue
            inside = blue[5:16].sum(1)
            if moving and (inside >= 2).sum() < 4:
                # Vệt tối dọc ruột bút, so với nền hai phía.
                offset = max(10, round(.105*span))
                mid = gx[5:16, 3]
                if mid.min() < offset or mid.max()+offset >= frame.shape[1]:
                    continue
                edges = hsv[gy[5:16], mid[:, None]+[-offset, offset], 2]
                if ((samples[5:16, :, 2].min(1).astype(int)+7 < edges.mean(1)).sum() < 6
                        and not PenEnds._body(frame, (p, q))):
                    continue
            elif (inside >= 2).sum() < 4:
                if not PenEnds._body(frame, (p, q)) or min(h, height) < .082*length:
                    continue
            if any(abs(ox-x) > .38*span and abs(ox-u) > .38*span and oh > .33*span
                   for ox, _, _, oh in parts):
                continue
            out.append(np.array([p, q]))
    if not out:
        return None
    best = max(out, key=lambda a: a[1, 1]-a[0, 1])
    if any(np.linalg.norm(pair-best, axis=1).max() > .20*length for pair in out):
        return None
    return best


class InkPair:
    def __init__(self):
        self.clear()

    def clear(self):
        self.at = self.points = self.pending = self.recovered = None

    def observe(self, box, now):
        self.clear()
        if box:
            x, y, r, b = box
            if b-y > 1.8*(r-x):
                self.at = now
                self.points = np.array([[(x+r)/2, y+.18*(b-y)], [(x+r)/2, b-.18*(b-y)]])

    def recover(self, ends, frame, now, fresh, faces):
        if not 101 <= ends.hue <= 128 or ends.band_ratio is not None:
            return None
        if not fresh:
            if self.recovered is not None and 0 <= now-self.at < .085 and self.recovered[0] == tuple(map(tuple, faces)):
                return self.recovered[1]
            return None
        self.recovered = None
        points = measure(frame, ends.hue, ends.length, faces)
        prev, self.pending = self.pending, None
        if points is None:
            return None
        recent = self.at is not None and 0 <= now-self.at < .23
        if not (recent and np.linalg.norm(points-self.points, axis=1).max() < .83*ends.length):
            self.pending = now, points
            if not (prev and 0 < now-prev[0] < .15
                    and np.linalg.norm(points-prev[1], axis=1).max() < .42*ends.length):
                return None
        box = ends._box(frame, points)
        if not box:
            return None
        x, y, r, b = box
        mask = np.zeros(frame.shape[:2], bool)
        hsv = cv2.cvtColor(frame[y:b, x:r], cv2.COLOR_BGR2HSV)
        hue = int(ends.hue)
        mask[y:b, x:r] = cv2.inRange(hsv, (hue-17, 29, 42), (hue+17, 255, 255)) > 0
        for fx, fy, fw, fh in faces:
            mask[max(0, int(fy)):int(np.ceil(fy+fh)), max(0, int(fx)):int(np.ceil(fx+fw))] = False
        if not mask.any():
            return None
        self.at, self.points = now, points
        self.recovered = tuple(map(tuple, faces)), (box, mask)
        return box, mask
