"""
Live pipeline — lát dọc "hệ thống sống": nối VideoSource → TrackerEngine → overlay + metrics.

Chức năng: vòng lặp tracking — đọc frame từ nguồn, track bằng engine (SAMURAI streaming),
vẽ overlay tối thiểu (mask mờ + ô bao + nhãn frame), giao từng frame cho phần hiển thị
(tiêm qua callback `on_frame` — giúp test headless), thu số liệu độ trễ trung thực.

Input  : source (index webcam / rtsp:// / video file), engine SAMURAI, bbox chọn đối tượng,
         callback on_frame(img, result) — trả False để dừng đúng cách.
Output : SessionSummary (tổng frame, latencies, mean/p95 ms, FPS hiệu dụng).
Lưu ý  : số FPS/latency là THỰC ĐO trên phần cứng chạy (ADR-0002: báo cáo trung thực,
         không claim real-time). Chức năng vẽ HUD đầy đủ/quỹ đạo là ticket 06.
"""
from dataclasses import dataclass, field, replace
from typing import Optional, Tuple

import time

import cv2
import numpy as np

from src.video_source import open_video_source
from src.metrics_logger import FrameRecord, now_ms
from src.identity_guard import IdentityWatch

# 11-12: hai màu này chuyển sang `hud_style` để ĐƯỜNG WEB và ĐƯỜNG CLI (`./run demoip`) tô cùng
# một giao diện. Giữ TÊN cũ (nhiều test/log trích) nhưng giá trị là của bảng màu mới: mask xanh lá
# nhạt, ô XANH khi bám bình thường — đỏ chỉ còn nghĩa "có chuyện".
from src import hud_style as _hud

_OVERLAY_COLOR_MASK = _hud.MAU_MASK
_OVERLAY_COLOR_BOX = _hud.MAU_BOX
_OVERLAY_ALPHA = _hud.ALPHA_MASK

# Phím thoát dùng chung (q / ESC) — run_interactive + tools/run_live cùng quy ước
QUIT_KEYS = (ord("q"), 27)
RESET_KEY = ord("r")
# `c` = "vẫn đúng đối tượng, tiếp tục": xoá trạng thái NGHI ĐỔI ĐỐI TƯỢNG mà không chọn lại ô.
CONTINUE_KEY = ord("c")


def chuan_hoa_phim(key: int) -> int:
    """Đưa mã phím về CHỮ THƯỜNG cho `c`/`r`/`q` — bật Caps Lock vẫn bấm được.

    Bug thật (demo 24-11): `cv2.waitKey` trả **mã chữ HOA** khi Caps Lock bật, mà `CONTINUE_KEY =
    ord("c")` ⇒ `c` và `r` **im lặng không ăn** đúng lúc HUD mời bấm. Đây là đường thoát DUY NHẤT
    khỏi trạng thái `chua_xac_minh` khi re-ID tắt (mặc định `./run demoip --no-reid`) ⇒ người diễn
    bấm mà không thấy gì rồi tưởng hệ treo.
    """
    if not isinstance(key, int):        # stub trong test trả chuỗi; `waitKey` thật trả int
        return key
    return key + 32 if 65 <= key <= 90 else key          # 'A'..'Z' → 'a'..'z' (ASCII)

# Ngưỡng cảnh báo chọn sai: SAM 2 luôn trả mask cho BẤT KỲ ô nào (kể cả nền trống) —
# đo thật 18-10: chọn nền nhỏ vẫn được mask 1.2% khung (không phân biệt được với đối tượng),
# nhưng chọn ô phủ cả khung → mask 97.6% khung → phát hiện được.
MASK_FRAME_WARN_RATIO = 0.6

# Hint hiển thị trên khung: viết KHÔNG dấu vì font Hershey của cv2.putText
# không render được chữ có dấu tiếng Việt
# 12-12: hai câu gợi ý phím dưới đây KHÔNG còn được vẽ lên ảnh (yêu cầu người dùng: *"bỏ dòng
# text phía trên TRACK gì đó"*). Giữ hằng số vì `tests/` và tài liệu cũ trích tên chúng; nội dung
# vẫn đúng (phím y nguyên) nên nếu ai bật lại thì không phải viết lại câu.
_HINT_SELECT = "[SELECT] keo chuot ve o chon doi tuong | r: chon lai | q/ESC: thoat"
_HINT_TRACK = "[TRACK] r: chon lai | c: van dung | q/ESC: thoat"


