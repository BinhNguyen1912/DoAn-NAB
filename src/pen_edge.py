"""Xác minh bút nằm ngang qua màu nắp và phần thân thực sự còn trong ảnh."""
import cv2
import numpy as np


class PenEdge:
    def __init__(self, pen):
        self.pen = pen
        self.mode = None
        self.reset()

    def reset(self):
        self.previous = self.hit = self.verified = self.expires = None

    def observe_pair(self, box, now):
        self.reset()
        self.mode = False
        if box is not None:
            x, y, r, b = box
            if r-x > 3*(b-y):
                self.previous = now, np.array([(x+r)/2, (y+b)/2]), r-x

    def _horizontal(self, hsv, now, switch, prior):
        # Lật mép trái để cùng kiểm theo hướng nắp -> biên phải.
        h, w = hsv.shape[:2]
        depth = min(w//2, round(1.55*self.pen.length))
        level = int(max(88, .58*self.pen.cap_color[0]))
        hue = int(self.pen.hue)
        found = []
        for left in (False, True):
            roi = cv2.flip(hsv[:, :depth], 1) if left else hsv[:, w-depth:]
            ink = cv2.inRange(roi, (hue-12, 50, 60), (hue+12, 255, 255))
            vivid = cv2.inRange(roi, (hue-11, level, 65), (hue+11, 255, 255))
            opened = cv2.morphologyEx(vivid, cv2.MORPH_OPEN, np.ones((4, 9), np.uint8))
            for contour in cv2.findContours(opened, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
                x, y, width, height = cv2.boundingRect(contour)
                span = depth-x
                if (x < 1 or width < max(30, .19*self.pen.length) or width < 2.1*height
                        or height < 6 or width > .83*span or span > 4.2*width):
                    continue
                mid = y+height//2
                y0, y1 = max(0, mid-height), min(h, mid+height+1)
                strip = ink[y0:y1, x:]
                if strip.size == 0:
                    continue
                counts = (strip > 0).sum(axis=0)
                base = np.median(counts[:max(1, int(.6*width))])
                if base < .44*height or base < 6:
                    continue
                # Một đoạn thân phải mảnh hơn nắp, nằm cùng trục.
                thin = (counts >= 2) & (counts < .72*base)
                tail = counts[int(.65*width):]
                if thin[int(.65*width):].sum() < max(12, .135*span):
                    continue
                if np.count_nonzero(tail) < .52*len(tail):
                    continue
                occupied = np.flatnonzero(counts >= 2)
                end = int(occupied[-1])+1
                if end < .73*span or np.diff(occupied).max() > .24*end:
                    continue
                # Khi mất mốc, bắt buộc có đầu thứ hai sau đoạn thân hẹp.
                core = (vivid[y0:y1, x:x+end] > 0).sum(axis=0)
                second = np.flatnonzero(core >= max(5, .4*base))
                second = second[second >= max(width+6, .68*end)]
                paired = (len(second) >= max(10, .08*end)
                          and thin[int(.55*width):second[0]].sum() >= .10*end)

                ys, xs = np.nonzero(strip[:, :end])
                if len(xs) < 40:
                    continue
                slope, _, _, _ = np.linalg.lstsq(
                    np.column_stack((xs, np.ones(len(xs)))), ys, rcond=None)
                dy, start = slope
                if abs(dy) > .28 or abs(start+dy*end-mid+y0) > .84*height:
                    continue
                # Hạn chế các vùng áo, màn hình hoặc hai mảng màu khác trục.
                if np.percentile(abs(ys-dy*xs-start), 90) > .72*base:
                    continue
                if np.median(roi[y:y+height, x:x+width, 1][opened[y:y+height, x:x+width] > 0]) < .76*self.pen.cap_color[0]:
                    continue
                lo, hi = w-depth+x, w-depth+x+end
                if left:
                    lo, hi = w-hi, w-lo
                if not paired:
                    track = self.pen.cap_track
                    local = (track is not None and 0 <= now-track[0] < .14
                             and abs(track[1][1]-mid) <= height and lo-5 <= track[1][0] <= hi+5)
                    # Một mảnh dự đoán không tự gia hạn mốc xác minh.
                    verified = ((track is not None and 0 <= now-track[0] < .24)
                                or (self.pen.strong_at is not None and 0 <= now-self.pen.strong_at < .24))
                    if switch:
                        local = False
                        verified = self.verified is not None and 0 <= now-self.verified < .14
                    if not local and not (verified and prior and 0 <= now-prior[0] < .12
                                          and abs(prior[1][1]-mid) < height
                                          and abs(prior[1][0]-(lo+hi)/2) < .18*end):
                        continue
                top = min(y, round(y0+start+dy*end-base/2))
                bottom = max(y+height, round(y0+start+dy*end+base/2))
                found.append(((max(0, lo-3), max(0, top-3), min(w, hi+3), min(h, bottom+3)), paired))
        return found

    def check(self, frame, now, fresh, switch):
        if self.mode != switch:
            self.reset()
            self.mode = switch
        if not fresh:
            return self.hit if self.hit and self.previous[0] <= now < self.expires else None
        old = self.previous
        self.previous = self.hit = None
        if self.pen.cap_color is None or self.pen.band_ratio is not None or not 12 <= self.pen.hue < 168:
            return None
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        candidates = self._horizontal(hsv, now, switch, old)
        if switch:
            pairs = self.pen._aligned_pair(frame, hsv) or []
            if len(pairs) > 1:
                return None
            if pairs:
                points = pairs[0]
                pad = .08*np.linalg.norm(points[0]-points[1])
                low = np.floor(points.min(axis=0)-pad).astype(int)
                high = np.ceil(points.max(axis=0)+pad).astype(int)
                box = tuple(map(int, (*np.maximum(0, low), *np.minimum(frame.shape[1::-1], high))))
                if not candidates:
                    candidates.append((box, True))
                elif not (candidates[0][0][0] < points[:, 0].mean() < candidates[0][0][2]
                          and candidates[0][0][1] < points[:, 1].mean() < candidates[0][0][3]):
                    return None
        if len(candidates) != 1:
            return None
        box, paired = candidates[0]
        center = np.array(box).reshape(2, 2).mean(axis=0)
        length = max(box[2]-box[0], box[3]-box[1])
        self.previous = now, center, length
        if (old is None or not 0 < now-old[0] < .18 or not .6*old[2] < length < 1.6*old[2]
                or np.linalg.norm(center-old[1]) > .55*length):
            return None
        self.expires = now + .12
        if paired:
            self.verified = now
        elif switch:
            self.expires = min(self.expires, self.verified + .14)
        else:
            track = self.pen.cap_track
            stamps = (self.pen.strong_at, track[0] if track is not None else None)
            verified_at = max(s for s in stamps if s is not None and s <= now)
            self.expires = min(self.expires, verified_at + .24)
        x, y, r, b = box
        hue = int(self.pen.hue)
        mask = np.zeros(frame.shape[:2], bool)
        mask[y:b, x:r] = cv2.inRange(hsv[y:b, x:r], (hue-12, 50, 60), (hue+12, 255, 255)) > 0
        self.hit = box, mask
        return self.hit
