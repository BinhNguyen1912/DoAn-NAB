"""
Chế độ hiển thị MƯỢT (tách luồng) — để demo webcam realtime trên CPU (ADR-0002).

Vấn đề: SAM 2 trên CPU mất 0.4–3 s/frame. Nếu đọc → suy luận → hiển thị tuần tự thì cửa sổ
giật đúng bằng tốc độ model (0.3–2 FPS) — người xem thấy "di chuyển mãi mới nhích".

Giải pháp (3 luồng):
  1. `LatestFrameSource` — luồng capture: liên tục đọc frame MỚI NHẤT từ nguồn (webcam),
     giữ 1 frame + mốc thời gian. Luôn có frame tươi để hiển thị ở 30 FPS.
  2. `InferenceWorker` — luồng suy luận: lấy frame mới nhất đem `engine.start/process`; xong
     thì ghi kết quả kèm mốc thời gian (bỏ qua frame nếu model còn bận — không xếp hàng).
  3. Luồng chính (display loop) — OpenCV chỉ cho 1 luồng dùng GUI: vẽ frame mới nhất + overlay
     của lần suy luận gần nhất, HUD ghi rõ "Overlay: N ms trước".

Trung thực (ADR-0002): video mượt 30 FPS nhưng mask/ô bao là của lần suy luận gần nhất
— tuổi overlay luôn hiển thị trên HUD, và metrics vẫn ghi đúng độ trễ thật từng lần suy luận.

Input  : VideoSource (webcam/RTSP/file), TrackerEngine, PromptSelector, callback display(img, mode),
         Visualizer, MetricsLogger.
Output : InteractiveSummary(processed = số lần suy luận đã chạy).
"""
import dataclasses
import threading
import time
from dataclasses import dataclass, field

from src.box_smoother import BoxSmoother
from src.metrics_logger import now_ms
from src.box_trace import BoxTrace, ms
from src.motion_overlay import MotionOverlay
from src.motion_search import MotionSearch
from src.pen_recovery import PenRecovery
from src.live_pipeline import (
    InteractiveSummary, QUIT_KEYS, RESET_KEY, _record_from,
    CONTINUE_KEY, IdentityWatch, _switch_warning, warn_if_bad_selection, chuan_hoa_phim,
)
from src.track_identity import NeoDanhTinh, cos_voi_neo
from src.video_source import open_video_source

_DISPLAY_SLEEP = 1.0 / 30  # nhịp vẽ ~30 FPS
# Số lần thử lại một ngoại lệ suy luận TRƯỚC khi bỏ ô và về chế độ chờ chọn (review vòng 2, 23-11).
_LOI_THU_LAI = 3


class LatestFrameSource:
    """Luồng capture: luôn giữ frame MỚI NHẤT + mốc thời gian (không xếp hàng frame cũ)."""

    def __init__(self, source, max_fps=None, stop_when_exhausted=False):
        """source: đối tượng có read()/close() (VideoSource đã open).

        `max_fps`: TRẦN số lần đọc nguồn mỗi giây (`None` = không chặn).
        Vì sao có (plan 24-11, việc 3): vòng này đọc **hết tốc lực**, đo trên relay ảnh JPEG
        localhost = **293 lần/s** cho một nguồn chỉ phát **~16 fps** ⇒ 18 lần giải mã JPEG vô ích
        mỗi khung, 1,6 MB/s loopback, và **0,36 lõi (8 % của 4,3 lõi)** trong khi model đã ăn 85 %.
        Ngủ theo **mốc ĐẦU vòng** (bài học relay AGENTS §6: đừng `sleep(interval)` sau khi đã làm
        việc, vì chu kỳ = công việc + interval ⇒ chậm hơn `max_fps` một cách âm thầm).
        """
        self._source = source
        self._max_fps = float(max_fps) if max_fps else None
        self._frame = None
        self._ts = 0.0
        # Mốc `perf_counter_ns` của lần đọc THÀNH CÔNG gần nhất + số thứ tự lần đọc. Tách khỏi
        # `_ts` (monotonic, đồng hồ khác) để trace/`result_data_age_ms` có cùng một thang thời gian;
        # `_ts` giữ nguyên nghĩa cũ cho artifact hiện có.
        self._ts_ns = None
        self._seq = 0
        # Nguồn CẠN (file hết) khác nguồn LIVE hỏng tạm thời. Mặc định `False` = giữ hành vi cũ
        # (nguồn file quay vòng/treo ở frame cuối) để artifact cũ tái lập được. `True` = dừng hẳn
        # khi nguồn cạn — cần cho A/B trên file: đo được 1 790 bước suy luận trên CÙNG một ảnh cuối
        # trong 182 s, bbox đứng yên 1 756 frame mà score vẫn 7,2 ⇒ "số" đó không phải phép đo.
        self._stop_when_exhausted = bool(stop_when_exhausted)
        self.exhausted = False
        self._so_lan_trat = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self.frames_captured = 0
        self.started_at = 0.0

    def start(self):
        self.started_at = time.monotonic()
        self._thread = threading.Thread(target=self._loop, name="capture", daemon=True)
        self._thread.start()
        return self

    def _loop(self):
        while not self._stop.is_set():
            moc = time.monotonic()               # mốc ĐẦU vòng, trước khi đọc
            frame = self._source.read()
            if frame is None:
                if self._stop_when_exhausted:
                    # Hai lần trượt LIÊN TIẾP mới kết luận cạn: nguồn mạng có thể trượt một nhịp.
                    self._so_lan_trat += 1
                    if self._so_lan_trat >= 2:
                        self.exhausted = True
                        return
                # nguồn cạn (file) → nghỉ ngắn rồi thử lại (hành vi cũ)
                time.sleep(0.02)
                continue
            self._so_lan_trat = 0
            with self._lock:
                self._frame = frame
                self._ts = time.monotonic()
                self._ts_ns = time.perf_counter_ns()
                self._seq += 1
                self.frames_captured += 1
            if self._max_fps:
                con_lai = moc + 1.0 / self._max_fps - time.monotonic()
                # `self._stop.wait(...)`: `time.sleep` không ngắt được ⇒ `stop()` có thể join hết hạn
                # 2 s (khi `max_fps` nhỏ) rồi `close()` chạy trong lúc thread còn `read()` ⇒ nguồn ném
                # RuntimeError sau Ctrl+C (P3 review 24-11). `wait` trả True ngay khi có tín hiệu dừng.
                if con_lai > 0 and self._stop.wait(con_lai):
                    return

    def latest(self):
        """(frame, ts) mới nhất hoặc (None, 0.0)."""
        with self._lock:
            return self._frame, self._ts

    def latest_stamped(self):
        """`(frame, seq, ts_ns)` — cùng lần đọc, cùng `perf_counter_ns` với trace.

        Vì sao phải lấy frame+seq+mốc trong MỘT lock: đọc `latest()` rồi mới hỏi `seq` là hai lần
        chụp trạng thái khác nhau ⇒ trace ghi ảnh A mà model ăn ảnh B (đúng lỗi ghép frame cần
        chống). `ts_ns = None` khi chưa đọc được frame nào.
        """
        with self._lock:
            return self._frame, self._seq, self._ts_ns

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self._source.close()


@dataclass
class StampedResult:
    """Kết quả suy luận + mốc thời gian + số thứ tự (để không consume trùng)."""

    seq: int
    result: object
    computed_at: float
    # 10-12: mốc `_now_ms()` lúc bước VOS **BẮT ĐẦU** (trước `engine.start/process`) — cột CSV `ts_ms`.
    # KHÔNG phải `computed_at` (mốc lúc XONG): đoạn [bắt đầu, xong] mới là cửa sổ frame có thể mang mask
    # của bước này khi ghi video theo nhịp thực. `None` = đường không khai (giữ tương thích).
    started_at_ms: float | None = None
    # Cổng MẶT của ĐÚNG bước này, CHỐT lúc publish (30-11). Trước đó vòng hiển thị gọi
    # `worker.bam_mat()` / `worker.do_gan_day()` SAU khi publish, mà publish xong worker chạy
    # `kiem()` cho kết quả KẾ TIẾP ⇒ dòng CSV của `seq N` mang nguyên liệu của bước `N+1`
    # (ticket `.scratch/cong-mat/ticket-cong-mat-lech-buoc-smooth-display.md`).
    bam_mat: bool = False
    gan_day: dict = field(default_factory=dict)
    # Cùng lý do (30-11, P2 review vòng 4): 9 cột re-ID/nội bộ khác cũng từng được đọc từ `worker.*()`
    # SAU publish ⇒ dòng của bước N mang số của bước N+1. Đã ĐO: 3/13 dòng của một phiên khoẻ (vòng
    # hiển thị 250 ms/bước) lệch kiểu này. Chốt ở CÙNG khoá với `bam_mat`/`gan_day`.
    reid: dict = field(default_factory=dict)
    # Bước này cổng MẶT có được HỎI không (kể cả khi nó trả sớm vì mask rỗng / ô suy biến ⇒ KHÔNG dò
    # tới YuNet). Cờ TỪNG BƯỚC — nhưng **hiện CHƯA vào CSV lẫn HUD** (nợ P3-8, ticket
    # `.scratch/cong-mat/ticket-do-luong-cong-mat-ba-duong.md`): `metrics.log()` không nhận khoá này và
    # `visualizer.render()` cũng không. Đừng trích nó như "số đã có trong artifact"; muốn tái lập
    # `run_info.cong_mat_cham_n` offline thì phải thêm cột vào `metrics_logger` trước.
    # Số tổng (`run_info.cong_mat_cham_n`) KHÔNG cộng từ đây mà lấy từ `InferenceWorker.cham_cong_n()` —
    # cùng nguồn với `hieu_luc()`; cộng ở vòng hiển thị thì hai khoá của cùng một câu hỏi có hai nguồn và
    # `hieu_luc = true` + `cham_n = 0` vẫn xuất hiện (review độc lập 30-11, P2-1).
    cham_cong: bool = False
    # EPOCH xử lý của ĐÚNG kết quả này, chốt lúc publish (05-12). Phải nằm ở đây, không đọc
    # `worker.epoch()` lúc render: worker có thể đã nhận `set_bbox()` cho vật MỚI trong lúc vòng vẽ
    # còn đang cầm kết quả CŨ ⇒ hai số luôn bằng nhau và trace mất đúng ca nó sinh ra để bắt
    # (review độc lập 05-12, P1#2).
    epoch: int = 0
    input_seq: int = 0
    input_frame: object = field(default=None, repr=False, compare=False)
    faces: tuple = ()
    face_seq: int | None = None

    @property
    def age_ms(self) -> float:
        return (time.monotonic() - self.computed_at) * 1000.0


