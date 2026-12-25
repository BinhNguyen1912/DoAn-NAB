"""Chức năng: bù trễ hiển thị webcam bằng LK trên các ảnh gần nhất.
Input: ảnh gốc của bước AI, kết quả và các khung hình đang hiển thị.
Output: bản sao kết quả đã dịch hoặc ẩn.
Lưu ý: không ghi ngược dự đoán vào bộ nhớ mô hình.
"""
from collections import deque
from copy import copy
from dataclasses import replace
import time

import cv2
import numpy as np

from src.light_tracker import LkBoxTracker
from src.live_pipeline import UploadIdentityGuard
from src.motion_search import _colors
from src.panel_tracker import PanelTracker
from src.panel_visible import VisibleKeys
from src.label_bottle import LabelBottle
from src.capped_pen import CappedPen
from src.pen_continuation import PenContinuation
from src.panel_backlit import CalibratedPanel
from src.adaptive_panel import AdaptivePanel
from src.ink_pair import InkPair
from src.marker_measure import measure_marker
from src.pen_ends import MotionRates, PenEnds
from src.pen_edge import PenEdge
from src.slender_target import SlenderTarget


class ColorPatch:
    """Dấu màu nổi bật bên trong ô chọn, không dùng cho vật gần như xám."""

    def __init__(self, patch):
        self.anchor = None
        h, w = patch.shape[:2]
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        core = hsv[h // 5:h - h // 5, w // 5:w - w // 5]
        pixels = core[core[:, :, 1] >= 45]
        if len(pixels) < 0.25 * core.shape[0] * core.shape[1]:
            return
        hue = np.bincount(pixels[:, 0] // 10, minlength=18).argmax() * 10 + 5
        self.hue = int(hue)
        delta = np.abs(pixels[:, 0].astype(int) - self.hue)
        if np.mean(np.minimum(delta, 180 - delta) <= 17) < 0.6:
            return
        self.kernel = np.ones((7, max(7, min(35, w // 2)) | 1), np.uint8)
        matches = self.regions(hsv)
        if not matches:
            return
        x, y, a, b, area = max(matches, key=lambda row: row[4])
        if area < 0.15 * w * h or min(a, b) < 8:
            return
        self.anchor = (x, y, a, b, area, w, h)

    def regions(self, hsv):
        distance = cv2.absdiff(hsv[:, :, 0], self.hue)
        mask = ((distance <= 17) | (distance >= 163)) & (hsv[:, :, 1] >= 38)
        mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, self.kernel)
        return cv2.connectedComponentsWithStats(mask)[2][1:].tolist()

    def locate(self, frame, previous, reference):
        if self.anchor is None:
            return None
        x, y, a, b, area, w, h = self.anchor
        left, top, right, bottom = previous
        height, width = frame.shape[:2]
        candidates = []
        for u, v, tw, th, size in self.regions(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)):
            scale = th / b
            if not (0.6 <= scale <= 1.55 and 0.38 <= tw / a / scale <= 1.85
                    and 0.30 <= size / area / scale**2 <= 1.9):
                continue
            cx = u + tw / 2 + (w / 2 - x - a / 2) * scale
            cy = v + th / 2 + (h / 2 - y - b / 2) * scale
            if np.hypot(cx - (left + right) / 2, cy - (top + bottom) / 2) > max(w, h) * 0.80:
                continue
            hw, hh = max(tw, w * scale) / 2, h * scale / 2
            box = (max(0, round(cx - hw)), max(0, round(cy - hh)),
                   min(width - 1, round(cx + hw)), min(height - 1, round(cy + hh)))
            x1, y1, x2, y2 = box
            if (x2 - x1 >= hw * 1.6 and y2 - y1 >= hh * 1.6
                    and reference @ _colors(frame[y1:y2, x1:x2]) >= 0.48):
                candidates.append(box)
        return candidates[0] if len(candidates) == 1 else None


class MotionOverlay:
    def __init__(self, selection, frame=None):
        self.selection = selection
        self.guard = UploadIdentityGuard(frame, None, selection) if frame is not None else None
        self.history = deque(maxlen=24)
        self.step = None
        self.flow = None
        self.cached = None
        self.reason = None
        self.views = deque(maxlen=3)
        self.trusted_at = None
        self.last_seen = None
        self.reference = None
        self.marker = None
        self.visible_keys = VisibleKeys()
        self.resume_hand = None
        self.face_pending = None
        self.continuation = PenContinuation()
        self.capped = self.bottle = self.pen_warning = None
        self.pen_probe = self.pen_probe_start = None
        self.panel = None
        self.backlit = None
        self.keypad = None
        self.panel_probe = None
        self.case = None
        self.shaded = None
        self.edge = self.ends = None
        self.ink = InkPair()
        self.marker_anchor = None
        self.rates = MotionRates()
        self.slender = None
        self._last_image = None
        self._image_seq = None
        self.last_learned = None
        if frame is not None:
            self._reference(frame)

    def _reference(self, frame):
        x, y, r, b = map(int, self.selection)
        patch = frame[max(y, 0):b, max(x, 0):r]
        if min(patch.shape[:2]) >= 12:
            self.reference = _colors(patch)
            self.marker = ColorPatch(patch)
            hue = self.marker.hue if self.marker.anchor is not None else None
            self.bottle = LabelBottle.create(patch, self.selection)
            if self.bottle is not None:
                print(f'[motion] tracker={self.tracker_name}', flush=True)
                return
            self.panel = PanelTracker.create(patch)
            if self.panel is not None:
                mode = 'dựa vào bàn phím khi LCD sáng' if self.panel.glared else 'mẫu màn hình và bàn phím'
                # Dùng chung phục hồi cục bộ, giữ nguyên màu và kích thước ảnh gốc.
                self.panel = CalibratedPanel(self.panel, (0, 0, 0), 1.0)
                print(f'[motion] tracker={self.tracker_name} Điều khiển nhiều phím — {mode}', flush=True)
                return
            self.ends = PenEnds.create(patch, self.selection)
            if self.ends is not None:
                self.edge = PenEdge(self.ends)
            if self.ends is None:
                self.slender = SlenderTarget.create(patch, hue)
                if self.slender is None or (self.slender.hue is None and self.slender.cap_color is None):
                    self.capped = CappedPen.create(patch, self.selection)
                    if self.capped is not None:
                        self.slender = None
                        print(f'[motion] tracker={self.tracker_name}', flush=True)
                        return
                if self.slender is None:
                    self.backlit = AdaptivePanel.create(patch, self.selection)
                    if self.backlit is not None:
                        self.backlit.seed(frame)
                    else:
                        self.panel = CalibratedPanel.create(frame, self.selection)
                        if self.panel is not None:
                            print("[motion] Đã căn bảng phím và hiệu chỉnh màu theo ô chọn", flush=True)

            if all(t is None for t in (self.panel, self.ends, self.slender, self.backlit)):
                from src.compact_case import CompactCase
                self.case = CompactCase.create(patch, self.selection)

                if self.case is None:
                    from src.shaded_case import ShadedCase
                    self.shaded = ShadedCase.create(patch, self.selection)
                    if self.shaded is None:
                        self.panel_probe = AdaptivePanel.probe_selection(frame, patch, self.selection)
                        if self.panel_probe is None:
                            from src.panel_keypad import Keypad
                            self.keypad = Keypad.create(patch)
            if self.tracker_name == "generic" and self.panel_probe is None:
                self.pen_probe = CappedPen.probe_selection(patch, self.selection)
                if self.pen_probe is None:
                    self.bottle = LabelBottle.off_center(patch, self.selection)
        print(f'[motion] tracker={self.tracker_name}', flush=True)

    @property
    def tracker_name(self):
        if self.keypad is not None:
            return "Keypad" if self.keypad.active else "KeypadPending"
        for tracker in (self.capped, self.bottle, self.panel, self.ends, self.slender, self.backlit, self.case, self.shaded):
            if tracker is not None:
                return type(tracker).__name__
        return 'generic'

    def observe(self, seq, frame):
        if not self.history or self.history[-1][0] != seq:
            self.history.append((seq, cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)))

    def _hide(self, result, reason):
        self.failure = reason
        self.flow = None
        if self.guard is not None:
            self.guard.missing = True
        self.cached = replace(result, bbox=(0, 0, 0, 0), mask=None)
        return self.cached

    def _nearby(self, gray):
        """LK thiếu điểm nhất quán: chỉ tìm mẫu rõ nét sát ô của ảnh trước."""
        x, y, w, h = self.box
        if (min(w, h) < 12 or min(x, y) < 0
                or x + w > gray.shape[1] or y + h > gray.shape[0]):
            return None
        patch = self.previous_gray[y:y + h, x:x + w]
        if patch.std() < 12:
            return None
        left, top = max(0, x - 35), max(0, y - 35)
        roi = gray[top:y + h + 35, left:x + w + 35]
        scores = cv2.matchTemplate(roi, patch, cv2.TM_CCOEFF_NORMED)
        _, peak, _, (u, v) = cv2.minMaxLoc(scores)
        if peak < 0.80:
            return None
        box = (left + u, top + v, w, h)
        self.flow.reset(gray, box)
        return box

    def _bridge(self, frame):
        """Chỉ nối khoảng trống bằng bằng chứng mới trên ảnh hiện tại."""
        x, y, r, b = self.last_seen
        h, w = frame.shape[:2]
        pad = max(32, min(130, max(r - x, b - y) // 2))
        left, top = max(0, x - pad), max(0, y - pad)
        roi = frame[top:b + pad, left:r + pad]
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        best = None
        for template, colors in reversed(self.views):
            th, tw = template.shape
            if th > small.shape[0] or tw > small.shape[1]:
                continue
            scores = cv2.matchTemplate(small, template, cv2.TM_CCOEFF_NORMED)
            _, peak, _, (u, v) = cv2.minMaxLoc(scores)
            if peak < 0.69:
                continue
            u, v = left + 2 * u, top + 2 * v
            box = (u, v, min(w - 1, u + 2 * tw), min(h - 1, v + 2 * th))
            current = _colors(frame[v:box[3], u:box[2]])
            similarity = float(colors @ current)
            if similarity < 0.76 or self.reference @ current < 0.58:
                continue
            score = peak + similarity
            if best is None or score > best[0]:
                best = score, box
        return best[1] if best else None

    @staticmethod
    def _recent_model(stamp, now, limit=.15):
        # Webcam ghi perf_counter ở đầu suy luận. Upload dùng thời gian video.
        started = getattr(stamp, "started_at_ms", None)
        if started is not None:
            return 0 <= time.perf_counter() * 1000 - started <= limit*1000
        return 0 <= now - stamp.computed_at <= limit

    def _face_measurement_ready(self, stamp, frame, now):
        if not self.history or not getattr(stamp, "faces", ()):
            return False
        seq = self.history[-1][0]
        h, w = frame.shape[:2]
        return (stamp.face_seq is not None and stamp.input_frame is not None
                and stamp.input_frame.shape == frame.shape
                and 0 <= stamp.face_seq <= stamp.input_seq <= seq <= stamp.face_seq+12
                and self._recent_model(stamp, now, .35)
                and all(np.isfinite((x, y, fw, fh)).all() and 0 < fw <= w and 0 < fh <= h
                        and -.15*fw <= x <= w-.85*fw and -.15*fh <= y <= h-.85*fh
                        for x, y, fw, fh in stamp.faces))

    def _off_face_pen(self, stamp, frame, now, fresh):
        """Đo lại bút độc lập. Chỉ chấp nhận khi ô mới tách khỏi mọi mặt."""
        pending, self.face_pending = self.face_pending, None
        self.resume_hand = None
        if (not self._face_measurement_ready(stamp, frame, now)
                or self.capped.conflict is not None or self.capped.confirmed is None
                or not now >= self.capped.confirmed):
            return None
        seq = self.history[-1][0]
        # Thử trên bản sao để ứng viên trên mặt không thay đổi vị trí hay mẫu bút.
        trial = copy(self.capped)
        trial.assist = trial.recovery = trial.rescue = None
        trial.adaptive = None
        trial.model_hint = None
        recovering = trial.last is None or now-trial.confirmed >= .18
        pose = trial.hand_pose
        # Chỉ tiếp tục đoạn đã đo dưới tay. Không tìm lại từ một thân trắng xa lạ.
        under_hand = pose is not None and pose[1] > pose[0] and 0 <= now-pose[1] <= .38
        if recovering and not fresh and not under_hand:
            if pending and 0 <= now-pending[0] < .18:
                self.face_pending = pending
            return None
        if under_hand:
            hit = trial.update(frame, now, fresh, False)
            if not hit and trial.hand_pose is not None and trial.conflict is None and trial.pending is None:
                # Chỉ giữ vùng tìm cũ qua một nhịp trống. Không gia hạn hay hiện lại ô cũ.
                self.resume_hand = pose
            under_hand = (hit is not None and trial.hand_pose is not None and trial.conflict is None
                          and not trial.warning_ok and trial.body_hit == trial.hand_pose[1])
            if not under_hand and recovering:
                return None
        else:
            hit = trial.probe_return(frame, now) if recovering else trial.update(frame, now, fresh, False)
        if not under_hand:
            if (not hit or trial.last is None or trial.bridged or not trial.warning_ok
                    or trial.last[4] < 1.8 or trial.conflict is not None
                    or (fresh and trial.confirmed != now)
                    or (not fresh and self.capped.confirmed != trial.last[0])):
                return None
        x, y, right, bottom = hit[0]
        h, w = frame.shape[:2]
        overlaps = False
        for face in stamp.faces:
            fx, fy, fw, fh = face
            pad = .06*max(fw, fh)
            if right > fx-pad and x < fx+fw+pad and bottom > fy-pad and y < fy+fh+pad:
                overlaps = True
        if overlaps:
            # Bỏ phép đo trên mặt, không cập nhật hay gia hạn tư thế cũ.
            if under_hand:
                self.resume_hand = pose
            return None
        if recovering and not under_hand:
            # Giữa hai ảnh mới ngoài mặt chỉ giữ vị trí, kích thước và hướng.
            _, center, size, axis, _ = trial.last
            if not (pending and 0 < now-pending[0] < .18 and seq > pending[1]
                    and np.linalg.norm(center-pending[2]) < size
                    and .72 < size/pending[3] < 1.35 and axis @ pending[4] > .7):
                self.face_pending = now, seq, center, size, axis
                return None
        self.capped = trial
        return hit

    def project(self, stamp, frame, blocked=False, now=None, *, model_switch=False):
        now = time.monotonic() if now is None else now
        if self.reference is None and stamp.input_frame is not None:
            self._reference(stamp.input_frame)
        face_block = getattr(stamp, "bam_mat", False)
        if self.bottle is not None:
            fresh = self.rates.update(frame, stamp.seq, now)
            self.step = stamp.seq
            paused = (blocked or face_block or model_switch or stamp.input_frame is None
                      or stamp.input_frame.shape != frame.shape or not self.history
                      or not 0 <= self.history[-1][0] - stamp.input_seq <= 30)
            box = self.bottle.update(frame, now, fresh, paused)
            self.reason = 'blocked' if paused else 'label_match' if box else 'label_missing'
            mask = self.bottle.evidence(frame, box) if box else None
            return replace(stamp.result, bbox=box or (0, 0, 0, 0), mask=mask)
        if (self.step is None and self.tracker_name == "generic" and self.pen_probe is None
                and self.panel_probe is None and not (blocked or model_switch or face_block)
                and stamp.input_frame is not None and stamp.input_frame.shape == frame.shape
                and self._recent_model(stamp, now, .45)):
            self.pen_probe = CappedPen.probe_motion(stamp.input_frame, self.selection, stamp.result)
        # Không mượn mask hay vị trí của mô hình khi mô hình bám mặt.
        shown = self._project(stamp, frame, blocked or face_block or (model_switch and self.ends is not None))
        self.reason = None if shown.mask is not None else self.failure
        fresh = self.rates.update(frame, stamp.seq, now)
        if self.keypad is not None:
            paused = blocked or face_block or model_switch or self.reason == 'stale'
            active = self.keypad.active
            pts = self.keypad.update(frame, now, fresh, paused)
            if not active and self.keypad.active:
                print("[motion] KeypadPending -> Keypad sau xác minh nút và hàng phím", flush=True)
            if pts is not None:
                mask = np.zeros(frame.shape[:2], np.uint8)
                cv2.fillConvexPoly(mask, np.rint(pts).astype(np.int32), 1)
                x, y, w, h = cv2.boundingRect(mask)
                if w and h:
                    self.reason = "keypad_match"
                    return replace(shown, bbox=(x, y, x+w, y+h), mask=mask.astype(bool))
            # Không lấy ô SAM2 chưa xác minh khi bàn phím đã khuất.
            self.reason = "blocked" if paused else "keypad_missing"
            return replace(shown, bbox=(0, 0, 0, 0), mask=None)
        if self.panel is not None:
            if isinstance(self.panel, CalibratedPanel):
                tracker = self.panel.tracker
                tracker.model_hint = None
                if (fresh and not (blocked or face_block or model_switch)
                        and self.reason != 'stale' and self.panel.scale == 1
                        and not any(self.panel.offset) and stamp.result.score > 1
                        and self._recent_model(stamp, now)):
                    tracker.model_hint = stamp.result.bbox
            if isinstance(self.panel, CalibratedPanel) and self.panel.shape != frame.shape:
                self.visible_keys.reset()
            hit = self.panel.update(frame, now, fresh, blocked or face_block or self.reason == 'stale')
            if isinstance(self.panel, CalibratedPanel) and self.panel.scale == 1 and tracker.check_return:
                partial = self.visible_keys.update(
                    frame, tracker, now, fresh,
                    blocked or face_block or model_switch or self.reason == 'stale'
                    or self.panel.detail.split_since is not None, hit)
                if partial is not None:
                    self.reason = 'visible_keys'
                    return replace(shown, bbox=partial[0], mask=partial[1])
            if model_switch and not self.panel.independent:
                self.reason = 'blocked'
                return replace(shown, bbox=(0, 0, 0, 0), mask=None)
            if hit is None:
                if self.reason not in ('blocked', 'stale'):
                    self.reason = 'panel_missing'
                return replace(shown, bbox=(0, 0, 0, 0), mask=None)
            self.reason = 'panel_switch' if model_switch else 'panel_match'
            return replace(shown, bbox=hit[0], mask=hit[1])
        if self.shaded is not None:
            projected = shown.bbox if shown.mask is not None else None
            box = self.shaded.update(frame, now, fresh, blocked or face_block or self.reason == 'stale',
                                     projected, stamp.result.bbox)
            self.reason = self.shaded.reason
            if box is None:
                return replace(shown, bbox=(0, 0, 0, 0), mask=None)
            if box == projected:
                return shown
            x, y, right, bottom = box
            hsv = cv2.cvtColor(frame[y:bottom, x:right], cv2.COLOR_BGR2HSV)
            level = self.shaded.level
            mask = np.zeros(frame.shape[:2], bool)
            mask[y:bottom, x:right] = cv2.inRange(hsv, (0, 0, level-32), (180, 60, level+49)) > 0
            return replace(shown, bbox=box, mask=mask)
        if self.case is not None:
            box = self.case.update(frame, now, fresh, blocked or face_block or self.reason == 'stale')
            self.reason = self.case.reason
            if box is None:
                return replace(shown, bbox=(0, 0, 0, 0), mask=None)
            x, y, r, b = box
            mask = np.zeros(frame.shape[:2], bool)
            hsv = cv2.cvtColor(frame[y:b, x:r], cv2.COLOR_BGR2HSV)
            mask[y:b, x:r] = cv2.inRange(hsv, (0, 0, 170), (180, 48, 255)) > 0
            return replace(shown, bbox=box, mask=mask)
        if self.ends is not None:
            self.model_missing = shown.mask is None
            model_box = shown.bbox if shown.mask is not None and shown.score > 1 else None
            face_regions = getattr(stamp, "faces", ())
            ready = (not blocked and not model_switch and self.reason != "stale"
                     and (not (face_block or face_regions) or self._face_measurement_ready(stamp, frame, now)))
            check_switch = (model_switch and not face_block and not blocked
                            and self.ends.band_ratio is not None and self._recent_model(stamp, now, .35)
                            and (not face_regions or self._face_measurement_ready(stamp, frame, now)))
            if not ready and not check_switch:
                self.ink.clear()
            if (model_switch and not face_block and not blocked and stamp.input_frame is not None
                    and stamp.input_frame.shape == frame.shape and 0 <= self.history[-1][0]-stamp.input_seq <= 30):
                self.ends.during_switch(frame, now, fresh)
                hit = self.edge.check(frame, now, fresh, True)
                if hit is None:
                    box = self.ends.switch_box(frame, now, fresh)
                    if box is not None:
                        x, y, r, b = box
                        hue = int(self.ends.hue)
                        roi = cv2.cvtColor(frame[y:b, x:r], cv2.COLOR_BGR2HSV)
                        mask = np.zeros(frame.shape[:2], bool)
                        mask[y:b, x:r] = cv2.inRange(roi, (hue-16, 42, 45), (hue+16, 255, 255)) > 0
                        if mask.any():
                            hit = box, mask
                if hit is None and check_switch:
                    hit = self.ink.recover(self.ends, frame, now, fresh, face_regions)
                self.reason = 'pen_warning' if hit else 'blocked'
                return replace(shown, bbox=hit[0] if hit else (0, 0, 0, 0), mask=hit[1] if hit else None)
            if blocked or face_block or model_switch or self.reason == 'stale':
                self.edge.reset()
            if (blocked and not face_block and stamp.input_frame is not None
                    and stamp.input_frame.shape == frame.shape and 0 <= self.history[-1][0]-stamp.input_seq <= 30):
                self.ends.during_switch(frame, now, fresh)
                self.reason = 'blocked'
                return replace(shown, bbox=(0, 0, 0, 0), mask=None)
            self.ends.switch_at = None
            paused = blocked or face_block or model_switch or self.reason == "stale"
            box = self.ends.update(frame, now, fresh, paused,
                                   model_box=model_box)
            self.reason = self.ends.reason
            if not paused and self.reason in ('ends_missing', 'ends_cap', 'ends_no_body', 'ends_confirm'):
                hit = self.edge.check(frame, now, fresh, False)
                if hit is not None:
                    self.reason = 'pen_edge'
                    return replace(shown, bbox=hit[0], mask=hit[1])
            elif not paused and fresh and self.reason == 'ends_pair':
                self.edge.observe_pair(box, now)
            elif paused or fresh:
                self.edge.reset()
            if not paused and fresh and self.reason in ('ends_ambiguous', 'ends_cap', 'ends_missing', 'ends_confirm'):
                verified = self.ends.glare_box(frame, model_box, now)
                if verified is not None:
                    self.reason = 'ends_glare'
                    return replace(shown, bbox=verified, mask=None)
                proposal = model_box
                if shown.mask is None and self.failure in ('flow', 'color') and stamp.result.score > 1:
                    proposal = stamp.result.bbox
                supported = self.ends.supported_box(frame, proposal, now)
                if supported is not None:
                    self.reason = 'ends_supported'
                    return replace(shown, bbox=supported, mask=None)
            if ready and box and fresh:
                self.ink.observe(box, now)
            missing_band = self.ends.band_ratio is not None and self.reason == 'ends_unverified'
            if ready and not box and (face_block or missing_band
                                      or self.reason in ('ends_missing', 'ends_confirm', 'ends_no_body')):
                measured = self.ink.recover(self.ends, frame, now, fresh, face_regions)
                if measured:
                    self.reason = 'ends_independent'
                    return replace(shown, bbox=measured[0], mask=measured[1])
            mask = self.ends.evidence(frame) if box is not None else None
            return replace(shown, bbox=box or (0, 0, 0, 0), mask=mask)
        if self.pen_probe is not None:
            paused = blocked or model_switch or face_block or self.reason in ("blocked", "stale")
            if self.pen_probe_start is None:
                self.pen_probe_start = now
                # Kiểm tra mẫu một lần trên mặt nạ ban đầu, tránh dùng
                # mặt nạ trễ khi bút đã chạy khỏi ô người dùng chọn.
                if self.pen_probe.fitted and not paused:
                    paused = not self.pen_probe.supported_by_seed(stamp.result.mask, stamp.result.score)
            if paused or not 0 <= now-self.pen_probe_start <= .6:
                self.pen_probe = None
            elif fresh:
                if self.pen_probe.fitted and stamp.result.score > 1 and self._recent_model(stamp, now, .30):
                    self.pen_probe.model_hint = stamp.result.bbox
                hit = self.pen_probe.update(frame, now, True, False)
                self.pen_probe.model_hint = None
                if hit is not None:
                    self.capped, self.pen_probe = self.pen_probe, None
                    self.model_missing = shown.mask is None
                    self.reason = "capped_match"
                    print("[motion] generic -> CappedPen sau xác minh nắp và thân", flush=True)
                    return replace(shown, bbox=hit[0], mask=hit[1])
        if self.capped is not None:
            self.model_missing = shown.mask is None
            extend = (self.capped.profile is not None and not self.capped.backlit
                      and self.capped.dim_delta >= 30 and not blocked and not model_switch
                      and self.pen_warning is None)
            if not extend or (not face_block and self.reason in ("blocked", "stale")):
                self.continuation.clear()
            if face_block and not blocked and not model_switch and self.pen_warning is None:
                hit = self._off_face_pen(stamp, frame, now, fresh)
                if not hit and extend and self._face_measurement_ready(stamp, frame, now):
                    hit = self.continuation.project(self.capped, frame, now, fresh, None, stamp.faces)
                    if hit:
                        # Phép đo ngoài mô hình không gỡ cờ chặn hoặc đổi mẫu gốc.
                        self.capped.update(frame, now, fresh, True)
                else:
                    self.continuation.clear()
                if hit:
                    self.reason = "capped_off_face"
                    return replace(shown, bbox=hit[0], mask=hit[1])
            else:
                self.resume_hand = self.face_pending = None
            paused = blocked or face_block or self.reason in ("blocked", "stale")
            if model_switch and not paused:
                # Không ghi bằng chứng chưa xác minh vào bộ bám chính.
                if self.pen_warning is None:
                    self.pen_warning = copy(self.capped)
                    self.pen_warning.assist = self.pen_warning.recovery = self.pen_warning.rescue = None
                    self.pen_warning.adaptive = None
                    self.capped.assist = self.capped.recovery = self.capped.rescue = None
                    self.capped.adaptive = None
                    self.pen_warning.veto_pair = None
                hit = self.pen_warning.update(frame, now, fresh, False)
                if not self.pen_warning.warning_ok:
                    hit = None
                self.reason = "pen_warning" if hit else "blocked"
                return replace(shown, bbox=hit[0] if hit else (0, 0, 0, 0), mask=hit[1] if hit else None)
            if self.pen_warning is not None:
                if not fresh and not paused:
                    self.reason = "blocked"
                    return replace(shown, bbox=(0, 0, 0, 0), mask=None)
                # Chỉ dùng vị trí thân để giới hạn vùng đo lại trên ảnh mới.
                if self.pen_warning.veto_pair is not None:
                    self.capped.update(frame, now, False, True)
                    self.capped.conflict = self.pen_warning.veto_pair
                elif self.pen_warning.body_hit is not None and self.pen_warning.conflict is None:
                    self.capped.body_ref = self.pen_warning.body_ref
                self.pen_warning = None
            self.capped.model_hint = None
            if (fresh and not paused and not model_switch and stamp.result.score > 1
                    and self._recent_model(stamp, now, .30)):
                self.capped.model_hint = stamp.result.bbox
            hit = self.capped.update(frame, now, fresh, paused)
            if extend and not paused:
                hit = self.continuation.project(self.capped, frame, now, fresh, hit)
            if self.resume_hand is not None:
                self.capped.hand_pose, self.resume_hand = self.resume_hand, None
            # Khi SAM2 đo ảnh cũ, ưu tiên vùng vừa xác minh trên luồng hiển thị.
            # Chỉ mượn nơi tìm kiếm. Mỗi ô phải có bằng chứng trên ảnh hiện tại.
            if not paused and not model_switch and stamp.result.score > 1:
                delayed = self.history and self.history[-1][0] > stamp.input_seq
                if hit is None and self.capped.confirmed is not None and self._recent_model(stamp, now, .40):
                    guide = stamp.result.bbox
                    if delayed and self.marker_anchor is not None:
                        when, previous = self.marker_anchor
                        if 0 <= now - when < .12:
                            guide = previous
                    hit = measure_marker(frame, guide, self.capped, delayed=delayed)
                if hit is not None:
                    self.marker_anchor = now, hit[0]
            else:
                self.marker_anchor = None
            self.capped.model_hint = None
            self.reason = "blocked" if paused else "capped_match" if hit else "capped_missing"
            return replace(shown, bbox=hit[0] if hit else (0, 0, 0, 0), mask=hit[1] if hit else None)
        if self.slender is not None:
            self.model_missing = shown.mask is None
            seq = self.history[-1][0]
            face_pause = face_block and not blocked
            if face_block:
                # Cần có vị trí mặt của chính bước AI và ảnh nguồn còn mới.
                blocked = (blocked or not getattr(stamp, "faces", ())
                           or stamp.input_frame is None or stamp.input_frame.shape != frame.shape
                           or stamp.face_seq is None or not stamp.face_seq <= stamp.input_seq <= seq
                           or seq - stamp.face_seq > 12)
            # Relay có thể trả cùng JPEG cho nhiều lượt đọc. Giữ nguyên
            # số thứ tự camera cho LK và cổng mặt, đếm ảnh mới riêng cho bút.
            if self.slender.cap_color is not None:
                repeat = (self._last_image is not None and frame.shape == self._last_image.shape
                          and cv2.norm(frame, self._last_image, cv2.NORM_INF) == 0)
                self.slender.repeat_image = repeat
                if not repeat:
                    self._image_seq = seq
                    self._last_image = frame.copy()
                    self.slender.distinct_images += 1
                seq = self._image_seq
            refined, reason = self.slender.refine(frame, seq, shown,
                                                  blocked or self.reason == "stale", face_pause=face_pause)
            if face_block:
                if blocked or reason != "slender_return" or refined.mask is None:
                    self.reason = "blocked"
                    return shown
                # Vật có thể ở trước mặt. Kiểm diện tích mask thực sự che
                # từng mặt, không dùng ô bao lớn của vật xoay chéo.
                area = np.count_nonzero(refined.mask)
                for face in stamp.faces:
                    fx, fy, fw, fh = face
                    if not np.isfinite(face).all() or fw <= 0 or fh <= 0:
                        self.reason = "blocked"
                        return shown
                    roi = refined.mask[max(0, int(fy)):max(0, int(fy+fh)),
                                       max(0, int(fx)):max(0, int(fx+fw))]
                    overlap = np.count_nonzero(roi)
                    if overlap >= 0.15 * fw * fh or overlap >= 0.90 * area:
                        self.reason = "blocked"
                        return shown
                reason = "slender_off_face"
            self.reason = reason
            return refined
        if self.backlit is not None or self.panel_probe is not None:
            paused = blocked or face_block or model_switch or self.reason in ("stale", "blocked")
            if self.panel_probe is not None:
                pts = self.panel_probe.probe(frame, now, fresh, paused)
                if pts is not None and self.panel_probe.template is not None:
                    self.backlit, self.panel_probe = self.panel_probe, None
                    print(f"[motion] generic -> {self.tracker_name} sau xác minh bàn phím", flush=True)
            else:
                untrained = self.backlit.template is None
                pts = self.backlit.update(frame, now, fresh, paused)
                if untrained and self.backlit.template is not None:
                    print("[motion] Đã xác nhận điều khiển ngược sáng trên hai ảnh", flush=True)
        if self.backlit is not None:
            # Sau xác nhận, ô SAM2 có thể nằm trên chiếc khác dù điểm cao.
            # Không dùng nhánh màu hoặc ô cũ khi bàn phím đã mất.
            if (self.backlit.template is not None or self.backlit.initial is not None) and pts is None:
                if self.reason not in ("blocked", "stale"):
                    self.reason = "backlit_missing"
                return replace(shown, bbox=(0, 0, 0, 0), mask=None)
            if pts is not None:
                mask = np.zeros(frame.shape[:2], dtype=np.uint8)
                cv2.fillConvexPoly(mask, np.rint(pts).astype(np.int32), 1)
                x, y, w, h = cv2.boundingRect(mask)
                if min(w, h) > 0:
                    self.reason = "backlit_panel"
                    return replace(shown, bbox=(x, y, x + w, y + h), mask=mask.astype(bool))
        if shown.mask is not None:
            self.last_seen = shown.bbox
            self.trusted_at = now
            x, y, r, b = shown.bbox
            if (self.reference is not None and min(r - x, b - y) >= 16
                    and stamp.seq != self.last_learned and shown.score > 1):
                patch = frame[y:b, x:r]
                colors = _colors(patch)
                if self.reference @ colors >= 0.65:
                    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
                    if gray.std() >= 12:
                        small = cv2.resize(gray[:2 * (gray.shape[0] // 2), :2 * (gray.shape[1] // 2)],
                                           ((r - x) // 2, (b - y) // 2),
                                           interpolation=cv2.INTER_AREA)
                        self.views.append((small, colors))
                        self.last_learned = stamp.seq
            return shown
        if self.reason in ("blocked", "stale", "border", "geometry"):
            self.trusted_at = None
            self.views.clear()
        # Chỉ định vị lại theo màu khi còn gần mốc đã kiểm. Không tự gia hạn
        # thời gian bằng kết quả tạm, không đưa ô tạm vào bộ nhớ của AI.
        if self.trusted_at is not None and now - self.trusted_at <= 0.8 and self.marker is not None:
            box = self.marker.locate(frame, self.last_seen, self.reference)
            if box is not None:
                self.last_seen = box
                self.reason = "color_patch_" + self.failure
                return replace(shown, bbox=box)
        if self.reason in ("identity_mismatch", "color"):
            self.views.clear()
        if self.trusted_at is not None and now - self.trusted_at <= 0.15 and self.views:
            box = self._bridge(frame)
            if box is not None:
                self.last_seen = box
                self.reason = "bridge_" + self.failure
                # Chỉ vẽ ô, không dán mask cũ lên hình mới.
                return replace(shown, bbox=box)
        return shown

    def _implausible_box(self, box, shape):
        # Chặn bước nhảy phủ gần hết ảnh hoặc dải áo ở đáy sau khi mất vật gọn.
        x, y, r, b = self.last_seen or self.selection
        w, h = max(1, r-x), max(1, b-y)
        left, top, right, bottom = box
        width, height = right-left, bottom-top
        if width > .90*shape[1] and width > 2.4*w and width*height > 4*w*h:
            return True
        a, c, u, v = self.selection
        compact = .65 <= (u-a)/max(1, v-c) <= 1.65
        if compact and bottom >= shape[0]-2:
            return (width > 2.2*height or
                    (self.guard.missing and width > 1.45*height))
        return False

    def _project(self, stamp, frame, blocked):
        result = stamp.result
        seq, gray = self.history[-1]
        source = stamp.input_frame
        if (blocked or source is None or source.shape != frame.shape
                or result.mask is None or result.mask.shape != gray.shape
                or seq < stamp.input_seq or seq - stamp.input_seq > 30):
            self.step = stamp.seq
            return self._hide(result, "blocked" if blocked else "stale")
        # Bộ phím dùng ảnh hiện tại và mẫu chọn, không cập nhật bộ nhớ
        # màu hoặc chạy thêm luồng quang học của ô SAM2 đã trôi sang nền.
        if self.keypad is not None:
            return result
        if self.step != stamp.seq:
            first = self.step is None
            self.step = stamp.seq
            if self.guard is None:
                self.guard = UploadIdentityGuard(source, result.mask, self.selection)
            elif first and result.mask.any() and result.score > 1:
                # Kéo tay chỉ có mẫu tâm ô lúc thả chuột. Dùng mask đầu khi
                # vẫn khớp màu và vị trí chọn, tuyệt đối không học lúc tìm lại.
                x, y, r, b = map(int, self.selection)
                inside = result.mask[max(0, y):b, max(0, x):r]
                if (inside.size and inside.mean() >= 0.4
                        and inside.sum() >= 0.65 * result.mask.sum()
                        and self.reference is not None
                        and self.reference @ _colors(source[max(0, y):b, max(0, x):r]) >= 0.7):
                    self.guard = UploadIdentityGuard(source, result.mask, self.selection)
            if self.tracker_name == 'generic' and self._implausible_box(result.bbox, gray.shape):
                return self._hide(result, 'geometry')
            _, _, reason = self.guard.filter(source, result)
            if reason:
                return self._hide(result, reason)
            x, y, right, bottom = result.bbox
            self.flow = LkBoxTracker(max_mad=4)
            self.box = (x, y, right - x, bottom - y)
            self.previous_gray = cv2.cvtColor(source, cv2.COLOR_BGR2GRAY)
            self.flow.reset(self.previous_gray, self.box)
            self.last = stamp.input_seq
            self.cached = None
            self.color = np.array(cv2.mean(source, result.mask.astype(np.uint8))[:3])
        if self.flow is None or (self.last == seq and self.cached is not None):
            return self.cached
        # Đi qua các ảnh trung gian để LK không phải nhảy cả quãng trễ của AI.
        pending = [(i, g) for i, g in self.history if i > self.last]
        for i, g in pending:
            # Khi đuổi kịp kết quả cũ, bỏ qua tối đa một ảnh liền kề.
            if i != seq and i == self.last + 1:
                continue
            if i - self.last > 5 or g.shape != gray.shape:
                return self._hide(result, "gap")
            box, ok = self.flow.update(g)
            if not ok:
                box = self._nearby(g)
            if box is None:
                return self._hide(result, "flow")
            self.previous_gray = g
            self.box, self.last = box, i
        x, y, w, h = self.box
        height, width = gray.shape
        dx, dy = x - result.bbox[0], y - result.bbox[1]
        mask = cv2.warpAffine(result.mask.astype(np.uint8),
                              np.float32([[1, 0, dx], [0, 1, dy]]),
                              (width, height), flags=cv2.INTER_NEAREST)
        # LK có thể bám nền. Kiểm tra cả khi chưa nhận bước AI kế tiếp.
        color = np.array(cv2.mean(frame, mask)[:3])
        if cv2.countNonZero(mask) < 0.6 * np.count_nonzero(result.mask):
            return self._hide(result, "border")
        if np.max(np.abs(color - self.color)) > 55:
            return self._hide(result, "color")
        bbox = (max(0, x), max(0, y), min(width - 1, x + w), min(height - 1, y + h))
        self.cached = replace(result, bbox=bbox, mask=mask.astype(bool))
        return self.cached
