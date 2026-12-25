"""Xác minh vật sáng, gọn có đường phân cách nắp. Không cập nhật mẫu từ vật thay thế."""
import cv2
import numpy as np


def _seam(gray):
    """Tìm rãnh tối dài, hai phía sáng. Dùng nhiều độ nghiêng trên ảnh nhỏ."""
    g = cv2.resize(gray, (40, 32), interpolation=cv2.INTER_AREA).astype(np.int16)
    x = np.arange(5, 35)
    y = np.arange(6, 26)[:, None] + np.rint(
        np.arange(-4, 5, 2)[:, None, None] * (x - 20) / 15
    ).astype(int)
    y = np.clip(y, 4, 27)
    dip = np.minimum(g[y - 4, x], g[y + 4, x]) - g[y, x]
    return (dip > 7).sum(axis=2).max() >= 13


class CompactCase:
    def __init__(self, selection):
        self.last = tuple(selection)
        x, y, r, b = self.last
        self.aspect = (r - x) / (b - y)
        self.pending = None
        self.seen = None
        self.hit = None
        self.lid_ready = False
        self.started = False
        self.span = 0
        self.verified = None
        self.reason = 'case_wait'

    @classmethod
    def create(cls, patch, selection):
        h, w = patch.shape[:2]
        if min(w, h) < 32 or not .78 <= w / h <= 1.62:
            return None
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        if cv2.inRange(hsv, (0, 0, 185), (180, 48, 255)).mean() < 170:
            return None
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
        if _seam(gray) and cv2.Canny(gray, 50, 110).mean() < 15:
            return cls(selection)
        return None

    @staticmethod
    def _near(a, b):
        x, y, r, t = a
        u, v, p, q = b
        size = max(r - x, t - y)
        return (.48 * size <= max(p - u, q - v) <= 1.75 * size
                and np.hypot(x + r - u - p, y + t - v - q) < 1.85 * size)

    def _find(self, frame, recent, continuous, now):
        height, width = frame.shape[:2]
        small = cv2.resize(frame, (width//2, height//2))
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        candidates = []
        panel_nearby = False
        for level in ((211, 232, 189, 173) if recent else (211, 232, 185)):
            if level == 185 and not candidates:
                break
            mask = cv2.inRange(hsv, (0, 0, level), (180, 39, 255))
            closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
            for contour in cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
                x, y, w, h = cv2.boundingRect(contour)
                if min(w, h) < 7 or max(w, h) < 19:
                    continue
                box = (2*x, 2*y, 2*(x+w), 2*(y+h))
                near = recent and self._near(self.last, box)
                # Mảnh sáng sát biên không đủ để nhận lại sau mất dấu.
                vertical = x == 0 or x+w == gray.shape[1]
                horizontal = y == 0 or y+h == gray.shape[0]
                if (vertical or horizontal) and not (near and continuous):
                    continue
                if near and max(w, h)*2 < .56*self.span:
                    continue
                fast = False
                if (recent and not near and now - self.seen < .48
                        and .70*self.span < max(w,h)*2 < 1.45*self.span):
                    distance = np.hypot(x*2+w-(self.last[0]+self.last[2])/2,
                                        y*2+h-(self.last[1]+self.last[3])/2)
                    fast = continuous and 1.4*self.span <= distance < 1.95*self.span
                    near = fast or distance < 1.4*self.span
                if not self.started and not self._near(self.last, box):
                    continue
                if level in (173, 189) and not near:
                    continue
                if not (.81 <= w/h <= 1.76 or near and .45 <= w/h <= 3.6):
                    continue
                fill = cv2.contourArea(contour) / (w*h)
                if fill < (.33 if near and continuous else .42 if near else .62):
                    continue
                # Màn hình điều khiển lóe sáng có thể là một mảng vuông
                # nhưng phần vỏ cùng màu còn kéo dài ngay bên dưới.
                if level == 232:
                    col = hsv[:, x+w//5:x+w-w//5]
                    pad = max(4, w//3)
                    above = col[max(0, y-pad):y]
                    below = col[y+h:y+h+pad]
                    if any(len(strip) and cv2.inRange(strip, (0, 0, 166), (180, 66, 255)).mean() > 105
                           for strip in (above, below)):
                        continue
                roi = gray[y:y+h, x:x+w]
                # Cạnh hộp khi xoay vẫn có rãnh mảnh. Một mảng tối rộng
                # bên trong vỏ dài giống LCD, không dùng để xác nhận nắp.
                if near and w/h < .81:
                    inner = roi[h//12:-max(1, h//12), w//5:w-w//5]
                    if ((inner < 150).mean(axis=1) > .8).sum() > .15*h:
                        panel_nearby = True
                        continue
                if cv2.Canny(cv2.resize(roi, (48, 40)), 55, 115)[6:-6, 7:-7].mean() > (47 if near and continuous else 34):
                    continue
                seam = _seam(roi) or _seam(roi.T)
                if fast and not seam:
                    continue
                if not near and (not .81 <= w/h <= 1.65 or not seam):
                    continue
                if near and not continuous and not seam and .92 <= w/h < 1.65 and fill < .50:
                    continue
                score = 2*near + int(seam) + fill - abs(w/h - self.aspect)*.16
                if near and not seam:
                    # Không để một mảng trắng tiếp tục gia hạn danh tính vô hạn.
                    # Phần vỏ còn lộ dưới tay thường dẹt hơn hộp nguyên vẹn.
                    limit = 2.5 if w/h > 1.65 else .8
                    if self.verified is None or now - self.verified > limit:
                        continue
                # Ngưỡng thấp chỉ dùng để phát hiện vật thứ hai khi tìm lại.
                candidates.append((score if level != 185 else -1., box, seam))
            if candidates and recent:
                break
        if candidates:
            # Sau khi mất dấu, không tự chọn một trong hai vật tương đương.
            candidates.sort(reverse=True)
            best, first, _ = candidates[0]
            for score, other, _ in candidates[1:]:
                # Một vật có thể xuất hiện ở nhiều ngưỡng sáng.
                if not self._near(first, other) and (not recent or best - score < .2):
                    return None
            _, box, verified = candidates[0]
            x, y, r, b = (i//2 for i in box)
            self.lid_ready = _seam(gray[y:b, x:r])
            if verified:
                self.verified = now
            return self._shell(hsv, self._trim_streak(hsv, box))
        if panel_nearby:
            self.verified = None
            return None
        edge = self._edge_return(hsv, gray, now)
        if edge is not None:
            self.lid_ready = True
            self.verified = now
            return edge
        if continuous and self.verified is not None and now - self.verified <= .5:
            partial = self._partial(hsv)
            if partial is not None:
                return partial
        if continuous and self.verified is not None and now - self.verified <= 1.6:
            return self._lid(gray, hsv)

    def _edge_return(self, hsv, gray, now):
        # Chỉ tìm quanh mép bên vừa rời. Nắp thường sáng hơn thân.
        if self.seen is None or not 0 <= now-self.seen <= 3 or self.span < 32:
            return None
        x, y, r, b = self.last
        height, width = gray.shape
        if min(x, width*2-r) > .45*self.span:
            return None
        span = self.span/2
        left = x < width*2-r
        u = 0 if left else max(0, width-round(2.5*span))
        end = min(width, round(2.5*span)) if left else width
        mid = (y+b)//4
        top = max(0, mid-round(1.4*span))
        patch = hsv[top:mid+round(1.4*span), u:end]
        mask = cv2.inRange(patch, (0, 0, 189), (180, 39, 255))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        found = []
        for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            a, c, w, h = cv2.boundingRect(contour)
            if (c == 0 or c+h == len(mask) or (a == 0 and u > 0)
                    or (a+w == end-u and end < width)
                    or not .55*span < h < 1.55*span or not .65 <= w/h <= 1.65
                    or cv2.contourArea(contour) < .60*w*h):
                continue
            a += u
            c += top
            roi = gray[c:c+h, a:a+w]
            # LCD của điều khiển bị cắt mép rộng hơn rãnh nắp.
            inner = roi[:, w//5:w-w//5]
            if ((inner < 150).mean(axis=1) > .8).sum() > .10*h:
                continue
            if (roi > 210).mean() < .12 or (roi < 150).mean() > .25 or not _seam(roi):
                continue
            if cv2.Canny(cv2.resize(roi, (48, 40)), 55, 115)[6:-6, 7:-7].mean() > 34:
                continue
            found.append((2*a, 2*c, 2*(a+w), 2*(c+h)))
        if len(found) == 1:
            return found[0]

    @staticmethod
    def _trim_streak(hsv, box):
        # Mờ chuyển động nối vỏ với vệt sáng dài. Đo bề rộng phần đặc.
        x, y, r, b = (i//2 for i in box)
        if b-y >= .50*(r-x):
            return box
        roi = hsv[y:b, x:r]
        cols = cv2.inRange(roi, (0, 0, 175), (180, 45, 255)).mean(axis=0)
        strong = np.flatnonzero(cols > 125)
        if len(strong) >= .45*(r-x) and strong[-1]-strong[0] < .88*(r-x):
            return 2*int(x+strong[0]), box[1], 2*int(x+strong[-1]+1), box[3]
        return box

    def _partial(self, hsv):
        # Các ngón tay chia vỏ thành nhiều mảnh sáng. Chỉ ghép sát vị trí vừa thấy.
        x, y, r, b = self.last
        cx, cy = (x+r)//4, (y+b)//4
        span = self.span/2
        pad = round(.85*span)
        left, top = max(0, cx-pad), max(0, cy-pad)
        roi = hsv[top:cy+pad, left:cx+pad]
        if not roi.size or span < 16:
            return None
        m = cv2.inRange(roi, (0, 0, 175), (180, 37, 255))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        u, v, w, h = cv2.boundingRect(m)
        if not .42*span < max(w,h) <= 1.22*span or min(w,h) < .19*span:
            return None
        if cv2.countNonZero(m) < .05*span**2:
            return None
        x, y = u+left, v+top
        box = (2*x, 2*y, 2*(x+w), 2*(y+h))
        if x == 0 or y == 0 or x+w >= hsv.shape[1] or y+h >= hsv.shape[0]:
            return None
        return box if self._near(self.last, box) else None

    @staticmethod
    def _shell(hsv, box):
        # Nắp sáng hơn thân. Đo lại dải trung tính ngay hai bên đường ghép.
        left, top, right, bottom = (i//2 for i in box)
        w, h = right-left, bottom-top
        if h >= .73*w:
            return box
        extent = round(1.12*w)
        start = max(0, bottom-extent)
        roi = hsv[start:top+extent, left+w//6:right-w//6]
        # Ưu tiên thân sáng trước để tránh ghép nhầm tường xám sát nắp.
        for level in (184, 163):
            expanded = CompactCase._shell_rows(roi, level, start, top, h, w, box)
            if expanded is not None:
                return expanded
        return box

    @staticmethod
    def _shell_rows(roi, level, start, top, h, w, box):
        light = cv2.inRange(roi, (0, 0, level), (180, 50, 255))
        rows = (light.mean(axis=1) > 125).astype(np.uint8)
        k = max(3, round(w*.18) | 1)
        filled = cv2.morphologyEx(rows[:, None], cv2.MORPH_CLOSE, np.ones((k, 1), np.uint8),
                                  borderType=cv2.BORDER_CONSTANT, borderValue=0).ravel()
        for profile in (rows, filled):
            changes = np.flatnonzero(np.diff(np.r_[0, profile, 0]))
            for y, end in changes.reshape(-1, 2):
                if y+start <= top+h//2 < end+start and .60*w <= end-y <= 1.15*w:
                    return box[0], min(box[1], 2*int(y+start)), box[2], max(box[3], 2*int(end+start))
        return None

    def _lid(self, gray, hsv):
        # Hai vật chạm nhau: tách theo đường nắp có hai phía sáng.
        x, y, r, b = self.last
        width = (r-x)/2
        u, v = (x+r)/4, (y+b)/4
        left, top = max(0, int(u-width)), max(0, int(v-width))
        roi = gray[top:int(v+width), left:int(u+width)].astype(np.int16)
        offset = max(4, int(width*.10))
        if roi.shape[0] <= 2*offset or not roi.size:
            return None
        line = np.minimum(roi[:-2*offset], roi[2*offset:])
        dark = (line > 204) & (line - roi[offset:-offset] > 15)
        sat = hsv[top:int(v+width), left:int(u+width), 1]
        dark &= np.maximum(sat[:-2*offset], sat[2*offset:]) <= 48
        contours = cv2.findContours(dark.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
        for contour in sorted(contours, key=cv2.contourArea, reverse=True):
            a, c, w, h = cv2.boundingRect(contour)
            if not .36*width < w < 1.3*width or h > .72*w:
                continue
            cx, cy = left+a+w/2, top+c+offset+h/2+w*.12
            if np.hypot(cx-u, cy-v) > .62*width:
                continue
            if not self.lid_ready and np.hypot(cx-u, cy-v) > .46*width:
                continue
            lo, hi = int(cx-.24*width), int(cx+.24*width)
            below = gray[int(cy+.55*width):int(cy+.92*width), max(0,lo):hi]
            if below.size and (below > 201).mean() > .60:
                continue
            # Khi bị che, chiều dài phần rãnh nhìn thấy không phải bề rộng hộp.
            size = width
            return (max(0, int(2*cx-size)), max(0, int(2*cy-.85*size)),
                    min(gray.shape[1]*2, int(2*cx+size)), min(gray.shape[0]*2, int(2*cy+.85*size)))

    def _occluded(self, frame, box):
        # Tay có thể tách vỏ thành nhiều vùng rời. Chỉ thêm vùng xám
        # nhỏ còn tiếp giáp bên cạnh, có điểm sáng trên chính ảnh này.
        size = int(self.span)
        x, y, r, b = box or self.last
        cx, cy = (x+r)//2, (y+b)//2
        left, top = max(0, cx-size), max(0, cy-size)
        roi = frame[top:cy+size, left:cx+size]
        if not roi.size or size < 36:
            return box
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        # Chỉ dùng mảnh thay thế khi có vùng màu da lân cận. Không
        # khởi tạo lại từ một đốm sáng đơn độc trên nền trung tính.
        if box is None and cv2.countNonZero(cv2.inRange(
                hsv, (0, 42, 70), (24, 195, 255))) < .12*size*size:
            return None
        neutral = cv2.inRange(hsv, (0, 0, 132), (180, 36, 255))
        neutral = cv2.morphologyEx(neutral, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        pieces = []
        for c in cv2.findContours(neutral, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            u, v, w, h = cv2.boundingRect(c)
            if (u == 0 or v == 0 or u+w == roi.shape[1] or v+h == roi.shape[0]
                    or max(w,h) > 1.15*size or cv2.contourArea(c) < .024*size*size):
                continue
            px, py = u+left, v+top
            if np.hypot(px+w/2-cx, py+h/2-cy) > .68*size:
                continue
            if box is None and cv2.countNonZero(cv2.inRange(
                    hsv[v:v+h, u:u+w], (0, 0, 178), (180, 36, 255))) < .035*size*size:
                continue
            pieces.append((px,py,px+w,py+h))
        out = box
        for piece in pieces:
            if out is None:
                out = piece
                continue
            u,v,p,q = piece
            x,y,r,b = out
            if max(u-r, v-b, x-p, y-q) > .23*size:
                continue
            merged = min(x,u), min(y,v), max(r,p), max(b,q)
            if max(merged[2]-merged[0], merged[3]-merged[1]) <= 1.17*size:
                out = merged
        return out if out and self._near(self.last, out) else box

    def update(self, frame, now, fresh, blocked):
        if blocked or min(frame.shape[:2]) < 32:
            self.verified = self.seen = self.pending = self.hit = None
            self.reason = 'blocked'
            return None
        # Ảnh lặp không được tính thêm một lần xác nhận.
        if not fresh:
            if self.seen is None or not 0 <= now - self.seen <= .2:
                self.hit = None
                self.reason = 'case_missing'
            return self.hit
        # Sau che ngắn chỉ mở rộng tìm kiếm gần vị trí cũ. Không giữ
        # nguyên hộp trên ảnh mới khi không có bằng chứng trực tiếp.
        recent = self.seen is not None and 0 <= now - self.seen <= .85
        # Sau ảnh trống ở mép, không áp dụng đặc quyền bám liên tục
        # cho vật vừa đi vào, kể cả khi hai ảnh chỉ cách nhau vài ms.
        if self.hit is None and min(self.last[0], frame.shape[1]-self.last[2]) <= .45*self.span:
            recent = False
        box = self._find(frame, recent, recent and now - self.seen <= .17, now)
        if (recent and now-self.seen < .16 and self.verified is not None
                and now-self.verified < .55 and (box is None or
                    max(box[2]-box[0], box[3]-box[1]) < .75*self.span)):
            box = self._occluded(frame, box)
        self.hit = None
        if box is None:
            self.pending = None
            self.reason = 'case_missing'
        elif (recent and now - self.seen <= .18 and self._near(self.last, box) or
              self.pending and 0 < now - self.pending[0] <= .2 and self._near(self.pending[1], box)):
            length = max(box[2]-box[0], box[3]-box[1])
            self.span = max(.95*self.span, length) if recent else length
            self.started = True
            self.last = self.hit = box
            self.seen = now
            self.pending = None
            self.reason = 'case_match'
        else:
            self.reason = 'case_confirm'
            self.pending = now, box
        return self.hit