@dataclass
class SessionSummary:
    """Số liệu tổng hợp 1 phiên tracking (dùng in console / sau này cho MetricsLogger)."""

    total_frames: int
    latencies_ms: list = field(default_factory=list)

    def note(self, result) -> None:
        """Ghi 1 mẫu độ trễ — CHỈ khi bước đó ĐO ĐƯỢC thời gian engine (`elapsed_ms > 0`).

        Bước nghỉ dò lại (`nghi_goi_lai`, `_lost_result()`) trả `elapsed_ms = 0.0` vì KHÔNG chạy
        model; gộp số 0 giả đó vào `mean_ms` làm `effective_fps` in ra cuối phiên CAO hơn thực. Đo
        trên CSV đã commit (`data/chi_phi_bi_vu_2026-12-02_lan1_metrics.csv`, 441 dòng, 54 mẫu 0):
        cửa sổ 30 mẫu kiểu cũ đạt **52,07 FPS** còn lọc mẫu 0 chỉ **12,73 FPS** (lan2: 60,30 /
        14,69) — cùng luật với `Visualizer.consume` (02-12).

        KHÁC `metrics_logger.mean_latency_ms` (chỉ frame `tracking`): ở đây tính cả bước đóng băng
        CÓ chi phí thật (`mask_thap` ~123–140 ms). Hai đại lượng có tên riêng — đừng trộn mẫu của
        đại lượng này sang đại lượng kia.
        """
        elapsed = float(getattr(result, "elapsed_ms", 0.0) or 0.0)
        if elapsed > 0:
            self.latencies_ms.append(elapsed)

    @property
    def mean_ms(self) -> float:
        """Độ trễ trung bình (ms) trên các bước ĐO ĐƯỢC. `0.0` khi chưa có mẫu — đọc `mean_n` (ticket #32)."""
        return float(np.mean(self.latencies_ms)) if self.latencies_ms else 0.0

    @property
    def p95_ms(self) -> float | None:
        """Phân vị 95 % độ trễ — `None` khi CHƯA có mẫu (không phải `0,0`).

        `0,0 ms` là một con số ĐO ĐƯỢC (frame xử lý tức thì) ⇒ dùng nó cho "chưa đo" là bẫy
        `0/None` mà `AGENTS.md` §6 cấm (ticket #32).
        """
        return float(np.percentile(self.latencies_ms, 95)) if self.latencies_ms else None

    @property
    def mean_n(self) -> int:
        """Số mẫu của `mean_ms` (`0` ⇒ `0,0` là "chưa đo", không phải "xử lý tức thì")."""
        return len(self.latencies_ms)

    @property
    def p95_n(self) -> int:
        """Số mẫu của `p95_ms` (`0` ⇒ `p95_ms is None`). Cỡ mẫu phải đọc được cùng con số."""
        return len(self.latencies_ms)

    @property
    def effective_fps(self) -> float:
        """FPS hiệu dụng theo độ trễ trung bình (thước đo trung thực, không phải FPS nguồn)."""
        return 1000.0 / self.mean_ms if self.mean_ms > 0 else 0.0