class InferenceWorker:
    """Luồng suy luận: luôn lấy frame mới nhất, không xếp hàng; đổi đối tượng = set_bbox()."""

    def __init__(self, engine, frame_source, reid_session=None, frozen_poll_interval=0.04,
                 cong_mat=None, trace_path=None):
        self._engine = engine
        self._frames = frame_source
        self._reid = reid_session       # ReIdSession (ADR-0003) — None = không tái nhận diện
        # Cổng "vùng đang bám là KHUÔN MẶT" (`src/face_guard.CongMat`, 28-11). `None` = TẮT.
        # Đặt ở luồng SUY LUẬN chứ không ở vòng hiển thị: YuNet 28,9 ms/lần, mà vòng hiển thị chạy
        # ~20-30 fps ⇒ dò trong đó là rơi khung; ở đây bước VOS đã 117 ms nên 29 ms là +25 % bước.
        self._cong_mat = cong_mat
        self._face_seq = None
        self._bam_mat = False           # bước gần nhất: vùng bám LÀ mặt (⇒ tầng vẽ không chiếu)
        self._cho_phep_bam_mat = False  # ô CHỌN phủ mặt ⇒ người dùng muốn bám mặt, cổng thôi áp
        # Đã TỪNG chọn ô phủ mặt ⇒ cổng bị tắt ít nhất một lần. Sticky, cùng nghĩa với
        # `LiveStatus.cong_mat_tat_do_o_chon` của đường web: hai artifact cùng tên không được nói hai
        # chuyện khác nhau.
        self._tat_do_o_chon = False
        # Số bước worker ĐÃ HỎI cổng trong phiên — đếm ở ĐÂY, không ở vòng hiển thị (P2-1 review 30-11:
        # hai nguồn cho hai khoá của cùng một câu hỏi ⇒ `hieu_luc = true` + `cham_n = 0` vẫn xảy ra).
        self._cham_cong_n = 0
        # Chỉ `start` (vật MỚI) mới được chấm lại ô chọn; `reanchor` ("vẫn đúng") giữ nguyên phán
        # quyết, nếu không `chon()` thấy mặt trong ô đang bám ⇒ cổng TỰ TẮT đúng lúc người dùng
        # xác nhận (review độc lập 28-11).
        self._can_chon_cong = True
        self._frozen_poll = float(frozen_poll_interval)  # nhịp vòng khi đóng băng (xem _loop)
        # Ghi trace cho MỖI lần suy luận + MỖI lần vẽ (`None` = tắt, hành vi cũ).
        self._trace = BoxTrace.mo(trace_path)
        # EPOCH xử lý (≠ target id): tăng mỗi lần chọn lại/clear/reanchor. Kết quả suy luận xong
        # SAU khi epoch đã đổi vẫn có thể tới publish ⇒ trace phải ghi epoch của chính nó để phía
        # đọc biết dòng đó có còn thuộc vật đang bám không (P1 audit plan 05-12).
        self._epoch = 0
        self._lock = threading.Lock()
        self._stamped = None
        self._bbox = None            # bbox đang track (None = chưa chọn → không suy luận)
        self._pending = None         # yêu cầu từ main thread: ("start", bbox) | ("clear", None)
        self._stop = threading.Event()
        self._thread = None
        self._seq = 0
        self.inference_count = 0
        self._started = False   # engine đã start với bbox hiện tại chưa
        self._reid_state = None
        self._reid_score = None
        self._reid_ncc = None
        self._reid_vetoed = False
        self._track_cos = None
        self._verify_cos = None
        self._cos_truoc_cong = None
        self._cand_n = None
        # 02-12: lý do quyết định của vòng tìm lại (`Step.ly_do`) — chốt cùng snapshot với 9 khoá
        # trên, cùng lý do (đọc sau publish là đọc số của bước KẾ TIẾP).
        self._ly_do = None
        # 28-11: NEO ngoại hình dùng CHUNG cho cả đường CÓ re-ID và KHÔNG re-ID. Trước 28-11 phép
        # chấm `cos` chỉ nằm trong nhánh re-ID ⇒ 0/1 224 dòng CSV của 6 phiên `demoip_1127-*` có
        # `track_cos`, tức đường demo (`--no-reid`, cấu hình đang dùng) không có tín hiệu nào phân
        # biệt "vùng còn là vật" với "vùng đã bám sang vật khác" — phiên `demoip_1127-223612` bám
        # nhầm từ cục TRẮNG sang cục XANH rồi ở lại đó tới hết phiên.
        self._neo = NeoDanhTinh()
        self._loi_lien_tiep = 0      # số lần `step()`/`process()` ném LIÊN TIẾP (0 = đang khoẻ)
        self._reacquired = False
        self._pending_suspicious = None   # yêu cầu đổi cờ "nghi" từ main thread (None = không có)
        self._search = None
        self._missing = False

    def request_search(self, search, missing):
        """Vòng vẽ chỉ gửi tín hiệu, việc tìm và neo lại thuộc luồng suy luận."""
        with self._lock:
            if self._pending is None and self._reid is None:
                self._search = search
                self._missing = missing

    def start(self):
        self._thread = threading.Thread(target=self._loop, name="inference", daemon=True)
        self._thread.start()
        return self

    def set_bbox(self, bbox):
        """Yêu cầu bắt đầu/chọn lại đối tượng.

        CHỈ ghi yêu cầu — mọi thao tác trên engine do luồng suy luận thực hiện, vì gọi
        `engine.reset()` từ main thread trong lúc model đang chạy sẽ phá state
        (`TypeError: 'NoneType' object is not subscriptable`) — bug thật gặp 18-10.
        """
        with self._lock:
            self._pending = ("start", tuple(bbox))
            self._search = None
            self._missing = False
            self._stamped = None

    def clear(self):
        """Dừng suy luận, quay về chế độ chờ chọn đối tượng (phím r).

        Xoá luôn kết quả cũ để vòng hiển thị trở về chế độ chọn (bug thật 18-10:
        không xoá → màn hình vẫn ở chế độ track nên không kéo chọn lại được).
        """
        with self._lock:
            self._pending = ("clear", None)
            self._search = None
            self._missing = False
            self._stamped = None
            self._bbox = None
            self._started = False

    def is_tracking(self):
        """Đang có đối tượng để bám hay không (main thread dùng để quyết định chế độ hiển thị)."""
        with self._lock:
            return self._bbox is not None

    def latest_result(self):
        with self._lock:
            return self._stamped

    def trace_summary(self):
        """Số đếm trace để `summary.json` tự khai; `None` = trace tắt (KHÔNG phải "0 dòng")."""
        if self._trace is None:
            return None
        return self._trace.summary()

    def epoch(self):
        """Số hiệu lượt xử lý hiện tại (tăng ở mỗi start/reanchor/clear)."""
        with self._lock:
            return int(self._epoch)

    def reanchor(self, bbox):
        """Neo lại engine ở `bbox` nhưng **GIỮ** mẫu tham chiếu của Re-ID.

        Dùng cho phím `c` ("vẫn đúng, tiếp tục"): người dùng xác nhận vùng đang bị nghi LÀ vật, nên
        chỉ cần bám lại từ đó — xoá ký ức đặc trưng (`reset()` như `set_bbox`) là mất luôn khả năng
        nhận lại về sau mà không có lý do.
        """
        with self._lock:
            self._pending = ("reanchor", tuple(bbox))
            self._stamped = None

    def request_suspicious(self, suspicious: bool):
        """Báo tầng suy luận rằng cổng hiển thị đang/không còn NGHI đổi đối tượng.

        Gọi từ main thread (an toàn); việc đặt cờ lên `ReIdSession` diễn ra trong luồng suy luận —
        cùng lý do `set_bbox()` không được chạm engine từ main thread (bug thật 18-10).

        Chỉ chuyển TIẾP mỗi lần giá trị ĐỔI (`cờ nghi` giữ nguyên nhiều frame).
        """
        with self._lock:
            self._pending_suspicious = bool(suspicious)

    def reid_status(self):
        """(state, reid_score, reacquired, ncc) gần nhất — None khi không bật re-ID."""
        with self._lock:
            return self._reid_state, self._reid_score, self._reacquired, self._reid_ncc

    def track_cos(self):
        """`cos` với NEO danh tính của lần suy luận gần nhất (`None` = chưa đo)."""
        with self._lock:
            return self._track_cos

    def verify_cos(self):
        """`cos` của cổng XÁC MINH mask-vs-mask ở frame gần nhất (`None` = chưa chấm)."""
        with self._lock:
            return self._verify_cos

    def cos_truoc_cong(self):
        """Cosine cao nhất của frame chấm TRƯỚC mọi cổng (`None` = chưa chấm)."""
        with self._lock:
            return self._cos_truoc_cong

    def cand_n(self):
        """Số ứng viên đã được chấm điểm ở frame gần nhất (`None` = không ở chế độ tìm lại)."""
        with self._lock:
            return self._cand_n

    def reid_vetoed(self) -> bool:
        """Frame gần nhất có ứng viên bị BỎ vì trùng khuôn mặt/đầu (HUD phải nói rõ lý do)."""
        with self._lock:
            return self._reid_vetoed

    def bam_mat(self) -> bool:
        """Bước gần nhất: vùng đang bám LÀ khuôn mặt (dù ô chọn không phải mặt) ⇒ đừng chiếu lên ảnh.

        ⚠ Từ 30-11, số của MỘT bước phải lấy từ `StampedResult.bam_mat` (`latest_result()`), không
        từ đây: sau khi publish, worker chạy `kiem()` cho bước KẾ TIẾP nên hàm này trả trạng thái
        *mới nhất*, không phải của kết quả đang hiển thị.
        """
        with self._lock:
            return self._bam_mat

    def hieu_luc(self):
        """Cổng MẶT có model chạy được không — `None` = **chưa dò được lần nào**, `False` = cổng CÂM.

        Đường CLI từng không tự khai được trạng thái này ⇒ `run_info` in như "cổng bật, chưa gặp
        mặt" trong khi YuNet không nạp được (review độc lập 30-11, P2-C).

        `None` KHÔNG có nghĩa "cổng tắt" — chuyện đó do `run_info.cong_mat` trả lời (`false`/`null`).
        Cổng BẬT mà vẫn `None` thì hoặc phiên thoát trước khi chọn ô, hoặc mọi bước đều không có mask /
        ô suy biến nên `CongMat.kiem()` trả sớm TRƯỚC khi gọi `BoDoMat.detect()`. `cong_mat_cham_n`
        (số bước **worker đã hỏi cổng**) tách hai ca đó ra — ticket `ticket-hieu-luc-null-hai-nghia.md`.
        """
        with self._lock:
            cong = self._cong_mat
        if cong is None:
            return None
        return getattr(cong, "hieu_luc", None)

    def tat_do_o_chon(self):
        """Ô CHỌN đã TỪNG phủ khuôn mặt ⇒ cổng MẶT bị tắt (ít nhất một lần). `None` = không có cổng.

        Sticky, cùng nghĩa với **nhánh `chon()`** của đường web (`LiveStatus.cong_mat_tat_do_o_chon`) —
        nếu CLI để nghĩa khác thì hai artifact cùng tên nói hai chuyện. Nhờ cờ này, `bam_mat_n = 0` +
        `hieu_luc = true` không còn đọc thành "cổng bật, chưa gặp mặt" khi cổng đã bị tắt vì người dùng
        chọn đúng mặt (ticket `ticket-run-info-thieu-tat-do-o-chon.md`).

        ⚠ Đường web còn **đường thứ hai** tắt cổng: nút "Vẫn đúng, tiếp tục"
        (`LiveTrackingService.confirm`) đặt `cho_phep_bam_mat = True` mà **không** đặt cờ này ⇒ ở ca
        đó `status.json` cho `false` trong khi CLI cho `true`. Hở đã biết, ticket
        `.scratch/cong-mat/ticket-web-confirm-tat-cong-khong-khai.md` — đừng đọc hai artifact đó là
        "cùng một phép đo" cho tới khi sửa.
        """
        with self._lock:
            if self._cong_mat is None:
                return None
            return bool(self._tat_do_o_chon)

    def cham_cong_n(self):
        """Số bước **worker đã HỎI** cổng MẶT trong phiên (kể cả bước nó trả sớm: mask rỗng / ô suy biến).

        `None` = **không có cổng** (cùng quy ước với `hieu_luc()`/`tat_do_o_chon()`), KHÔNG phải "0 bước".

        Đếm Ở LUỒNG SUY LUẬN, cùng nguồn với `hieu_luc()` — cố ý. Đếm ở vòng hiển thị thì
        `hieu_luc = true` + `cham_n = 0` vẫn xuất hiện (worker đã dò YuNet trong khi vòng hiển thị chưa
        tiêu thụ bước nào), tức đúng vẻ ngoài "phiên thoát trước khi chọn ô" mà cờ này sinh ra để loại
        (review độc lập 30-11, P2-1). Hệ quả phải đọc kèm: số này **không** bị chặn bởi tốc độ vẽ nên nó
        có thể LỚN HƠN `summary.processed`; và nó là "số bước được hỏi", KHÔNG phải số bước dò được mặt
        (`CongMat.kiem()` trả sớm trước `BoDoMat.detect()` khi mask rỗng) ⇒ cấm làm mẫu số recall.
        Và **đừng** lấy `bam_mat_n / cham_n` làm "tỉ lệ cổng hoạt động": `bam_mat_n` vẫn đếm ở VÒNG HIỂN
        THỊ (mỗi bước đã phát) còn `cham_n` đếm ở WORKER ⇒ hai mẫu số khác nhau, đúng lớp lỗi P2-1.
        """
        with self._lock:
            if self._cong_mat is None:
                return None
            return int(self._cham_cong_n)

    def do_gan_day(self) -> dict:
        """Nguyên liệu chấm của cổng MẶT ở bước gần nhất (`{}` khi cổng tắt).

        Dùng để ghi `mat_phu/mat_chua/mat_tam/mat_n/mat_moi` ra CSV: nhờ đó ngưỡng của cổng chấm lại
        được **offline** trên artifact đã commit, không phải dò lại mặt trên video HUD (29-11).

        ⚠ Từ 30-11 dùng `StampedResult.gan_day` cho một bước cụ thể — xem `bam_mat()`.
        """
        with self._lock:
            cong = self._cong_mat
        if cong is None:
            return {}
        return cong.do_gan_day()

    def _loop(self):
        offset = 0
        next_index = 0
        while not self._stop.is_set():
            # 1) Xử lý yêu cầu từ main thread (chỉ nơi này được chạm vào engine)
            with self._lock:
                pending, self._pending = self._pending, None
                if pending is not None:
                    # EPOCH phải tăng TRONG lock: `epoch()` đọc dưới lock, tăng ngoài lock là hai lời
                    # hứa khác nhau (review độc lập 05-12, P3). Yêu cầu mới ⇒ mọi kết quả "đang bay"
                    # trở thành epoch cũ.
                    self._epoch += 1
            if pending is not None:
                action, bbox_req = pending
                offset = next_index = 0
                try:
                    self._engine.reset()
                except Exception as exc:
                    print(f"[LOI] reset engine thất bại: {type(exc).__name__}: {exc}")
                if self._reid is not None and action != "reanchor":
                    self._reid.reset()
                if action != "reanchor":
                    # Vật MỚI ⇒ neo ngoại hình của vật CŨ không được dùng để chấm (cùng lớp lỗi
                    # "rò số giữa hai lần chọn" đã sửa cho `verify_cos` ngày 23-11).
                    self._neo.xoa()
                if self._cong_mat is not None:
                    # Chọn vật mới ⇒ quên phán quyết cũ. KHÔNG reset khi `reanchor` ("vẫn đúng"):
                    # người dùng vừa xác nhận vùng hiện tại, xoá cổng là mở lại đúng cái vừa chặn.
                    self._can_chon_cong = action != "reanchor"
                    if action != "reanchor":
                        self._cong_mat.reset()
                        self._face_seq = None
                        self._cho_phep_bam_mat = False
                    with self._lock:
                        self._bam_mat = False
                with self._lock:
                    self._started = False
                    self._bbox = bbox_req if action in ("start", "reanchor") else None
                    # P2 review độc lập 23-11: KHÔNG reset bộ đếm lỗi ở đây thì 2 cú chập của phiên
                    # TRƯỚC + 1 lỗi đầu tiên của phiên MỚI ⇒ `so_lan = 3` ⇒ bỏ ô ngay và in
                    # "3 lần liên tiếp" (sai sự thật). Cùng bài học AGENTS §6: bộ đếm phải reset
                    # trong `start()`.
                    self._loi_lien_tiep = 0
                    # P3 review: `_reid_ncc` cũng phải reset — nếu không, frame `start()` đầu tiên
                    # của vật MỚI mang `ncc` của phiên TRƯỚC (cùng lớp lỗi vừa sửa cho verify_cos).
                    self._reid_ncc = None
                    if action not in ("start", "reanchor"):
                        self._stamped = None
            # 1b) Cờ "nghi đổi đối tượng" từ main thread — đặt SAU reset (reset() xoá cờ)
            with self._lock:
                suspicious_req, self._pending_suspicious = self._pending_suspicious, None
            if suspicious_req is not None and self._reid is not None:
                self._reid.set_suspicious(suspicious_req)

            # 2) Suy luận trên frame MỚI NHẤT
            with self._lock:
                bbox = self._bbox
                need_start = not self._started
                search, missing = self._search, self._missing
            frame, input_seq, input_ts_ns = self._frames.latest_stamped()
            if bbox is None or frame is None:
                time.sleep(0.01)
                continue
            # 10-12: mốc BẮT ĐẦU bước VOS — ghi thẳng vào CSV (`ts_ms`) để ánh xạ bước→frame 1:1.
            # Đo Ở ĐÂY (sau khi đã có frame, trước `engine.start/process`) chứ không phải lúc publish:
            # cửa sổ frame có thể mang mask của bước này là [bắt đầu, xong], và `_now_ms()` dùng
            # `perf_counter` nên đồng hồ hệ thống nhảy không ảnh hưởng.
            buoc_bat_dau_ms = now_ms()
            started_ns = time.perf_counter_ns()
            try:
                candidate = None
                pen_search = search if isinstance(search, PenRecovery) and not need_start else None
                if search is not None and not need_start:
                    candidate = search.update(frame, input_seq, missing)
                engine_start_ns = time.perf_counter_ns()
                if need_start:
                    if self._reid is not None:
                        result = self._reid.start(frame, bbox)
                        with self._lock:
                            self._reid_state = self._reid.state
                            self._reid_score, self._reacquired = None, False
                            self._reid_vetoed = False
                            self._track_cos = None
                            # RÒ SỐ (review vòng 2, 23-11): không reset 2 ô này thì sau khi bấm
                            # `r` chọn lại, frame đầu của lần chọn MỚI vẫn mang `verify_cos` của
                            # lần chọn CŨ ⇒ CSV gán số của vật trước cho vật sau.
                            self._verify_cos = None
                            self._cos_truoc_cong = None
                            self._cand_n = None
                            self._ly_do = None          # 02-12: cùng lý do rò số như `verify_cos`
                    else:
                        result = self._engine.start(frame, bbox)
                    warn_if_bad_selection(result)
                    if self._cong_mat is not None and self._can_chon_cong:
                        # Ô CHỌN phủ mặt ⇒ người dùng muốn bám MẶT: cổng phải im (`chon()` ghi nhớ).
                        self._cho_phep_bam_mat = bool(self._cong_mat.chon(frame, bbox))
                        with self._lock:
                            self._bam_mat = False
                            if self._cho_phep_bam_mat:
                                # Ghi DƯỚI lock như `_bam_mat` (accessor đọc dưới lock); ghi ngoài
                                # lock chỉ tạo cảm giác an toàn (review 30-11, P3#5).
                                self._tat_do_o_chon = True
                    with self._lock:
                        self._started = True
                elif self._reid is not None:
                    step = self._reid.step(frame)
                    result = step.result
                    with self._lock:
                        self._reid_state = step.state
                        self._reid_score = step.reid_score
                        self._reid_vetoed = bool(getattr(step, "vetoed", False))
                        self._reacquired = step.reacquired
                        self._reid_ncc = step.ncc
                        self._track_cos = getattr(step, "track_cos", None)
                        self._verify_cos = getattr(step, "verify_cos", None)
                        self._cos_truoc_cong = getattr(step, "cos_truoc_cong", None)
                        self._cand_n = getattr(step, "cand_n", None)
                        self._ly_do = getattr(step, "ly_do", None)
                elif candidate is not None:
                    # Chạy trên đúng ảnh vừa kiểm tra, giữ mẫu gốc và cổng mặt.
                    result = self._engine.start(frame, candidate)
                    offset = next_index - result.frame_idx
                else:
                    result = self._engine.process(frame)
                engine_end_ns = time.perf_counter_ns()
                if offset:
                    result = dataclasses.replace(result, frame_idx=result.frame_idx + offset)
                next_index = getattr(result, "frame_idx", 0) + 1
            except Exception as exc:
                with self._lock:
                    self._loi_lien_tiep += 1
                    so_lan = self._loi_lien_tiep
                if so_lan < _LOI_THU_LAI:
                    # MỘT ngoại lệ không được giết cả phiên (review vòng 2, 23-11): nhánh cũ đặt
                    # `_bbox = None` ngay từ lần đầu, mà vòng hiển thị vẫn dán `stamped.result` cũ
                    # lên frame live ⇒ demo "trông như đang chạy" với mask ĐÓNG BĂNG. Nay giữ ô và
                    # thử lại; chỉ lỗi LIÊN TIẾP mới về chế độ chờ chọn.
                    print(f"[LOI] suy luận thất bại ({so_lan}/{_LOI_THU_LAI}) "
                          f"{type(exc).__name__}: {exc} — thử lại")
                    time.sleep(0.1)
                    continue
                # Lỗi liên tiếp ⇒ state có thể đã hỏng: về chế độ chờ chọn, KHÔNG lặp vô hạn
                print(f"[LOI] suy luận thất bại {so_lan} lần liên tiếp: {type(exc).__name__}: "
                      f"{exc} — bấm r để chọn lại đối tượng")
                try:
                    self._engine.reset()
                except Exception:
                    pass
                with self._lock:
                    self._bbox = None
                    self._started = False
                    self._stamped = None
                    self._reid_state = None
                    self._loi_lien_tiep = 0
                time.sleep(0.1)
                continue
            # 2b) CỔNG MẶT (28-11): vùng đang bám là KHUÔN MẶT mà ô CHỌN không phải mặt ⇒ tầng vẽ
            # ngừng chiếu mask/ô (xem `face_guard.CongMat`). Cổng vẫn được HỎI ở MỌI bước (mask rỗng vẫn
            # gọi `kiem(frame, None)` để zero-hoá nhịp) — chỉ việc **ẨN** mới cần mask thật, vì mask
            # rỗng thì không có gì để chiếu. Không set cổng nào ở đây — `IdentityWatch` giữ nguyên
            # trách nhiệm của nó, hai cổng độc lập.
            bam_mat = False
            cham_cong = False
            if self._cong_mat is not None and not self._cho_phep_bam_mat:
                cham_cong = True
                # Đếm NGAY CHỖ HỎI, trước khi gọi `kiem()`: định nghĩa là **ĐÃ HỎI**, không phải **HỎI
                # XONG** ⇒ bước làm `kiem()` ném vẫn là bước đã hỏi (bước đó không publish gì nên không
                # có `bam_mat`/`cham_cong` nào để "đối xứng", đừng lập luận kiểu đó — review vòng 13, P3).
                with self._lock:
                    self._cham_cong_n += 1
                mask_buoc = getattr(result, "mask", None)
                if mask_buoc is not None and bool(mask_buoc.any()):
                    bam_mat = bool(self._cong_mat.kiem(frame, getattr(result, "bbox", None)))
                else:
                    # Bước KHÔNG có mask thì không có gì để chiếu, nhưng vẫn phải zero-hoá nhịp của
                    # cổng: để nguyên bộ đếm thì dãy `dat, ∅∅∅, dat` được tính là "2 bước LIÊN TIẾP"
                    # và ẩn ngay ở bước `dat` thứ hai (review độc lập 28-11). `kiem(None)` zero-hoá.
                    bam_mat = bool(self._cong_mat.kiem(frame, None))
                with self._lock:
                    self._bam_mat = bam_mat
            if pen_search is not None:
                pen_search.observe(result, bam_mat)
            # 2c) ĐO NGOẠI HÌNH ở MỌI cấu hình (28-11) — LOG-ONLY, không đổi hành vi, không ẩn ô.
            # Đường KHÔNG re-ID trước đây bỏ trắng `track_cos` ⇒ không có số để chốt ngưỡng "bám
            # nhầm sang vật khác". Fail-open: lỗi đo không được giết phiên (cos = None = "chưa đo").
            if self._reid is None:
                try:
                    mask_do = getattr(result, "mask", None)
                    cos = cos_voi_neo(self._neo, frame, mask_do)
                    if not bam_mat:
                        # Neo phải là NEO của VẬT: bám mặt mà vẫn học neo thì cổng ngoại hình
                        # (việc tiếp theo) sẽ lấy khuôn mặt làm chuẩn.
                        self._neo.thu(frame, mask_do, getattr(result, "bbox", None))
                except Exception:                 # noqa: BLE001 — đo đạc không giết phiên
                    cos = None
                with self._lock:
                    self._track_cos = cos
            with self._lock:
                self._loi_lien_tiep = 0      # có kết quả ⇒ chuỗi lỗi đã đứt
                self._seq += 1
                self.inference_count += 1
                # Nguyên liệu cổng của ĐÚNG bước này, chốt ngay tại đây (một khoá, một chỗ): đọc
                # sau khi publish là đọc trạng thái của bước KẾ TIẾP. Bước không chấm cổng ⇒ `{}`
                # ("chưa chấm"), KHÔNG phải nguyên liệu còn nhớ từ bước trước.
                _gd_buoc = (self._cong_mat.do_gan_day()
                            if (self._cong_mat is not None and cham_cong) else {})
                if _gd_buoc.get("moi"):
                    self._face_seq = input_seq
                # Số hiệu/đặc trưng của ĐÚNG bước này — cùng khoá với `bam_mat`, cùng lý do.
                _reid_buoc = {
                    "state": self._reid_state, "score": self._reid_score,
                    "reacquired": self._reacquired, "ncc": self._reid_ncc,
                    "vetoed": self._reid_vetoed, "track_cos": self._track_cos,
                    "verify_cos": self._verify_cos, "cos_truoc_cong": self._cos_truoc_cong,
                    "cand_n": self._cand_n,
                    # 02-12: lý do quyết định — phải nằm trong CÙNG snapshot, nếu không dòng CSV
                    # của bước N lại lấy số của bước N+1.
                    "ly_do": "motion_candidate" if candidate is not None else self._ly_do,
                }
                # Đang Ở TRONG `with self._lock` của khối publish ⇒ đọc trực tiếp. Thêm một
                # `with self._lock` nữa là LOCK LỒNG (threading.Lock không reentrant) ⇒ DEADLOCK
                # — đã sập đúng như vậy và faulthandler chỉ ra dòng này.
                _epoch_buoc = int(self._epoch)
                self._stamped = StampedResult(self._seq, result, time.monotonic(),
                                              started_at_ms=buoc_bat_dau_ms,
                                              bam_mat=bam_mat, gan_day=_gd_buoc,
                                              reid=_reid_buoc, cham_cong=cham_cong,
                                              epoch=_epoch_buoc, input_seq=input_seq,
                                              input_frame=frame,
                                              face_seq=self._face_seq,
                                              faces=(self._cong_mat.face_snapshot()
                                                     if bam_mat and hasattr(self._cong_mat, "face_snapshot")
                                                     else ()))
                if self._trace is not None:
                    # `computed_at` là MONOTONIC còn trace dùng PERF_COUNTER_NS — hai đồng hồ, không
                    # trừ chéo. `infer_ms` đo bằng perf_counter để cùng thang với `input_ts_ns`.
                    self._trace.publish(
                        vos_seq=self._seq,
                        input_seq=input_seq,
                        input_ts_ns=input_ts_ns,
                        infer_start_ns=started_ns,
                        publish_ns=time.perf_counter_ns(),
                        infer_ms=ms(time.perf_counter_ns() - started_ns),
                        search_ms=ms(engine_start_ns - started_ns),
                        engine_ms=ms(engine_end_ns - engine_start_ns),
                        pen_reset=bool(pen_search is not None and candidate is not None),
                        pen_disagree=pen_search.disagree if pen_search is not None else None,
                        bbox=result.bbox,
                        mask_area=int(result.mask.sum()) if result.mask is not None else None,
                        score=getattr(result, "score", None),
                        bam_mat=bool(bam_mat),
                        epoch=self._epoch,
                    )
                frozen = self._reid is not None and self._reid.state != "tracking"

            # 3) Đang đóng băng (chỉ detect mặt, KHÔNG chạy model) → không quay vòng hết tốc CPU.
            # Lỗi thật 22-10: vòng lặp quay ~50–100 lần/s, frame_idx phình lên 213 trong khi
            # chỉ 145 kết quả thật được hiển thị → tốn CPU và số frame mất nghĩa.
            if frozen:
                time.sleep(self._frozen_poll)

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        if self._trace is not None:
            self._trace.close()