def draw_overlay_minimal(frame, result):
    """Overlay tối thiểu: tô mask mờ + ô bao + nhãn `f<i> ms`."""
    img = frame.copy()
    if result.mask is not None and result.mask.any():
        tint = img.copy()
        tint[result.mask] = _OVERLAY_COLOR_MASK
        img = cv2.addWeighted(img, 1.0 - _OVERLAY_ALPHA, tint, _OVERLAY_ALPHA, 0)
    x1, y1, x2, y2 = [int(v) for v in result.bbox]
    if x2 > x1 and y2 > y1:
        cv2.rectangle(img, (x1, y1), (x2, y2), _OVERLAY_COLOR_BOX, 2)
    cv2.putText(img, f"f{result.frame_idx} {result.elapsed_ms:.0f}ms", (8, 28),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
    return img


def warn_if_bad_selection(result):
    """Cảnh báo khi ô chọn không có đối tượng rõ ràng (mask rỗng hoặc phủ gần cả khung).

    Vì SAM 2 là promptable segmentation: vẽ ô vào nền trống nó vẫn trả mask, nên không thể
    biết chắc “đây không phải đối tượng”. Phát hiện được: mask rỗng (không phân đoạn được)
    hoặc mask > MASK_FRAME_WARN_RATIO khung (ô quá lớn/nền đồng nhất).
    """
    mask = result.mask
    if mask is None or not mask.any():
        print("[WARN] ô chọn không phân đoạn được đối tượng (mask rỗng) — bấm r để chọn lại")
        return
    ratio = float(mask.sum()) / mask.size
    if ratio > MASK_FRAME_WARN_RATIO:
        print(f"[WARN] mask phủ {ratio * 100:.0f}% khung — ô chọn có thể quá lớn hoặc không "
              f"chứa đối tượng; bấm r để chọn lại")


def _switch_warning(prev_bbox, cur_bbox):
    """In cảnh báo "nghi đổi đối tượng". **KHÔNG tự chấm lại** cú nhảy.

    Vì sao: bản trước gọi `is_suspect_switch(...)` lần thứ HAI, với `max_jump_ratio` MẶC ĐỊNH (0,25)
    trong khi `IdentityWatch` được dựng theo `--max-jump-ratio` của người dùng. Hai hệ quả đo được:
    (a) với `--max-jump-ratio < 0,25` thì cổng báo (`watch.vua_bao`) mà console **im lặng**;
    (b) sau 24-11 cổng MIỄN chấm bước đầu của phiên bám mới (vật rời khung rồi vào lại) nhưng hàm
    này vẫn chấm ⇒ vẫn in WARN + bật banner (ca thật: phiên `demoip_1124-193026`). Nay phán quyết
    thuộc về MỘT chỗ (`IdentityWatch.vua_bao`) và hàm này chỉ in.
    """
    print(f"[WARN] nghi ngờ ĐỔI ĐỐI TƯỢNG (ô bao nhảy từ {tuple(prev_bbox)} "
          f"sang {tuple(cur_bbox)}) — bấm r chọn lại")
    return True


def _record_from(result, state=None, reid_score=None, reacquired=None, ncc=None,
                 vetoed=None, track_cos=None, nghi_doi_tuong=None, verify_cos=None,
                 cos_truoc_cong=None, cand_n=None, cand_sinh_n=None,
                 cand_ncc_loai=None, bam_mat=None, mat_phu=None, mat_chua=None,
                 mat_tam=None, mat_n=None, mat_moi=None, buoc_seq=None, ly_do=None,
                 ts_ms=None) -> FrameRecord:
    """TrackingResult → FrameRecord cho MetricsLogger: tâm từ bbox, mất dấu khi mask rỗng."""
    x1, y1, x2, y2 = [int(v) for v in result.bbox]
    mask = getattr(result, "mask", None)
    mask_area = int(mask.sum()) if mask is not None and getattr(mask, "size", 0) else 0
    center = ((x1 + x2) // 2, (y1 + y2) // 2) if (x2 > x1 and y2 > y1) else None
    return FrameRecord(
        frame_idx=result.frame_idx,
        latency_ms=result.elapsed_ms,
        score=result.score,
        center=center,
        lost=not (result.mask is not None and result.mask.any()),
        state=state,
        reid_score=reid_score,
        reacquired=reacquired,
        ncc=ncc,
        vetoed=vetoed,
        bbox_w=max(0, x2 - x1),
        bbox_h=max(0, y2 - y1),
        mask_area=mask_area,
        nghi_doi_tuong=nghi_doi_tuong,
        track_cos=track_cos,
        verify_cos=verify_cos,
        cos_truoc_cong=cos_truoc_cong,
        cand_n=cand_n,
        cand_sinh_n=cand_sinh_n,
        cand_ncc_loai=cand_ncc_loai,
        bam_mat=bam_mat,
        mat_phu=mat_phu,
        mat_chua=mat_chua,
        mat_tam=mat_tam,
        mat_n=mat_n,
        mat_moi=mat_moi,
        buoc_seq=buoc_seq,
        ly_do=ly_do,
        ts_ms=ts_ms,
    )


def _annotate(frame, result, visualizer, reid_state=None, reid_score=None, reid_vetoed=False):
    """Frame + result → HUD: Visualizer đầy đủ nếu có, không thì overlay tối thiểu."""
    if visualizer is not None:
        return visualizer.update(frame, result, reid_state=reid_state, reid_score=reid_score,
                                 reid_vetoed=reid_vetoed)
    return draw_overlay_minimal(frame, result)


def _maybe_reanchor(engine, frame, last_bbox, frame_idx, every):
    """Tối ưu TỐC ĐỘ (tuỳ chọn): reset state + chọn lại bbox hiện tại mỗi `every` frame.

    Vì sao nhanh hơn: chi phí propagate của SAMURAI tăng theo số frame nằm trong
    `output_dict["non_cond_frame_outputs"]` — đo thật 18-10: 3.4s khi lưu 1 frame → 8.3s khi
    lưu 8 frame. Reset đưa chi phí về mức nền. Cắt bớt entry cũ trực tiếp KHÔNG được
    (SAM 2 tham chiếu frame cũ → `KeyError`), nên reset là cách an toàn.
    Đánh đổi: mất bộ nhớ dài hạn. Đo trên fixture (ô vuông + bị che 5 frame):
    baseline IoU sau che 0.981 / mất dấu 5/19; re-anchor 3: IoU 0.969 / mất dấu 0/19.
    """
    if not every or frame_idx == 0 or frame_idx % every != 0 or last_bbox is None:
        return None
    engine.reset()
    return engine.start(frame, last_bbox)


class UploadIdentityGuard:
    """Giữ mẫu đầu cố định để vật thay thế không tự trở thành mẫu mới."""

    def __init__(self, frame, mask, selection):
        from src.appearance import object_signature

        x1, y1, x2, y2 = selection
        # Nếu mask khởi tạo bỏ qua hầu hết tâm ô, có thể đã chọn viền nền.
        # Dùng phần giữa ô người dùng ở đúng khung đầu, không học từ vật mới.
        dx, dy = (x2 - x1) // 4, (y2 - y1) // 4
        center = np.s_[y1 + dy:y2 - dy, x1 + dx:x2 - dx]
        if mask is None or np.count_nonzero(mask) < 2 or mask[center].mean() < 0.15:
            mask = np.zeros(frame.shape[:2], dtype=bool)
            mask[center] = True
        self.reference = object_signature(frame, mask)
        self.brightness = self._brightness(frame, mask)
        self.previous = selection
        self.last_similarity = None
        self.missing = False
        self.pending = None

    @staticmethod
    def _brightness(frame, mask):
        # Histogram HSV của object_signature chỉ có H,S. Vật trắng và đen có thể rất giống nhau.
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        return cv2.mean(gray, mask.astype(np.uint8))[0]

    def filter(self, frame, result):
        from src.appearance import object_signature
        from src.identity_guard import is_suspect_switch

        similarity = None
        reason = None
        if (not np.isfinite(result.score) or result.score <= 0
                or np.count_nonzero(result.mask) < 2):
            reason = "no_target"
        else:
            signature = object_signature(frame, result.mask)
            if signature is not None and self.reference is not None:
                similarity = float(np.dot(self.reference, signature))
            jumped = is_suspect_switch(self.previous, result.bbox, frame.shape[:2])
            if jumped:
                self.missing = True
            # Ngưỡng thử trên dữ liệu phase3 @192. Sau mất dấu cần bằng chứng mạnh hơn.
            threshold = 0.70 if self.missing else 0.55
            brightness_delta = abs(self._brightness(frame, result.mask) - self.brightness)
            if (similarity is None or not np.isfinite(similarity)
                    or similarity < threshold or brightness_delta > 100):
                reason = "identity_mismatch"
            elif self.missing:
                if result.score <= 1:
                    reason = "weak_return"
                elif self.pending is None or is_suspect_switch(self.pending, result.bbox, frame.shape[:2]):
                    reason = "confirm_return"

        self.last_similarity = similarity
        if reason:
            self.missing = True
            self.pending = result.bbox if reason == "confirm_return" else None
            hidden = replace(result, bbox=(0, 0, 0, 0), mask=np.zeros_like(result.mask))
            return hidden, similarity, reason

        self.missing = False
        self.pending = None
        self.previous = result.bbox
        return result, similarity, None


class UploadMotion:
    """Dùng chung bộ vẽ webcam nhưng tính thời gian theo khung video nguồn."""

    def __init__(self, frame, bbox, fps):
        from src.face_guard import CongMat
        from src.motion_overlay import MotionOverlay

        self.overlay = MotionOverlay(bbox, frame)
        self.face = CongMat()
        self.face.chon(frame, bbox)
        self.face_seq = None
        self.fps = fps if fps and np.isfinite(fps) and fps > 0 else 30.0

    def project(self, frame, result, index, veto=False):
        from src.smooth_display import StampedResult

        now = index / self.fps
        self.overlay.observe(index, frame)
        blocked = self.face.kiem(frame, result.bbox)
        if self.face.do_gan_day().get("moi"):
            self.face_seq = index
        stamp = StampedResult(index, result, now, input_seq=index, input_frame=frame,
                              face_seq=self.face_seq,
                              bam_mat=blocked, faces=self.face.face_snapshot())
        shown = self.overlay.project(stamp, frame, blocked=veto, now=now)
        if veto:
            return replace(shown, bbox=(0, 0, 0, 0), mask=np.zeros(frame.shape[:2], dtype=bool))
        if shown.mask is None:
            shown = replace(shown, mask=np.zeros(frame.shape[:2], dtype=bool))
        return shown


def run_tracking(source, engine, bbox, on_frame=None, max_frames=None,
                 visualizer=None, metrics=None, reanchor_every=None,
                 reid_session=None, start_frame=0, guard_upload=False) -> SessionSummary:
    """Chạy vòng lặp: đọc frame → track → overlay → gọi on_frame (trả False = dừng).

    visualizer    : Visualizer (ticket 06) — HUD đầy đủ + ghi video nếu đã open_recorder.
                    None → overlay tối thiểu draw_overlay_minimal (ticket 04).
    metrics       : MetricsLogger (ticket 07) — log FrameRecord mỗi frame.
    reanchor_every: N > 0 → reset + chọn lại bbox mỗi N frame (nhanh hơn, đổi chất lượng
                    memory dài hạn — xem `_maybe_reanchor`). None = tắt (mặc định).
    start_frame   : frame BẮT ĐẦU ĐỌC (12-12) — người dùng tua tới frame có vật rồi chọn ô ở đó.
                    Ô được áp lên frame ĐỌC ĐẦU TIÊN nên phải đọc từ đúng frame ấy.
    """
    summary = SessionSummary(total_frames=0)
    if visualizer is not None:
        # Banner mất dấu phải nói ĐÚNG khả năng (ticket #43).
        visualizer.reid_enabled = reid_session is not None
    src = open_video_source(source, start_frame=start_frame).open()
    try:
        frame = src.read()
        if frame is None:
            raise RuntimeError("Nguồn không đưa được frame nào")
        if metrics is not None:
            # Đường HEADLESS (`./run video|ab|miou` + mọi job web) cũng phải ghi khung: ngưỡng cổng
            # nghi = 0,25×đường chéo nên 1280×720 khác 640×480. Thiếu dòng này thì `run_info` của
            # mọi phiên headless ghi `frame_shape: null` dù khung đã biết (review 24-11, P1).
            # Gọi MỖI frame (so tuple, ~0 chi phí): nguồn có ca đổi độ phân giải giữa phiên
            # (`live_tracking`), nếu chỉ gọi lần đầu thì `frame_shape_doi` luôn 0 = "đã kiểm, không đổi"
            # trong khi chưa hề kiểm (review vòng 2, P2-B).
            metrics.note_frame_shape(frame.shape)
        # 10-12: mốc BẮT ĐẦU bước, cùng định nghĩa với đường `--smooth`. Đường HEADLESS cũng ghi
        # được video theo NHỊP THỰC (`tools/run_live.py`: `pace_realtime=_la_nguon_live(source)` +
        # `--record`) ⇒ thiếu mốc này thì mp4 có nhịp thực mà cột lại TRỐNG, tức vẫn phải đoán ánh xạ
        # — đúng thứ cột này sinh ra để xoá (review độc lập 10-12, P2).
        t_buoc = now_ms()
        result = reid_session.start(frame, bbox) if reid_session is not None else engine.start(frame, bbox)
        state = reid_session.state if reid_session is not None else None
        last_bbox = result.bbox if result.mask.any() else tuple(bbox)
        warn_if_bad_selection(result)
        motion = None
        if guard_upload:
            motion = UploadMotion(frame, bbox, getattr(src, "source_fps", None))
            # Khung đầu giữ ô chọn đỏ. Khởi tạo mẫu ngay trên ảnh được chọn.
            result = motion.project(frame, result, 0)
        if metrics is not None:
            metrics.log(_record_from(result, state, ts_ms=t_buoc))
        verify_cos = cos_truoc = cand_n = None     # frame đầu chưa qua `step()`
        cand_sinh = cand_ncc_loai = None
        ly_do = None                               # lý do quyết định (`Step.ly_do`, 02-12)
        img = _annotate(frame, result, visualizer, state)
        summary.note(result)
        summary.total_frames += 1
        if on_frame is not None and on_frame(img, result) is False:
            return summary

        while max_frames is None or summary.total_frames < max_frames:
            frame = src.read()
            if frame is None:
                break
            t_buoc = now_ms()          # 10-12: mốc BẮT ĐẦU bước (cùng định nghĩa `--smooth`)
            if reid_session is not None:
                step = reid_session.step(frame)
                result, state = step.result, step.state
                reid_score, reacquired = step.reid_score, step.reacquired
                reid_vetoed = bool(getattr(step, "vetoed", False))
                track_cos = getattr(step, "track_cos", None)
                reid_ncc = step.ncc
                # P1 review độc lập 23-11: `run_tracking` (đường HEADLESS — đường DUY NHẤT có
                # `--dump-mask-frames`) không truyền 3 số này ⇒ artifact dùng để ra quyết định A/B
                # có 3 cột LUÔN TRỐNG, tức không trả lời được chính câu hỏi chúng sinh ra để trả lời.
                verify_cos = getattr(step, "verify_cos", None)
                cos_truoc = getattr(step, "cos_truoc_cong", None)
                cand_n = getattr(step, "cand_n", None)
                cand_sinh = getattr(step, "cand_sinh_n", None)
                cand_ncc_loai = getattr(step, "cand_ncc_loai", None)
                ly_do = getattr(step, "ly_do", None)
            else:
                reanchored = _maybe_reanchor(engine, frame, last_bbox,
                                             summary.total_frames, reanchor_every)
                result = reanchored if reanchored is not None else engine.process(frame)
                state = reid_score = reacquired = None
                reid_ncc = None
                reid_vetoed = False
                track_cos = None
                verify_cos = cos_truoc = cand_n = None
                cand_sinh = cand_ncc_loai = None
                ly_do = None
            if result.mask.any():
                last_bbox = result.bbox
            if motion is not None:
                # Chỉ thay kết quả xuất video. Không dùng ô suy ra để khởi tạo lại SAM2.
                result = motion.project(frame, result, summary.total_frames, reid_vetoed)
                ly_do = ly_do or motion.overlay.reason
                if motion.overlay.guard is not None and motion.overlay.reason != "blocked":
                    track_cos = motion.overlay.guard.last_similarity
                if not result.mask.any():
                    reacquired = False
            if metrics is not None:
                metrics.log(_record_from(result, state, reid_score, reacquired, reid_ncc,
                                         vetoed=reid_vetoed, track_cos=track_cos,
                                         verify_cos=verify_cos, cos_truoc_cong=cos_truoc,
                                         cand_n=cand_n, cand_sinh_n=cand_sinh,
                                         cand_ncc_loai=cand_ncc_loai, ly_do=ly_do,
                                         ts_ms=t_buoc))
            img = _annotate(frame, result, visualizer, state, reid_score, reid_vetoed)
            summary.note(result)
            summary.total_frames += 1
            if on_frame is not None and on_frame(img, result) is False:
                break
    finally:
        src.close()
    return summary


@dataclass
class InteractiveSummary:
    """Số liệu 1 phiên tương tác (frame chọn không đếm, chỉ đếm frame đã track)."""

    processed: int = 0
    # 23-11-2026 (review 3 ý kiến): ô chọn ĐẦU TIÊN của người dùng, hệ `(x1, y1, x2, y2)`.
    # Vì sao phải lưu: `./run demoip` KHÔNG truyền `--bbox` (người dùng kéo chuột) ⇒ trước đây
    # `run_info` không có bbox nào ⇒ **không replay được phiên nào** (mà video `--record` lại đã
    # cháy HUD nên cũng không dùng làm nguồn thô được).
    prompt_bbox: Optional[Tuple[int, int, int, int]] = None
    reselect_n: int = 0        # số lần người dùng bấm `r` chọn lại giữa phiên
    # 24-11 (ticket #47): số frame ĐÃ PHÁT ở trạng thái "chưa xác minh" của cổng nghi. Đường WEB đã
    # có (`status.json: chua_xac_minh_n`); đường CLI (`./run demoip`) trước đây KHÔNG đếm ⇒ mọi tuyên
    # bố "44,3 % → 10,6 % + 33,7 %" chỉ kiểm được bằng replay trên CSV. `0` = chưa từng (KHÔNG phải
    # "chưa đo" — cổng không bật thì đúng là 0).
    chua_xac_minh_n: int = 0
    # 28-11: số bước ĐÃ PHÁT bị cổng MẶT ẩn mask (vùng bám là khuôn mặt dù ô chọn không phải mặt).
    # Có số này mới kiểm được "cổng có bắt đúng ca bám mặt không" bằng artifact của chính phiên,
    # không phải suy từ video. `0` = chưa từng ẩn.
    bam_mat_n: int = 0
    # 30-11: cổng MẶT có model chạy được không (`None` = cổng tắt / chưa dò, `False` = cổng CÂM vì
    # thiếu/hỏng model YuNet). `cau_hinh.cong_mat = true` + `bam_mat_n = 0` đọc y như "cổng bật, chưa
    # gặp mặt" khi cổng câm ⇒ đường CLI phải tự khai (`run_info: cong_mat_hieu_luc`).
    cong_mat_co_model: Optional[bool] = None
    # 30-11: số bước **worker đã HỎI** cổng MẶT (kể cả bước không dò tới YuNet vì mask rỗng / ô suy
    # biến). Đếm Ở LUỒNG SUY LUẬN — cùng nguồn với `cong_mat_co_model` — nên hai khoá không thể mâu
    # thuẫn; đếm ở vòng hiển thị thì `co_model = True` + `cham_n = 0` vẫn xảy ra và lại đọc thành "phiên
    # thoát trước khi chọn ô" (review độc lập 30-11, P2-1). Vì thế nó có thể LỚN HƠN `processed`, và
    # **không** phải số bước dò được mặt: cấm làm mẫu số recall.
    # Nhờ nó `cong_mat_co_model = None` còn phân biệt được "phiên thoát trước khi chọn ô" (`0`) với
    # "cổng sống nhưng chưa lần nào dò tới model" (`> 0`) — ticket `hieu-luc-null-hai-nghia`.
    # ⚠ Ngoại lệ của `cham_n = 0`: ô CHỌN phủ mặt ⇒ `chon()` đã `detect()` (`co_model = true`) mà cổng
    # bị TẮT nên chưa bước nào được hỏi ⇒ `(co_model = true, cham_n = 0, tat_do_o_chon = true)`. Đọc
    # `tat_do_o_chon` mới tách được ca đó (review độc lập 30-11, P3).
    cong_mat_cham_n: Optional[int] = None
    # 30-11: ô CHỌN (ít nhất một lần) phủ khuôn mặt ⇒ cổng bị TẮT. Sticky, cùng nghĩa với NHÁNH `chon()`
    # của đường web (`LiveStatus.cong_mat_tat_do_o_chon`); nhánh `confirm` của web cũng tắt cổng mà
    # KHÔNG đặt cờ ⇒ hở đã biết (`ticket-web-confirm-tat-cong-khong-khai`). `None` = không có cổng.
    cong_mat_tat_do_o_chon: Optional[bool] = None
    # 05-12: số đếm của trace ghép ảnh→kết quả→lần vẽ (`--box-trace`). `None` = trace TẮT, KHÔNG
    # phải "0 dòng" — phân biệt này là bắt buộc (AGENTS §6: `0` là "đo được 0", `None` là "chưa đo").
    box_trace: Optional[dict] = None


def _canh_bao_neu_chon_mat(frame, bbox, visualizer=None) -> None:
    """In cảnh báo nếu ô vừa chọn phủ KHUÔN MẶT (plan 21-11; đo: ô chọn trùng mặt IoU 0,768).

    Chỉ CẢNH BÁO, không sửa ô: bám mặt là hợp lệ nếu người dùng muốn thế. Fail-open — `face_guard`
    nuốt mọi lỗi để cảnh báo phụ không làm chết phiên demo.
    """
    try:
        from src.face_guard import kiem_o_chon

        x1, y1, x2, y2 = (int(v) for v in bbox)
        cau, mat = kiem_o_chon(frame, (x1, y1, max(1, x2 - x1), max(1, y2 - y1)))
        if cau:
            print(cau, flush=True)
        if mat is not None and visualizer is not None:
            visualizer.canh_bao_o_chon_phu_mat(mat)
    except Exception:                          # fail-open: không được giết phiên vì cảnh báo
        pass


def run_interactive(source, engine, selector, display, max_frames=None,
                    preselect_bbox=None, on_result=None,
                    visualizer=None, metrics=None, reanchor_every=None,
                    reid_session=None, *, settle_steps=None, lost_reset_streak=None,
                    round_trip_steps=None,
                    max_jump_ratio=None, start_frame=0) -> InteractiveSummary:
    """Vòng lặp tương tác: chọn ô bằng chuột → track → r chọn lại → q/ESC thoát.

    source   : nguồn video (truyền vào open_video_source).
    engine   : TrackerEngine (có start/process/reset) — hoặc duck-type tương tự.
    selector : PromptSelector; caller gắn vào window bằng
               cv2.setMouseCallback(window, selector.on_mouse). Test có thể pre-arm bbox.
    display  : callable(img, mode) -> key (int); mode là 'select' hoặc 'track'.
               Trả QUIT_KEYS để thoát; với chạy thực đây là cv2.imshow + waitKey.
    max_frames: gioi han so frame da track (chon lai van duoc qua gioi han).
    preselect_bbox: (x1,y1,x2,y2) arm sẵn vào selector sau khi bind frame (từ --bbox) —
               track ngay không cần kéo chuột. None = để người dùng kéo chuột.
    on_result: callable(TrackingResult) gọi sau mỗi start/process — để caller log số liệu
               (ms, bbox...) mà display callback không cần biết result.
    visualizer: Visualizer (ticket 06) cho HUD đầy đủ + ghi video; r chọn lại sẽ reset()
               quỹ đạo. None → overlay tối thiểu như ticket 04.
    metrics   : MetricsLogger (ticket 07) — log FrameRecord mỗi frame track (kể cả mất dấu).
    reanchor_every: N > 0 → reset + chọn lại bbox mỗi N frame (nhanh hơn, đánh đổi memory).
    start_frame: frame BẮT ĐẦU ĐỌC (12-12). Người dùng tua tới frame có vật rồi chọn ô ở đó; ô
               được áp lên frame ĐỌC ĐẦU TIÊN, nên phải đọc từ đúng frame ấy. 0 = từ đầu.
    Output   : InteractiveSummary(processed = số frame đã track).
    """
    if visualizer is not None:
        # Banner mất dấu phải nói ĐÚNG khả năng (ticket #43).
        visualizer.reid_enabled = reid_session is not None
    summary = InteractiveSummary()
    src = open_video_source(source).open()
    try:
        frame = src.read()
        if frame is None:
            raise RuntimeError("Nguồn không đưa được frame nào")
        selector.bind(frame)
        if metrics is not None:
            metrics.note_frame_shape(frame.shape)   # trần cổng = 0,25×đường chéo ⇒ phụ thuộc khung
        if preselect_bbox is not None:
            # arm bbox chỉ định sẵn qua đúng đường sự kiện chuột (chuẩn hoá + min-size)
            selector.on_mouse(cv2.EVENT_LBUTTONDOWN, preselect_bbox[0], preselect_bbox[1], 0, None)
            selector.on_mouse(cv2.EVENT_LBUTTONUP, preselect_bbox[2], preselect_bbox[3], 0, None)
        mode = "select"
        last_result = None
        # Cổng "nghi đổi đối tượng" CÓ NHỚ (21-11): báo 1 lần ⇒ ẩn overlay tới khi người dùng bấm
        # `r` (chọn lại) hoặc `c` (xác nhận vẫn đúng). Không nhớ thì cảnh báo vô dụng: đo trên
        # `demoip_1121-121732`, cổng báo đúng ở f178 rồi hệ vẽ mask SAI 65 frame mà không báo lại.
        # `settle_steps=None` ⇒ mặc định của `IdentityWatch`; có mặt để `--settle-steps` đổi được
        # hành vi thật (review độc lập 24-11: `run_info` ghi `settle_steps=8` mà không có cờ nào).
        from src.identity_guard import DEFAULT_ROUND_TRIP_STEPS, DEFAULT_SETTLE_STEPS

        watch = IdentityWatch(
            settle_steps=DEFAULT_SETTLE_STEPS if settle_steps is None else settle_steps,
            **({} if lost_reset_streak is None else {"lost_reset_streak": lost_reset_streak}),
            **({} if max_jump_ratio is None else {"max_jump_ratio": max_jump_ratio}),
            # 25-11: cùng luật với CLI (xem `src/identity_guard.py` mục ROUND-TRIP).
            round_trip_steps=(DEFAULT_ROUND_TRIP_STEPS if round_trip_steps is None
                              else round_trip_steps),
        )
        switch = False
        # Đồng hồ thực giữa 2 lần đẩy cổng ⇒ `step_seconds` cho luật "bước dài bất thường" (25-11).
        _truoc_cong = None
        last_nghi = False          # trạng thái nghi đã báo xuống `ReIdSession` (chống gửi lặp)
        # Ô của CHÍNH frame bật cờ nghi (ô model vừa đưa ra ở cú nhảy) — KHÔNG phải ô trước cú nhảy;
        # `c` = "vùng đang hiện là đúng" nên neo vào ô đó mới khớp ý người dùng (P1 review 23-11).
        bbox_luc_nghi = None

        def _bao_nghi(co):
            """Báo cờ nghi cho `ReIdSession` — CHỈ khi đổi (xem `smooth_display` cùng luật)."""
            nonlocal last_nghi, bbox_luc_nghi
            if co and not last_nghi and reid_session is None:
                print("[WARN] cổng NGHI ĐỔI ĐỐI TƯỢNG bật nhưng KHÔNG có Re-ID (thiếu --reid) ⇒ hệ "
                      "không tự tìm lại được; bấm r rồi kéo chọn lại ô quanh vật.")
            if co and not last_nghi:
                bbox_luc_nghi = (tuple(last_result.bbox)
                                   if (last_result is not None and last_result.mask.any()) else None)
            if co != last_nghi:
                last_nghi = co
                if reid_session is not None:
                    reid_session.set_suspicious(co)
        state = reid_score = reacquired = None  # trạng thái tái nhận diện (None khi không bật)
        reid_vetoed = False                 # frame này có ứng viên bị bỏ vì trùng khuôn mặt
        track_cos = None                    # cos với neo danh tính (plan 21-11, log-only)
        verify_cos = None                   # cos của cổng XÁC MINH mask-vs-mask (23-11, log-only)
        cos_truoc = None                    # cos cao nhất chấm TRƯỚC mọi cổng (23-11, log-only)
        cand_n = None                       # số ứng viên đã chấm ở frame này (23-11, log-only)
        ly_do = None                        # lý do quyết định của vòng tìm lại (02-12)

        while max_frames is None or summary.processed < max_frames or mode == "select":
            if mode == "select":
                img = selector.draw(frame)
                # 12-12 (yêu cầu người dùng): *"bỏ dòng text phía trên TRACK gì đó"* ⇒ KHÔNG in gợi
                # ý phím lên ảnh nữa (cả `[TRACK] ...` lẫn `[chọn ô] ...`). Phím vẫn dùng được;
                # chỉ bỏ chữ. Người dùng đã biết phím sau lần đầu, còn video demo thì không nên
                # mang dòng hướng dẫn kỹ thuật.
                key = chuan_hoa_phim(display(img, "select"))
                if key in QUIT_KEYS:
                    break
                if selector.has_bbox():
                    bbox = selector.take_bbox()
                    # 23-11: lưu ô chọn ĐẦU TIÊN + đếm số lần chọn lại (để replay/giải thích phiên)
                    if summary.prompt_bbox is None:
                        summary.prompt_bbox = tuple(int(v) for v in bbox)
                    else:
                        summary.reselect_n += 1
                    _canh_bao_neu_chon_mat(frame, bbox, visualizer)
                    last_result = (reid_session.start(frame, bbox) if reid_session is not None
                                   else engine.start(frame, bbox))
                    # Phiên bám MỚI ⇒ xoá trạng thái nghi của phiên trước (nếu không, ô vừa chọn
                    # lại vẫn bị ẩn và người dùng tưởng hệ hỏng).
                    watch.reset()
                    switch = False
                    state = reid_session.state if reid_session is not None else None
                    reid_score = reacquired = None
                    last_bbox = last_result.bbox if last_result.mask.any() else tuple(bbox)
                    warn_if_bad_selection(last_result)
                    summary.processed += 1
                    if on_result is not None:
                        on_result(last_result)
                    if metrics is not None:
                        metrics.log(_record_from(last_result, state))
                    mode = "track"
            else:  # track
                if visualizer is not None:
                    img = visualizer.update(frame, last_result, switch_warning=switch,
                                            chua_xac_minh=watch.chua_xac_minh,
                                            reid_state=state, reid_score=reid_score,
                                            reid_vetoed=reid_vetoed)
                else:
                    img = draw_overlay_minimal(frame, last_result)
                # 12-12: bỏ dòng "[TRACK] r: chon lai | c: van dung | q/ESC: thoat" (yêu cầu
                # người dùng). Phím vẫn hoạt động như cũ.
                key = chuan_hoa_phim(display(img, "track"))
                if key in QUIT_KEYS:
                    break
                if key == CONTINUE_KEY and (watch.nghi or watch.chua_xac_minh):
                    # "vẫn đúng đối tượng": xoá nghi, KHÔNG chọn lại ô (giữ nguyên phiên bám).
                    # 24-11 (review P1-a): thêm `chua_xac_minh` — nếu không, HUD mời bấm `c` mà `c`
                    # không có tác dụng ⇒ kẹt trạng thái tới hết phiên.
                    da_chua_xac_minh = watch.chua_xac_minh
                    watch.reset()
                    _bao_nghi(False)
                    switch = False
                    # Từ 23-11: cờ nghi khiến session BỎ track (đi tìm lại) ⇒ "tiếp tục" phải NEO LẠI
                    # engine ở ô vừa bị nghi, không chỉ xoá cờ.
                    if reid_session is not None and bbox_luc_nghi is not None:
                        last_result = reid_session.start(frame, bbox_luc_nghi)
                        state = reid_session.state
                    last_bbox = bbox_luc_nghi
                    # 24-11: đừng nối quỹ đạo qua cú nhảy (xem `Visualizer.clear_trajectory`).
                    if visualizer is not None and da_chua_xac_minh:
                        visualizer.clear_trajectory()
                    print("[track] da xac nhan: tiep tuc bam doi tuong hien tai")
                    continue
                if key == RESET_KEY:
                    watch.reset()
                    _bao_nghi(False)
                    engine.reset()
                    if reid_session is not None:
                        reid_session.reset()
                    state = reid_score = reacquired = None
                    reid_vetoed = False   # P1 vòng 2: đừng giữ lý do veto của phiên trước
                    last_bbox = None
                    selector.bind(frame)  # chọn lại trên frame hiện tại
                    if visualizer is not None:
                        visualizer.reset()  # quỹ đạo đối tượng cũ bỏ đi
                    mode = "select"
                    continue
                frame = src.read()
                if frame is None:
                    break
                if reid_session is not None:
                    step = reid_session.step(frame)
                    last_result, state = step.result, step.state
                    reid_score, reacquired = step.reid_score, step.reacquired
                    # P1 review vòng 2: nhánh này từng KHÔNG gán ⇒ HUD không bao giờ nói lý do veto
                    # và (vì reid_score = -1 khi mọi ứng viên bị bỏ) còn in "chua co ung vien…".
                    reid_vetoed = bool(getattr(step, "vetoed", False))
                    track_cos = getattr(step, "track_cos", None)
                    verify_cos = getattr(step, "verify_cos", None)
                    cos_truoc = getattr(step, "cos_truoc_cong", None)
                    ly_do = getattr(step, "ly_do", None)
                    cand_n = getattr(step, "cand_n", None)
                    cand_sinh = getattr(step, "cand_sinh_n", None)
                    cand_ncc_loai = getattr(step, "cand_ncc_loai", None)
                    if reacquired:
                        # Re-ID đã tìm lại được đối tượng và xác nhận danh tính ⇒ xoá nghi, đặt lại mốc
                        watch.reset()
                        switch = False
                        last_bbox = tuple(last_result.bbox) if last_result.mask.any() else None
                else:
                    reanchored = _maybe_reanchor(engine, frame, last_bbox,
                                                 summary.processed, reanchor_every)
                    last_result = reanchored if reanchored is not None else engine.process(frame)
                    state = reid_score = reacquired = None
                    reid_vetoed = False
                    track_cos = None
                    verify_cos = cos_truoc = cand_n = None
                    cand_sinh = cand_ncc_loai = None
                    ly_do = None
                if not reacquired:
                    co_mask = bool(last_result.mask is not None and last_result.mask.any())
                    _bay_gio = time.monotonic()
                    _buoc_s = None if _truoc_cong is None else (_bay_gio - _truoc_cong)
                    _truoc_cong = _bay_gio
                    watch.update(last_bbox, last_result.bbox, frame.shape[:2], co_mask=co_mask,
                                 step_seconds=_buoc_s)
                    # WARN + banner CHỈ khi cổng thật sự chấm cú nhảy (bước đầu của phiên bám mới
                    # sau khi vật rời khung được MIỄN chấm) — 24-11.
                    if watch.vua_bao:
                        _switch_warning(last_bbox, last_result.bbox)
                    switch = watch.nghi        # xem `smooth_display`: banner = trạng thái latch
                    if co_mask:
                        last_bbox = last_result.bbox
                    else:
                        last_bbox = (0, 0, 0, 0)
                # Cổng hiển thị vừa đổi trạng thái ⇒ báo xuống Re-ID (chỉ khi ĐỔI): `True` = ngừng
                # tin track hiện tại (session bỏ track + đi tìm lại), `False` = hết nghi.
                if watch.nghi != last_nghi:
                    _bao_nghi(watch.nghi)
                summary.processed += 1
                # ticket #47: đếm frame "chưa xác minh" (khác "đang nghi") cho CẢ hai đường CLI.
                if watch.chua_xac_minh:
                    summary.chua_xac_minh_n += 1
                if on_result is not None:
                    on_result(last_result)
                if metrics is not None:
                    # Vẫn LOG kết quả THẬT (không che số) + cờ đã ẩn overlay hay chưa ⇒ đo được
                    # "ẩn bao nhiêu frame" và soi lại từ CSV xem ẩn có đúng.
                    metrics.log(_record_from(last_result, state, reid_score, reacquired,
                                             vetoed=reid_vetoed, track_cos=track_cos,
                                             nghi_doi_tuong=True if watch.nghi else None,
                                             verify_cos=verify_cos,
                                             cos_truoc_cong=cos_truoc, cand_n=cand_n,
                                             cand_sinh_n=cand_sinh,
                                             cand_ncc_loai=cand_ncc_loai, ly_do=ly_do))
                # 24-11: quỹ đạo KHÔNG được nối qua cú nhảy (cùng luật `smooth_display`).
                if watch.nghi and visualizer is not None:
                    visualizer.clear_trajectory()
    finally:
        src.close()
    return summary