def run_smooth_display(source, engine, selector, display, max_frames=None, metrics=None,
                       visualizer=None, preselect_bbox=None,
                       on_result=None, reid_session=None, source_max_fps=None, *,
                       settle_steps=None, max_jump_ratio=None,
                       lost_reset_streak=None, box_smooth_tau_ms=None,
                       round_trip_steps=None, tu_ve_do_steps=None,
                       cong_mat=None, trace_path=None,
                       stop_on_source_end=False, motion_box=False) -> InteractiveSummary:
    """Vòng lặp hiển thị mượt: video ~30 FPS, overlay cập nhật mỗi lần suy luận xong.

    display: callable(img, mode) -> key (int) — với chạy thật là cv2.imshow + waitKey.
    Trả InteractiveSummary(processed = số lần suy luận).

    `cong_mat`: `src.face_guard.CongMat` — cổng "vùng đang bám là KHUÔN MẶT" (28-11). `None` = TẮT
    (giữ hành vi cũ cho artifact tái lập được); `./run demoip` bật. Cổng KHÔNG sửa ô, KHÔNG reset
    model: nó chỉ khiến tầng vẽ ngừng chiếu mask/ô khi vùng bám đã là mặt người.

    `box_smooth_tau_ms`: làm mượt **ô VẼ RA** (hằng số thời gian, ms; `None`/0 = TẮT, hành vi cũ).
    Mặc định TẮT để số của artifact cũ tái lập được; `./run demoip` bật 125 ms — đo trên video HUD
    phiên 25-11: cú nhảy lớn nhất 118 → 42 px, dịch chuyển/frame med 0 → 1,35 px, trễ ổn định ~0
    (xem `src/box_smoother.py`). KHÔNG đổi `result.bbox` ⇒ cổng nghi / metrics / quỹ đạo / mIoU
    vẫn dùng số model thật.
    """
    summary = InteractiveSummary()
    if visualizer is not None:
        # Banner mất dấu phải nói ĐÚNG khả năng (ticket #43): không re-ID thì in "bấm r chọn lại".
        visualizer.reid_enabled = reid_session is not None
    # `source_max_fps` chỉ nên đặt cho nguồn LIVE (relay/webcam/RTSP): nguồn FILE phải đọc nhanh
    # nhất có thể để replay đúng thứ tự frame.
    frames = LatestFrameSource(open_video_source(source).open(),
                               max_fps=source_max_fps,
                               stop_when_exhausted=stop_on_source_end).start()
    worker = InferenceWorker(engine, frames, reid_session=reid_session,
                             cong_mat=cong_mat, trace_path=trace_path).start()
    trace = worker._trace      # cùng một bộ ghi: publish ở worker, render ở vòng vẽ
    # EPOCH của kết quả đang hiển thị — chụp CÙNG lúc với `latest_result()` để trace không lấy
    # epoch mới hơn của một kết quả khác (lỗi ghép kiểu P1 audit plan 05-12).
    stamped_epoch = None
    # Số thứ tự LẦN VẼ (khác `summary.processed` = số kết quả đã tiêu thụ). Trace định nghĩa đơn vị
    # mẫu là "một lần render", nên hai bộ đếm này phải tách (review độc lập 05-12, P3#11).
    so_lan_ve = 0
    # Đếm RIÊNG theo từng frame nguồn: `render_seq` phải là "lần vẽ thứ k CỦA FRAME NÀY", không phải
    # bộ đếm toàn cục. Khoá so cặp là `(input_seq, render_seq)`; nếu `render_seq` là toàn cục thì hai
    # phiên lệch 1 lần vẽ (SAM 2 không tất định) sẽ KHÔNG ghép được cặp nào ⇒ `slot_chung_n` sụp dưới
    # sàn ⇒ A/B vĩnh viễn `inconclusive` (P2 vòng 4 review 05-12).
    dem_ve_theo_frame = {}
    consumed_seq = 0
    last_bbox = None
    # Ô VẼ RA được làm mượt (chỉ đường hiển thị; xem `src/box_smoother.py`). Tách khỏi `last_bbox`
    # (mốc của cổng nghi, phải là SỐ MODEL THẬT — làm mượt nó sẽ đổi hành vi cổng).
    motion = MotionOverlay(preselect_bbox) if motion_box and preselect_bbox is not None else None
    search = None
    misses = 0
    box_smoother = BoxSmoother(tau_ms=box_smooth_tau_ms) if box_smooth_tau_ms and not motion_box else None
    pen_size = BoxSmoother(tau_ms=95) if motion_box else None
    _truoc_ve = None          # mốc thời gian frame hiển thị trước (để τ không phụ thuộc FPS)
    # Cổng "nghi đổi đối tượng" CÓ NHỚ (21-11) — xem `src/identity_guard.IdentityWatch`.
    # `settle_steps=None` ⇒ giữ mặc định của `IdentityWatch`. Có mặt để `--settle-steps` THẬT SỰ
    # đổi được hành vi: trước 24-11 `run_info` ghi `settle_steps=8` như một biến điều khiển trong khi
    # không tồn tại cờ nào (provenance giả — review độc lập 24-11, P1).
    from src.identity_guard import DEFAULT_ROUND_TRIP_STEPS, DEFAULT_SETTLE_STEPS

    watch = IdentityWatch(
        settle_steps=DEFAULT_SETTLE_STEPS if settle_steps is None else settle_steps,
        **({} if max_jump_ratio is None else {"max_jump_ratio": max_jump_ratio}),
        **({} if lost_reset_streak is None else {"lost_reset_streak": lost_reset_streak}),
        # 25-11: "nhảy rồi quay về chỗ cũ" ⇒ chưa mất vật ⇒ xoá nghi (đo: `100334` ẩn 9→1,
        # chưa-xác-minh 33→0; 10 phiên có nhãn KHÔNG đổi; 7/7 ca báo đúng giữ nguyên).
        round_trip_steps=(DEFAULT_ROUND_TRIP_STEPS if round_trip_steps is None
                          else round_trip_steps),
        # 28-11: tự trả ô về bình thường sau N bước không có cú nhảy mới (None = TẮT).
        tu_ve_do_steps=(0 if tu_ve_do_steps is None else tu_ve_do_steps),
    )
    switch = False
    # Bước VOS dài bao nhiêu GIÂY (đo bằng đồng hồ thực giữa 2 kết quả liên tiếp) — cổng nghi dùng để nới
    # bán kính khi máy bị chiếm (25-11: bước 851 ms ⇒ tâm nhảy 239 px chỉ là 281 px/s mà vẫn báo oan).
    _truoc_cong = None
    last_nghi = False      # trạng thái nghi đã báo xuống worker (chống gửi lặp mỗi frame)
    # Ô của CHÍNH frame bật cờ nghi (tức ô model vừa đưa ra ở cú nhảy), dùng cho phím `c`.
    # KHÔNG phải "ô trước cú nhảy": `c` nghĩa là "vùng đang hiện là đúng", nên neo vào ô đó mới khớp
    # ý người dùng; neo về ô trước cú nhảy là neo về chỗ đã trôi đi (P1 review 23-11).
    bbox_luc_nghi = None

    def _bao_nghi(co):
        """Đồng bộ cờ nghi xuống luồng suy luận — CHỈ khi giá trị đổi.

        Quan trọng ở chiều `False`: `c` ("vẫn đúng, tiếp tục") và `r` (chọn lại) đều phải XOÁ cờ
        nghi trong `ReIdSession`, nếu không bước tracking kế tiếp lại bị bỏ track ngay và hệ quay
        vòng: bỏ → tìm lại → người dùng xác nhận → bỏ tiếp.
        """
        nonlocal last_nghi, bbox_luc_nghi
        if co and not last_nghi and reid_session is None and motion_box:
            print("[motion] Nghi đổi vật. Nếu mất ô liên tiếp, hệ sẽ tìm lại theo mẫu ban đầu.")
        elif co and not last_nghi and reid_session is None:
            print("[WARN] cổng NGHI ĐỔI ĐỐI TƯỢNG bật nhưng KHÔNG có Re-ID (thiếu --reid) ⇒ hệ "
                  "không tự tìm lại được; bấm r rồi kéo chọn lại ô quanh vật.")
        if co and not last_nghi:
            # Nhớ ô LÚC NGHI (ô của chính frame này): nếu người dùng bấm `c` ("vẫn đúng") thì cần ô
            # đó để neo lại — sau bước bỏ track, kết quả mới là mask rỗng nên `last_bbox` không dùng được.
            bbox_luc_nghi = tuple(last_bbox) if last_bbox and tuple(last_bbox) != (0, 0, 0, 0) else None
        if co != last_nghi:
            worker.request_suspicious(co)
            last_nghi = co
    reid_state = reid_score = reacquired = reid_ncc = None
    reid_vetoed = False
    mode = "select"
    selector_bound = False
    disp_count, disp_t0 = 0, time.monotonic()
    previous_display_ms = None
    async_record = motion_box and hasattr(visualizer, "start_live_recording")

    try:
        if async_record:
            visualizer.start_live_recording()
        if preselect_bbox is not None:
            worker.set_bbox(preselect_bbox)
            # 23-11: đường `--bbox` (không kéo chuột) cũng phải để lại ô chọn trong summary.
            summary.prompt_bbox = tuple(int(v) for v in preselect_bbox)
            mode = "track"
        while True:
            loop_ns = time.perf_counter_ns()
            frame, frame_seq, frame_ts_ns = frames.latest_stamped()
            if frame is None:
                time.sleep(0.01)
                continue
            if motion is not None:
                motion.observe(frame_seq, frame)
            if metrics is not None:
                # MỖI frame (so tuple): `frame_shape_doi` phải ĐO được, không chỉ công bố 0.
                metrics.note_frame_shape(frame.shape)
            if not selector_bound:
                selector.bind(frame)          # lần đầu: biết kích thước frame
                selector_bound = True

            stamped = worker.latest_result() if worker.is_tracking() else None
            if stamped is not None:
                stamped_epoch = getattr(stamped, "epoch", None)   # epoch CỦA kết quả, không phải hiện tại
            # Cổng MẶT (28-11) đọc MỖI frame hiển thị: cùng một phán quyết được dán lên mọi frame
            # vẽ cho tới khi có kết quả suy luận mới (§ADR-0002: overlay là của lần suy luận gần nhất).
            # 30-11: lấy từ `stamped` (chốt lúc publish) — `worker.bam_mat()` là trạng thái của bước
            # KẾ TIẾP, nên HUD và CSV có thể lệch nhau nếu đọc lại từ worker.
            dang_bam_mat = bool(stamped.bam_mat) if stamped is not None else False
            img = None
            if stamped is not None and stamped.seq != consumed_seq:  # mỗi kết quả 1 lần
                consumed_seq = stamped.seq
                summary.processed += 1
                # 30-11 (P2 review vòng 4): re-ID/nội bộ cũng đọc từ `stamped` — 9 cột
                # (`state/reid_score/reacquired/ncc/vetoed/track_cos/verify_cos/cos_truoc_cong/cand_n`)
                # trước đây lấy từ `worker.*()` SAU publish nên dòng bước N mang số của bước N+1
                # (đo: 3/13 dòng của một phiên khoẻ).
                _r = stamped.reid or {}
                reid_state, reid_score = _r.get("state"), _r.get("score")
                reacquired, reid_ncc = _r.get("reacquired"), _r.get("ncc")
                reid_vetoed = bool(_r.get("vetoed"))
                if reacquired:
                    # Re-ID xác nhận vật và đặt lại mốc.
                    watch.reset()
                    switch = False
                    last_bbox = tuple(stamped.result.bbox) if stamped.result.mask.any() else None
                elif _r.get("ly_do") == "motion_candidate":
                    # Không dùng ô của vật bị loại làm mốc. MotionOverlay vẫn phải
                    # xác minh bằng mẫu gốc trước khi được vẽ.
                    watch.reset()
                    switch = False
                    last_bbox = None
                else:
                    # Cổng CÓ NHỚ (21-11): báo 1 lần ⇒ ẩn overlay tới khi bấm `r`/`c`. Không nhớ thì
                    # đúng ca `demoip_1121-121732` (báo ở f178 rồi vẽ mask SAI 65 frame) không được xử lý.
                    switch = watch.nghi
                    # ⚠ PHẢI cập nhật cổng TRƯỚC khi gán `last_bbox = ô hiện tại`: bản đầu đặt SAU nên
                    # `watch.update(last_bbox, bbox)` so **ô với chính nó** ⇒ nhảy = 0 ⇒ cổng CÓ NHỚ
                    # KHÔNG BAO GIỜ bật trên đúng đường `./run demoip` (chế độ MƯỢT). Bắt được nhờ phiên
                    # thật `demoip_1121-131421`: console in 2 lần WARN mà CSV ghi `nghi_doi_tuong` TRỐNG
                    # cả 334 dòng ⇒ hệ vẫn vẽ mask của vùng sai (người dùng: "vẫn focus nhầm").
                    # `co_mask`: chỉ đếm bước ổn định khi model THẬT SỰ trả mask (24-11).
                    co_mask = bool(stamped.result.mask is not None
                                   and stamped.result.mask.any())
                    _bay_gio = time.monotonic()
                    _buoc_s = None if _truoc_cong is None else (_bay_gio - _truoc_cong)
                    _truoc_cong = _bay_gio
                    watch.update(last_bbox, stamped.result.bbox, frame.shape[:2],
                                 co_mask=co_mask, step_seconds=_buoc_s)
                    # WARN + banner CHỈ khi cổng thật sự chấm cú nhảy: bước đầu của phiên bám mới
                    # sau khi vật rời khung được MIỄN chấm (`watch.vua_bao`), nên không in.
                    if watch.vua_bao:
                        _switch_warning(last_bbox, stamped.result.bbox)
                    # Banner = ĐÚNG trạng thái latch (`watch.nghi`), KHÔNG dính kiểu sticky: latch có
                    # thể được xoá từ bên trong `watch.update` (tái bám sau khi vật rời khung, 24-11)
                    # mà không ai gán `switch = False` ⇒ banner "đổi đối tượng" treo trên màn hình
                    # trong khi mask đã vẽ lại bình thường.
                    switch = watch.nghi
                    if co_mask:
                        last_bbox = stamped.result.bbox
                    else:
                        # Mất dấu ⇒ đặt mốc rỗng để khi vật xuất hiện lại không bị so với ô cũ
                        # từ nhiều giây trước (luật của is_suspect_switch).
                        last_bbox = (0, 0, 0, 0)
                # Cổng hiển thị vừa đổi trạng thái ⇒ báo xuống luồng suy luận (chỉ khi ĐỔI).
                # `True` = ngừng tin track hiện tại ⇒ session bỏ track + vào nhánh TÌM LẠI; `False`
                # = đã hết nghi (nhận lại được / người dùng bấm `r`/`c`) ⇒ được học mẫu lại.
                if watch.nghi != last_nghi:
                    _bao_nghi(watch.nghi)
                bam_buoc = bool(stamped.bam_mat)
                # Nguyên liệu của CÙNG bước cổng vừa chấm — đọc từ `stamped`, KHÔNG gọi lại
                # `worker.do_gan_day()` (bản ghi đó đã là của bước kế tiếp; ticket 30-11).
                _gd = stamped.gan_day or {}
                if visualizer is not None:
                    visualizer.consume(stamped.result)
                    # 24-11: quỹ đạo KHÔNG được nối qua cú nhảy. `consume()` gắn điểm vô điều kiện,
                    # nên trong lúc `nghi` phải xóa mỗi bước (khi chuyển sang `chua_xac_minh` thì
                    # đường mới bắt đầu từ vùng mới — không có đoạn thẳng xuyên khung).
                    # 28-11: cổng MẶT ẩn cả quỹ đạo ⇒ cũng phải cắt, nếu không đoạn nối vẽ xuyên qua
                    # vùng mặt ngay ở bước cổng mở lại (review độc lập 28-11).
                    if watch.nghi or bam_buoc:
                        visualizer.clear_trajectory()
                # Bộ đếm nằm NGOÀI nhánh visualizer: phiên chạy cổng mà không có visualizer (headless)
                # từng báo `bam_mat_n = 0` dù cổng đã ẩn (review độc lập 28-11, P3).
                if watch.chua_xac_minh:
                    summary.chua_xac_minh_n += 1
                if bam_buoc:
                    # 28-11: đếm bước bị cổng MẶT ẩn ⇒ phiên tự sinh số, không phải replay.
                    summary.bam_mat_n += 1
                if metrics is not None:
                    metrics.log(_record_from(stamped.result, reid_state, reid_score,
                                             reacquired, reid_ncc,
                                             vetoed=_r.get("vetoed"),
                                             track_cos=_r.get("track_cos"),
                                             nghi_doi_tuong=True if watch.nghi else None,
                                             verify_cos=_r.get("verify_cos"),
                                             ly_do=_r.get("ly_do"),
                                             cos_truoc_cong=_r.get("cos_truoc_cong"),
                                             cand_n=_r.get("cand_n"),
                                             bam_mat=True if bam_buoc else None,
                                             mat_phu=_gd.get("phu"), mat_chua=_gd.get("chua"),
                                             mat_tam=_gd.get("tam"),
                                             # `moi is None` = cổng KHÔNG chấm bước này (cổng câm / mask
                                             # rỗng / ô chọn phủ mặt). `n_mat = 0` ở ca đó là "không có
                                             # mặt trong danh sách RỖNG", không phải phép đo — ghi 0
                                             # là rơi đúng bẫy `0/None ≠ đã đo` (review vòng 4, P2#3).
                                             mat_n=(None if _gd.get("moi") is None
                                                    else _gd.get("n_mat")),
                                             mat_moi=_gd.get("moi"), buoc_seq=stamped.seq,
                                             # 10-12: mốc BẮT ĐẦU bước (perf_counter) ⇒ ánh xạ bước↔frame 1:1.
                                             ts_ms=getattr(stamped, "started_at_ms", None)))
                if on_result is not None:
                    on_result(stamped.result)
            if stamped is not None:
                mode = "track"
                ve = stamped.result
                overlay_start_ns = time.perf_counter_ns()
                if motion is not None:
                    fresh = motion.step != stamped.seq
                    if search is None and reid_session is None:
                        search = MotionSearch(stamped.input_frame, motion.selection)
                    if (switch and reid_session is None and
                            (motion.panel is not None or motion.ends is not None or motion.capped is not None)):
                        # Chỉ cho vẽ nét đứt từ bút hoặc bàn phím đã kiểm độc lập.
                        # Giữ cảnh báo, không đặt lại cổng hoặc bộ nhớ SAM2.
                        ve = motion.project(stamped, frame, model_switch=True)
                    else:
                        ve = motion.project(stamped, frame, blocked=switch)
                    if dang_bam_mat and motion.reason in ("slender_off_face", "capped_off_face", "ends_independent"):
                        # Chỉ thay quyết định vẽ. Trạng thái và CSV SAM2 giữ nguyên.
                        dang_bam_mat = False
                    if fresh and search is not None:
                        if motion.ends is not None and not isinstance(search, PenRecovery):
                            search = PenRecovery(motion.ends, motion.selection)
                        missing = (motion.model_missing if motion.slender is not None or motion.ends is not None
                                   else ve.mask is None)
                        misses = misses + 1 if missing else 0
                        worker.request_search(search, misses >= 2)
                _co_o = False      # có vẽ ô (kể cả nét đứt)
                draw_start_ns = time.perf_counter_ns()
                _tin_cay = False   # vẽ ô NÉT LIỀN (đã kiểm)
                if visualizer is not None:
                    elapsed = max(time.monotonic() - disp_t0, 1e-6)
                    display_fps = disp_count / elapsed if disp_count else 0.0
                    if box_smoother is not None:
                        _bay_gio_ve = time.monotonic()
                        _dt_ve = None if _truoc_ve is None else (_bay_gio_ve - _truoc_ve)
                        _truoc_ve = _bay_gio_ve
                        if switch or ve.mask is None or not ve.mask.any():
                            # Đang NGHI hoặc mất dấu ⇒ không tráng: ô kế tiếp phải xuất hiện đúng chỗ
                            # (tráng một cú nhảy 200 px thành vệt quét ngang khung).
                            box_smoother.reset()
                        else:
                            ve = dataclasses.replace(
                                ve, bbox=box_smoother.update(ve.bbox, frame.shape[:2], dt_s=_dt_ve))
                    # Chỉ xác nhận cho lần vẽ này, không thay số liệu mất dấu SAM2.
                    extra = {}
                    if (motion is not None and motion.reason in ("ends_pair", "ends_cap", "panel_match", "backlit_panel",
                                                                    "label_match", "pen_edge", "capped_match", "capped_off_face", "ends_independent") and ve.mask is not None
                            and not switch and not dang_bam_mat and not watch.chua_xac_minh):
                        extra["motion_confirmed"] = True
                    if (motion is not None and motion.slender is not None
                            and motion.slender.confirmed_frames >= 3
                            and motion.reason in ("slender_return", "slender_refine", "slender_off_face")
                            and not switch and not dang_bam_mat and not watch.chua_xac_minh):
                        extra["motion_confirmed"] = True
                    if switch and motion is not None and motion.reason in ("panel_switch", "pen_warning") and ve.mask is not None:
                        extra["panel_warning"] = True
                    if pen_size is not None:
                        # Không nới ô đã kiểm sát mặt, ô cảnh báo hay ô chưa xác minh.
                        if (extra.get("motion_confirmed") and motion.reason == "capped_match"
                                and ve.mask.shape == frame.shape[:2] and ve.mask.any()):
                            now = time.monotonic()
                            dt = None if _truoc_ve is None else now - _truoc_ve
                            _truoc_ve = now
                            box = pen_size.pen_focus(ve.bbox, frame.shape[:2], dt)
                            ve = dataclasses.replace(ve, bbox=box)
                        else:
                            pen_size.reset()
                    img = visualizer.render(frame, ve, **extra,
                                            overlay_age_ms=stamped.age_ms,
                                            display_fps=display_fps,
                                            switch_warning=switch,
                                            chua_xac_minh=watch.chua_xac_minh,
                                            bam_mat=dang_bam_mat,
                                            reid_state=reid_state, reid_score=reid_score,
                                            reid_vetoed=reid_vetoed)
                    if motion is not None:
                        motion.rates.draw(img)
                    # `drawn` = visualizer THẬT SỰ vẽ ô/mask lần này không (ẩn do mất dấu /
                    # nghi / cổng MẶT). Lấy từ quyết định của chính `render()` — không suy lại.
                    # `drawn` = có VẼ một ô (kể cả nét đứt "chưa xác minh"); `drawn_tin_cay` = ô
                    # nét LIỀN (không nghi, không chưa-xác-minh). Scorer loại nét đứt khỏi phép so
                    # "bám sát" — gộp chúng vào là cho phép một nhánh nhiều frame chưa xác minh đổi
                    # kết luận (review độc lập 05-12, P2#6).
                    # Lấy SỰ THẬT từ `visualizer.o_da_ve` (nhánh nào đã vẽ ô, kể cả nét đứt), không
                    # suy từ `dang_an`: nhánh "nghi" vẫn vẽ nét đứt TRONG KHI `dang_an` True ⇒ suy
                    # từ đó ghi sai vào trace (đo 05-12).
                    _co_o = bool(visualizer.o_da_ve)
                    _tin_cay = bool(_co_o and not visualizer.dang_nghi
                                    and not visualizer.dang_chua_xac_minh)
                else:                       # không có HUD: vẫn phải giữ chế độ track
                    img = frame.copy()
                # 12-12: bỏ dòng gợi ý phím "[TRACK] ..." (yêu cầu người dùng: *"bỏ dòng text phía
                # trên TRACK gì đó"*). Phím vẫn hoạt động như cũ.
                if trace is not None:
                    # Trace chạy CẢ khi không có visualizer: vẫn cần biết "lần vẽ này có ô hay
                    # không" để mẫu số all-visible không bị rơi (plan 05-12).
                    _k = dem_ve_theo_frame.get(frame_seq, 0) + 1
                    dem_ve_theo_frame[frame_seq] = _k
                    trace.render(
                        render_ns=time.perf_counter_ns(),
                        render_seq=_k,                  # lần vẽ thứ k CỦA FRAME NÀY
                        render_seq_toan_cuc=so_lan_ve,  # để chẩn đoán, KHÔNG dùng làm khoá

                        input_seq=frame_seq,
                        input_ts_ns=frame_ts_ns,
                        vos_seq=stamped.seq,
                        vos_epoch=stamped_epoch,
                        worker_epoch=worker.epoch(),
                        # `drawn` = CÓ VẼ ô (kể cả nét đứt); `drawn_tin_cay` = nét LIỀN.
                        # Mẫu số all-visible dùng `drawn`; phép so "bám sát" dùng `drawn_tin_cay`.
                        drawn=_co_o,
                        drawn_tin_cay=_tin_cay,
                        # Nét đứt "chưa xác minh": ô CÓ được vẽ nhưng không phải ô tin cậy.
                        # Bản trước dùng `_ve_o` — biến đó KHÔNG BAO GIỜ được gán True ⇒ trường
                        # luôn False (P2 vòng 2 review 05-12).
                        drawn_chua_xac_minh=bool(_co_o and visualizer is not None
                                                 and visualizer.dang_chua_xac_minh),
                        bbox_model=tuple(stamped.result.bbox),
                        bbox_draw=(tuple(ve.bbox) if _co_o else None),
                        motion_reason=motion.reason if motion is not None else None,
                        motion_tracker=getattr(motion, "tracker_name", None),
                        pen_band_ratio=getattr(getattr(motion, "ends", None), "band_ratio", None),
                        **motion.rates.values if motion is not None else {},
                        **motion.slender.trace_fields() if motion is not None and motion.slender is not None else {},
                        overlay_ms=ms(draw_start_ns - overlay_start_ns),
                        prepare_ms=ms(overlay_start_ns - loop_ns),
                        previous_display_ms=previous_display_ms,
                        record_dropped=getattr(visualizer, "record_dropped", None),
                        draw_ms=ms(time.perf_counter_ns() - draw_start_ns),
                        hidden_nghi=bool(switch),
                        hidden_mat=bool(dang_bam_mat),
                        chua_xac_minh=bool(watch.chua_xac_minh),
                        co_visualizer=visualizer is not None,
                    )
            else:
                mode = "select"
                if trace is not None:
                    # Bước CHƯA có kết quả (hoặc đã bị clear): vẫn ghi một dòng render "không có
                    # ô" — nếu bỏ, mẫu số all-visible mất đúng những frame người xem thấy trống.
                    _k = dem_ve_theo_frame.get(frame_seq, 0) + 1
                    dem_ve_theo_frame[frame_seq] = _k
                    trace.render(
                        render_ns=time.perf_counter_ns(),
                        render_seq=_k,
                        render_seq_toan_cuc=so_lan_ve,
                        input_seq=frame_seq,
                        input_ts_ns=frame_ts_ns,
                        vos_seq=None,
                        vos_epoch=None,
                        worker_epoch=worker.epoch(),
                        drawn=False,
                        bbox_model=None,
                        bbox_draw=None,
                        hidden_nghi=False,
                        hidden_mat=False,
                        chua_xac_minh=False,
                        co_visualizer=visualizer is not None,
                        mode="select",
                    )
                img = selector.draw(frame)
                # 12-12: bỏ dòng gợi ý phím "[chọn ô] ..." — cùng lý do.

            so_lan_ve += 1
            display_ns = time.perf_counter_ns()
            key = chuan_hoa_phim(display(img, mode))
            previous_display_ms = ms(time.perf_counter_ns() - display_ns)
            disp_count += 1
            if time.monotonic() - disp_t0 > 2.0:      # cửa sổ trượt 2 giây
                disp_count, disp_t0 = 0, time.monotonic()
            if stop_on_source_end and frames.exhausted:
                # Nguồn đã cạn: vòng này đã vẽ frame CUỐI. Thoát thay vì chạy suy luận lặp lại trên
                # cùng một ảnh (đo được 1 790 bước trên 1 ảnh ⇒ mẫu bị nhân bản).
                break
            if key in QUIT_KEYS:
                break
            if key == CONTINUE_KEY and (watch.nghi or watch.chua_xac_minh):
                # "vẫn đúng đối tượng": xoá nghi, KHÔNG chọn lại ô.
                # 24-11 (review P1-a): điều kiện cũ chỉ `watch.nghi` ⇒ ở trạng thái `chua_xac_minh`
                # HUD MỜI bấm `c` mà `c` KHÔNG CÓ TÁC DỤNG ⇒ kẹt "chưa xác minh" tới hết phiên
                # (đúng cái người dùng phàn nàn, chỉ khác là còn thấy viền).
                da_chua_xac_minh = watch.chua_xac_minh
                watch.reset()
                _bao_nghi(False)
                switch = False
                # Từ 23-11: cờ nghi khiến session BỎ track (để đi tìm lại) ⇒ "tiếp tục" phải NEO
                # LẠI engine ở ô vừa bị nghi, không chỉ xoá cờ (nếu không, hệ vẫn đang ở trạng thái
                # tìm lại và người dùng tưởng đã xác nhận xong).
                # Chỉ neo lại khi CÓ Re-ID: không có Re-ID thì `c` giữ nguyên hành vi cũ (chỉ xoá cờ),
                # tránh reset ký ức SAM 2 + nháy HUD "kéo chuột chọn" vô ích (P2 review 23-11).
                if bbox_luc_nghi is not None and reid_session is not None:
                    worker.reanchor(bbox_luc_nghi)
                    consumed_seq = 0
                    last_bbox = bbox_luc_nghi
                # 24-11: quỹ đạo là dấu vết của vật ĐANG được quan sát; sau khi xác nhận, nối điểm
                # trước cú nhảy với vùng mới sẽ vẽ một đường xuyên khung (P2 review 24-11) ⇒ xoá.
                if visualizer is not None and da_chua_xac_minh:
                    visualizer.clear_trajectory()
                print("[track] da xac nhan: tiep tuc bam doi tuong hien tai")
                continue
            if key == RESET_KEY:
                motion = None
                search = None
                misses = 0
                watch.reset()          # chọn lại ⇒ xoá nghi của phiên trước
                if box_smoother is not None:
                    box_smoother.reset()   # chọn ô mới ⇒ ô vẽ phải bám ô mới ngay, không bò từ ô cũ
                if pen_size is not None:
                    pen_size.reset()
                _bao_nghi(False)
                switch = False
                last_bbox = None
                selector.bind(frame)
                worker.clear()
                consumed_seq = 0
                if visualizer is not None:
                    visualizer.reset()
                mode = "select"
                continue
            if mode == "select" and selector.has_bbox():
                watch.reset()          # phiên bám MỚI ⇒ xoá nghi (nếu không, ô vừa chọn vẫn bị ẩn)
                switch = False
                _bbox_moi = selector.take_bbox()
                # 23-11: ô chọn ĐẦU TIÊN + đếm lần chọn lại (replay + giải thích phiên)
                if summary.prompt_bbox is None:
                    summary.prompt_bbox = tuple(int(v) for v in _bbox_moi)
                else:
                    summary.reselect_n += 1
                # Cảnh báo nếu ô chọn phủ KHUÔN MẶT (đo 21-11: ô chọn trùng mặt IoU 0,768, và đặc trưng
                # tông da làm re-ID "nhận lại" vào mặt). Chỉ cảnh báo, KHÔNG sửa ô.
                try:
                    from src.face_guard import kiem_o_chon

                    _x1, _y1, _x2, _y2 = (int(v) for v in _bbox_moi)
                    _cau, _mat = kiem_o_chon(frame, (_x1, _y1, max(1, _x2 - _x1), max(1, _y2 - _y1)))
                    if _cau:
                        print(_cau, flush=True)
                    if _mat is not None and visualizer is not None:
                        # Vẽ ô mặt lên ảnh (không thể bỏ qua như một dòng console).
                        visualizer.canh_bao_o_chon_phu_mat(_mat)
                except Exception:              # fail-open
                    pass
                if motion_box:
                    motion = MotionOverlay(_bbox_moi, frame)
                    search = MotionSearch(frame, _bbox_moi) if reid_session is None else None
                    misses = 0
                worker.set_bbox(_bbox_moi)
                if visualizer is not None:
                    visualizer.reset()
            if max_frames is not None and summary.processed >= max_frames:
                break
            # Tính cả thời gian xử lý và bơm sự kiện trong chu kỳ 30 Hz.
            elapsed = (time.perf_counter_ns() - loop_ns)/1e9 if motion_box else 0
            time.sleep(max(0., _DISPLAY_SLEEP - elapsed))
    finally:
        # DỪNG nhạc cụ TRƯỚC rồi mới đọc (review độc lập 30-11, P3): đọc lúc worker còn chạy thì
        # `cham_n` hụt 1 (bước đang bay đã vào vòng lặp, chưa kịp cộng) ⇒ `cham_n == cong.n` không bao
        # giờ đúng và mọi phép trừ `processed - cham_n` lệch theo nhịp máy. Accessor chỉ đọc state dưới
        # lock nên sau `stop()` không phải chờ khoá nào; `CongMat`/bộ đếm không bị `stop()` xoá.
        # ⚠ CHỈ là **số chốt** khi `join(3.0)` KHÔNG timeout: timeout ⇒ thread còn sống và có thể cộng
        # thêm 1 sau lúc đọc (review vòng 13, P3-3 — đừng đọc câu này thành bảo đảm vô điều kiện).
        worker.stop()
        frames.stop()
        if async_record:
            visualizer.finish_live_recording()
        # Ba câu trả lời KHÁC nhau, đừng gộp (30-11): `hieu_luc` = model mặt có chạy được không,
        # `tat_do_o_chon` = cổng có bị tắt vì ô CHỌN phủ mặt không, `cham_n` = cổng có được HỎI ở bước
        # nào không. Gộp lại thì `bam_mat_n = 0` đọc thành "chưa gặp mặt" ở cả ba ca (review 30-11).
        # Ba phép đo ĐỘC LẬP: một cái ném thì hai cái kia vẫn phải có số (P3-6 — gộp chung một `try`
        # thì lỗi của `tat_do_o_chon()` xoá luôn `hieu_luc` tốt thành `None`).
        for _ten, _doc in (("cong_mat_co_model", worker.hieu_luc),
                           ("cong_mat_tat_do_o_chon", worker.tat_do_o_chon),
                           ("cong_mat_cham_n", worker.cham_cong_n),
                           ("box_trace", worker.trace_summary)):
            try:
                setattr(summary, _ten, _doc())
            except Exception:              # fail-open: số đo phụ không giết phiên
                setattr(summary, _ten, None)
    return summary
