"""
Visualizer — lớp vẽ HUD trình bày hoàn chỉnh cho demo bảo vệ (ticket 06).

Chức năng: nhận frame gốc + TrackingResult từng frame → trả ảnh HUD gồm:
  - Segmentation Mask tô màu bán trong suốt (alpha blend, giống `draw_overlay_minimal`);
  - ô bao (bbox) quanh đối tượng;
  - (03-12) QUỸ ĐẠO KHÔNG CÒN VẼ LÊN HUD — yêu cầu người dùng ("bỏ hết các đường tím đi ...
    cho đỡ giựt"). Điểm vẫn được THU vào deque giới hạn (`max_trajectory`) vì
    `scripts/make_trajectory_media.py` dựng ảnh quỹ đạo offline cho báo cáo (yêu cầu 5 đề cương);
  - text HUD FPS hiệu dụng + độ trễ ms/frame, nhãn tiếng Việt vẽ qua PIL + font TTF
    (cv2.putText dùng font Hershey ASCII — không render nổi chữ có dấu; fallback ASCII
    khi máy không có font TTF);
  - tuỳ chọn ghi video mp4 bản đã overlay (`open_recorder` — bật/tắt qua config/CLI).

Input  : frame (H, W, 3) uint8 BGR + TrackingResult (mask, bbox, score, elapsed_ms).
Output : ảnh HUD cùng kích thước frame; ảnh ghi ra file mp4 nếu recorder đã mở.
Lưu ý  : `reset()` xoá quỹ đạo + số liệu trượt khi người dùng chọn lại đối tượng
         (phím r — ticket 05); recorder giữ nguyên để ghi liền mạch cả 2 phiên.
"""
import os
import time
from collections import deque
from functools import lru_cache

import cv2
import numpy as np

# ---------- cấu hình vẽ (đổi qua tham số __init__, config YAML đầy đủ là ticket 08) ----------

_COLOR_MASK = (0, 140, 255)      # BGR cam — cùng màu fixture/ticket 04
_COLOR_BOX = (0, 0, 255)         # BGR đỏ
_COLOR_TEXT = (255, 255, 255)    # BGR trắng
_COLOR_LOST = (0, 0, 255)        # BGR đỏ — banner mất dấu
# 03-12: "nghi đổi đối tượng" / "chưa xác minh" chuyển từ VÀNG sang ĐỎ (yêu cầu người dùng).
# Nét đứt (không tô mask, không quỹ đạo) vẫn là thứ phân biệt với ô đặc đỏ của lúc đang bám.
_COLOR_NGHI = (0, 0, 255)        # BGR đỏ — ô NÉT ĐỨT khi "nghi đổi đối tượng" (ticket #45)
_MASK_ALPHA = 0.35
_LINE_THICKNESS = 2
# Dải HUD phía trên (FPS / độ trễ / điểm tin cậy / Overlay / banner) chiếm tới ~y=110 ở khung 480p.
# Nhãn dán trên ĐỈNH ô (`y1 - 6`) rơi vào dải này khi vật ở nửa trên khung ⇒ **chữ đè chữ** (đo 25-11,
# phiên `demoip_1125-100334` t≈37,8 s: "CHUA XAC MINH" của ô chồng lên dòng banner cùng câu).
_HUD_DAY = 130
_LATENCY_WINDOW = 30             # cửa sổ trượt để tính FPS/độ trễ trên HUD

# Danh sách font TTF phổ biến hỗ trợ tiếng Việt (Linux/windows/macOS) — thử lần lượt
_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
)
# Cho phép override bằng biến môi trường (máy nào font khác)
_FONT_ENV = "CAMAI_FONT_PATH"


def find_vietnamese_font():
    """Trả đường dẫn font TTF hỗ trợ tiếng Việt đầu tiên tìm thấy, hoặc None.

    Ưu tiên biến môi trường CAMAI_FONT_PATH nếu người dùng chỉ định.
    """
    env = os.environ.get(_FONT_ENV)
    if env and os.path.isfile(env):
        return env
    for path in _FONT_CANDIDATES:
        if os.path.isfile(path):
            return path
    return None


def ve_o_net_dut(img, x1, y1, x2, y2, color=_COLOR_NGHI, do_day=_LINE_THICKNESS, dai=8):
    """Vẽ ô bao NÉT ĐỨT — dấu hiệu "ô này là SUY DIỄN, chưa phải bằng chứng" (ticket #45).

    Vì sao cần kiểu vẽ riêng thay vì ẩn sạch: đo phiên `demoip_1123-144505`, cổng "nghi đổi đối
    tượng" bật ở f144 rồi KHÔNG tự xoá (không có re-ID để reset) ⇒ **50/194 frame = 25,8 % phiên
    trắng hoàn toàn**, dù vật vẫn rõ trong khung (giây 20,5 của `_web.mp4`). Ẩn sạch không phải là
    "an toàn" — nó là "mất hết thông tin". Nét đứt giữ được cả hai: người xem THẤY hệ đang ở đâu,
    và BIẾT hệ không dám khẳng định mask đó đúng.
    """
    if dai <= 0:                      # `range(..., dai*2)` với dai=0 ném ValueError
        return
    x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
    if x2 <= x1 or y2 <= y1:
        return
    h, w = img.shape[:2]
    # Clamp: một bbox hỏng (`x2` cực lớn) làm số vòng lặp = width/16 ⇒ treo nhịp phát.
    x1, x2 = max(0, min(x1, w - 1)), max(0, min(x2, w - 1))
    y1, y2 = max(0, min(y1, h - 1)), max(0, min(y2, h - 1))
    if x2 <= x1 or y2 <= y1:
        return
    for x in range(x1, x2, dai * 2):            # cạnh trên + dưới
        cv2.line(img, (x, y1), (min(x + dai, x2), y1), color, do_day)
        cv2.line(img, (x, y2), (min(x + dai, x2), y2), color, do_day)
    for y in range(y1, y2, dai * 2):            # cạnh trái + phải
        cv2.line(img, (x1, y), (x1, min(y + dai, y2)), color, do_day)
        cv2.line(img, (x2, y), (x2, min(y + dai, y2)), color, do_day)


# Số frame LẶP TỐI ĐA cho một lần ghi (ticket #44). 60 frame @30 fps = 2 s.
# Vì sao cần trần: nhịp hiển thị có thể đứng (model nặng, cửa sổ bị kéo, máy treo) — nếu không
# chặn, một lần treo 10 s sẽ đẩy 300 frame lặp vào file và (tệ hơn) mọi lần ghi sau đều dính trần,
# biến file demo thành slideshow. Vượt trần thì REBASE đồng hồ theo số frame đã ghi.
_MAX_LAP_FRAMES = 60

# 28-11: KHÔNG còn "bấm r chọn lại". Đo lại trên clip "vật rời khung rồi vào lại" có GT người tô
# (`data/clip_be2.mp4` + `docs/gt/vat_be_vaolai`, `git_rev be6e12f`, `--no-reid`, 441 frame):
# vật vắng ⇒ mask **0 px suốt 82 bước** (score âm −1,5 → −4,2, không bịa), vật về ⇒ bám lại trong
# **1–2 bước** (bước 336: 11 648 px → 337: 47 034 px), mIoU **0,8764** (n=7), f344 = 0,8051 ngay
# frame GT đầu tiên sau khi về. Tức lan truyền liên tục TỰ nhận lại được, không cần ai bấm `r` —
# câu cũ mời người vận hành can thiệp đúng lúc hệ đang chờ và sẽ tự bám lại.
# Artifact: `.scratch/be2_kiem28_{metrics.csv,run_info.json}`, `.scratch/be2_kiem28_masks/`.
_LOST_KHONG_REID = "MẤT DẤU — chờ vật vào lại khung"
# "ĐANG TÌM LẠI" chứ không "TỰ TÌM LẠI": đó là việc hệ ĐANG LÀM, không phải lời hứa về KẾT QUẢ.
# Vì sao (P2 review 23-11): `--reid --reid-cue face` khi đang bám VẬT ⇒ kho mẫu rỗng ⇒
# `best_match` luôn -1 ⇒ KHÔNG BAO GIỜ nhận lại (đo: 201 frame, 180 mất dấu, reid_score -1
# suốt phiên). Câu "tự tìm lại" trong ca đó là hứa suông.
_LOST_CO_REID = "MẤT DẤU — ĐANG TÌM LẠI"

# 28-11-2026: vùng đang bám TRÙNG KHUÔN MẶT trong khi ô CHỌN không phải mặt (`face_guard.CongMat`).
# Vì sao phải nói ra thay vì chỉ ẩn: người dùng focus VẬT, thấy màn hình trống mà không biết hệ
# đang làm gì thì sẽ tưởng hệ hỏng. Câu này nói đúng sự việc đã đo (phiên `demoip_1127-220109`:
# bám mặt từ bước 219 tới hết phiên) và KHÔNG hứa gì thêm — không "tự tìm lại", không "bấm r".
# "TRÙNG" chứ không "LÀ": cổng đo được FP 0,4–0,7 % (ca bám chai dầu chỉ chạm cằm) ⇒ câu khẳng
# định tuyệt đối là hứa hơn dữ liệu.
_BAM_MAT = "KHÔNG PHẢI VẬT — VÙNG ĐANG BÁM TRÙNG KHUÔN MẶT"
# "TRUNG" chứ không "LA": cổng đo được FP 0,4–0,7 % (ca bám chai dầu chỉ chạm cằm, 28-11) ⇒ câu
# khẳng định tuyệt đối là hứa hơn dữ liệu. Người xem vẫn hiểu đúng việc: hệ không vẽ vì vùng bám
# trùng khuôn mặt.
_BAM_MAT_ASCII = "KHONG PHAI VAT - VUNG BAM TRUNG KHUON MAT"


def lost_banner_text(tu_tim_lai, co_font=True):
    """Câu banner khi mất dấu — CÙNG một luật cho mọi đường vẽ (ticket #43).

    Vì sao phải phụ thuộc re-ID: đo phiên `demoip_1123-144505` (re-ID TẮT, `git_rev 42efc56`)
    banner in "MẤT DẤU — TỰ TÌM LẠI" trong khi hệ **không có re-ID** ⇒ người xem (và video nộp bài)
    được hứa một việc hệ không làm được.

    Bản 23-11 kết luận quá tay: "không có re-ID thì chỉ nói việc người dùng phải làm: bấm `r`".
    Đo 28-11 cho thấy lan truyền liên tục (SAM 2) **tự** trả mask rỗng khi vật vắng rồi **tự** bám
    lại khi vật về (mIoU 0,8764; xem comment của `_LOST_KHONG_REID`) ⇒ câu đúng là việc hệ ĐANG
    CHỜ, không phải việc người dùng phải bấm. `r` vẫn dùng được, nhưng không phải đường duy nhất.

    `co_font=False` → bản ASCII (cv2.putText/Hershey không vẽ được dấu tiếng Việt).
    """
    if tu_tim_lai:
        return _LOST_CO_REID if co_font else "MAT DAU - DANG TIM LAI"
    return _LOST_KHONG_REID if co_font else "MAT DAU - CHO VAT VAO LAI"


class Visualizer:
    """Lớp vẽ HUD mỗi frame + quản lý quỹ đạo (deque) + ghi video mp4."""

    def __init__(self, max_trajectory=100, font_path=None, font_size=16,
                 show_trajectory=False, trajectory_seconds=None):
        """
        max_trajectory: số điểm quỹ đạo tối đa giữ trong deque (điểm cũ tự rơi ra). KHÔNG còn ảnh
            hưởng gì tới HUD — chỉ còn ý nghĩa cho ảnh quỹ đạo offline của báo cáo.
        trajectory_seconds: nếu đặt, cửa sổ giữ điểm theo **THỜI GIAN** chứ không theo SỐ ĐIỂM.
            Giữ lại cùng lý do trên: cùng 100 điểm mang nghĩa khác nhau theo tốc độ máy (**16 s** ở
            6,3 bước/s, **32 s** ở 3,1 bước/s) ⇒ ảnh quỹ đạo cho báo cáo phải cắt theo thời gian.
        font_path      : đè font tìm tự động (None → find_vietnamese_font()).
        font_size      : cỡ chữ HUD (px).
        show_trajectory: **THAM SỐ TƯƠNG THÍCH, KHÔNG CÒN TÁC DỤNG** (03-12). Đường quỹ đạo đã bị
            bỏ hẳn khỏi HUD theo yêu cầu người dùng; nhận tham số để caller/CLI cũ không vỡ, nhưng
            `True` cũng KHÔNG vẽ gì. Xem mục 3 trong `render()`.
        """
        self.max_trajectory = int(max_trajectory)
        self.trajectory_seconds = (float(trajectory_seconds)
                                  if trajectory_seconds and float(trajectory_seconds) > 0 else None)
        # Khi bật cửa sổ THỜI GIAN, trần theo SỐ ĐIỂM phải nới ra: 5 s ở 30 bước/s là 150 điểm, mà
        # `maxlen=100` sẽ âm thầm cắt còn 3,33 s (P2 review 24-11). Cửa sổ thời gian là trần thật.
        _tran = self.max_trajectory
        if self.trajectory_seconds:
            _tran = max(_tran, int(self.trajectory_seconds * 60) + 2)
        self._trajectory = deque(maxlen=_tran)  # (cx, cy) tâm đối tượng
        self._traj_ts = deque(maxlen=_tran)     # mốc thời gian của từng điểm
        self._latencies = deque(maxlen=_LATENCY_WINDOW)       # ms, cửa sổ trượt
        self._font_path = font_path or find_vietnamese_font()
        self._font_size = int(font_size)
        # TƯƠNG THÍCH: giữ thuộc tính để caller/test cũ không vỡ, nhưng KHÔNG nhánh vẽ nào đọc nó
        # nữa (03-12 đã bỏ hẳn đường quỹ đạo khỏi HUD).
        self.show_trajectory = bool(show_trajectory)
        # Ngưỡng nhận lại (do run_live set) — chỉ để HUD hiện "khop X / can Y" cho minh bach.
        self.reid_threshold = None
        self._writer = None      # cv2.VideoWriter khi ghi video
        self._frames_written = 0 # số frame ĐÃ ghi thật (để `recording` không nói dối khi 0 frame)
        self._pending_recorder = None  # (path, fps) chờ frame đầu để biết kích thước
        self._recorder_fps = 30.0    # fps khai báo của file đang ghi
        self._rec_t0 = None          # mốc thời gian của frame ĐẦU trong file (pacing, #44)
        self._pace_realtime = False  # giữ nhịp thời gian thực (chỉ nguồn LIVE)
        self._t_ve_dau = None        # mốc frame ĐẦU ĐƯỢC VẼ (đo nhịp phát, ticket #44)
        self._so_lan_ve = 0          # số lần gọi render() (frame hiển thị)
        self.lost_frames = 0     # tổng số frame mask rỗng (độ ổn định bám bắt)
        self.consecutive_lost = 0  # số frame mất dấu liền tiếp (hiện tại)
        # Trạng thái vẽ của lần `render()` GẦN NHẤT — chỉ để BÊN NGOÀI đọc lại "lần vẽ này có
        # thật sự vẽ ô/mask không" (trace, chẩn đoán). Không đổi hành vi vẽ. `None` = chưa vẽ lần nào.
        self.dang_an = None
        self.dang_nghi = None
        self.dang_chua_xac_minh = None
        # Ô có THẬT SỰ được vẽ ở lần `render()` gần nhất không (kể cả nét đứt). Ba cờ trên KHÔNG
        # trả lời được câu này: nhánh "nghi" vẽ nét đứt TRONG KHI `dang_an` vẫn True (vì `dang_an`
        # gộp cả `switch_warning`) ⇒ suy từ chúng sẽ ghi sai vào trace (đo 05-12).
        self.o_da_ve = False
        # Có bật re-ID hay không — CHỈ dùng để chọn CÂU ở banner mất dấu (ticket #43).
        # Vì sao phải biết: đo phiên `demoip_1123-144505` (re-ID TẮT, `git_rev 42efc56`) banner in
        # "MẤT DẤU — TỰ TÌM LẠI" trong khi hệ KHÔNG có re-ID ⇒ không tự tìm lại được gì, mà câu đó
        # đi thẳng vào video nộp bài. Mặc định `False`: không biết thì KHÔNG được hứa.
        self.reid_enabled = False

    # ---------- API công khai ----------

    def update(self, frame, result, switch_warning=False, reid_state=None, reid_score=None,
               reid_vetoed=False, chua_xac_minh=False, bam_mat=False):
        """Vẽ HUD lên bản sao frame; trả ảnh (H, W, 3) uint8; ghi ra mp4 nếu recorder mở.

        Dùng cho vòng lặp tuần tự (1 lần suy luận = 1 lần hiển thị). Chế độ hiển thị tách
        luồng dùng `consume()` mỗi lần suy luận và `render()` mỗi frame hiển thị.
        """
        self.consume(result)
        return self.render(frame, result, switch_warning=switch_warning,
                           reid_state=reid_state, reid_score=reid_score,
                           reid_vetoed=reid_vetoed, chua_xac_minh=chua_xac_minh,
                           bam_mat=bam_mat)

    def consume(self, result):
        """Cập nhật trạng thái tích luỹ theo 1 KẾT QUẢ suy luận: quỹ đạo, latency, mất dấu.

        Tách khỏi `render()` để chế độ tách luồng không nhân đôi điểm quỹ đạo khi vẽ nhiều
        frame hiển thị cho cùng một kết quả.
        """
        if result.bbox != (0, 0, 0, 0):
            x1, y1, x2, y2 = [int(v) for v in result.bbox]
            self._trajectory.append((int((x1 + x2) / 2), int((y1 + y2) / 2)))
            self._traj_ts.append(time.monotonic())
            self._cat_qua_khu()
        # CHỈ ghi mẫu khi bước này ĐO ĐƯỢC thời gian engine (`> 0`). Từ 02-12 các bước bị cổng NHẬN
        # loại mang chi phí THẬT (`mask_thap` median 123–140 ms) nên chúng PHẢI vào cửa sổ — HUD tụt
        # trong lúc đó là đúng (máy đang bận dò lại). Ngược lại bước nghỉ `nghi_goi_lai` báo 0,0 ms
        # (không chạy model): gộp số 0 giả đó vào `mean` làm `effective_fps = 1000/mean` nhảy lên
        # hàng chục FPS đúng lúc hệ ĐANG mất dấu — bẫy "0 ≠ đo được 0" (§6). Bỏ mẫu 0 ⇒ cửa sổ giữ
        # số của lần VOS gần nhất thay vì tự pha loãng.
        elapsed = float(getattr(result, "elapsed_ms", 0.0) or 0.0)
        if elapsed > 0:
            self._latencies.append(elapsed)
        if result.mask is None or not result.mask.any():
            self.lost_frames += 1
            self.consecutive_lost += 1
        else:
            self.consecutive_lost = 0

    def _cat_qua_khu(self):
        """Bỏ điểm cũ hơn `trajectory_seconds` (chỉ khi cửa sổ thời gian được bật)."""
        if not self.trajectory_seconds or not self._traj_ts:
            return
        moc = time.monotonic() - self.trajectory_seconds
        # `len > 1`: cửa sổ cực nhỏ (hoặc 2 lần gọi dồn) không được xoá sạch quỹ đạo — giữ ít nhất
        # điểm vừa thêm (P3 review 24-11).
        while len(self._traj_ts) > 1 and self._traj_ts[0] < moc:
            self._traj_ts.popleft()
            if self._trajectory:
                self._trajectory.popleft()

    def canh_bao_o_chon_phu_mat(self, face_xywh, giay: float = 4.0) -> None:
        """Khoanh đỏ ô KHUÔN MẶT mà ô chọn đang phủ, giữ trên màn hình `giay` giây.

        Vì sao vẽ chứ không chỉ in console (đo 21-11): console đã in `IoU 0.76` mà người dùng vẫn chọn
        ô trùm mặt 3 lần liền. Khoanh đỏ lên ảnh là thứ không thể bỏ qua.
        """
        import time as _time

        if face_xywh is None:
            self._face_warning = None
            return
        self._face_warning = (tuple(float(v) for v in face_xywh[:4]), _time.monotonic() + float(giay))

    def _ve_vien_mask(self, img, mask) -> None:
        """Vẽ VIỀN mask (không tô) — kiểu "CHƯA XÁC MINH" (24-11).

        Dùng contour của chính mask SAM 2 (không phải ô chữ nhật): người xem vẫn thấy hình dạng
        vùng hệ đang bám, nhưng màu/độ đặc khác hẳn mask tin cậy (cam tô mờ) và không có quỹ đạo.
        """
        if mask is None or getattr(mask, "shape", None) != img.shape[:2]:
            # REVIEW 24-11 (P3): mask khác kích thước frame (nguồn đổi độ phân giải giữa phiên) thì vẽ
            # ra là vẽ SAI TOẠ ĐỘ mà không báo gì. `live_tracking._annotate` đã bỏ hẳn mask đó ⇒ hai
            # đường vẽ phải cùng luật.
            return
        try:
            found = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL,
                                     cv2.CHAIN_APPROX_SIMPLE)
            contours = found[0] if len(found) == 2 else found[1]
            cv2.drawContours(img, contours, -1, _COLOR_NGHI, 1)
        except cv2.error:
            return                        # mask lạ (rỗng/kích thước sai) ⇒ bỏ qua, không giết phiên

    def _draw_face_warning(self, img) -> None:
        canh = getattr(self, "_face_warning", None)
        if not canh:
            return
        import time as _time

        face, het_han = canh
        if _time.monotonic() > het_han:
            self._face_warning = None
            return
        x, y, w, h = (int(v) for v in face)
        cv2.rectangle(img, (x, y), (x + w, y + h), (0, 0, 255), 3)
        for i, chu in enumerate(("O BAN CHON PHU KHUON MAT", "bam 'r' chon lai o CHI quanh vat")):
            self._put_text(img, chu, (max(6, x), max(20, y - 12 + i * 24)))

    def render(self, frame, result, overlay_age_ms=None, display_fps=None,
               switch_warning=False, reid_state=None, reid_score=None, reid_vetoed=False,
               chua_xac_minh=False, bam_mat=False):
        """Vẽ mask + ô bao + quỹ đạo + HUD lên bản sao frame (KHÔNG đổi trạng thái tích luỹ).

        `bam_mat`: vùng đang bám là KHUÔN MẶT (cổng `src/face_guard.CongMat`, 28-11) ⇒ KHÔNG vẽ
        mask/ô/quỹ đạo, chỉ nói lý do. Khác `switch_warning` ở chỗ nó KHÔNG latch: mặt ra khỏi
        vùng bám là bước sau vẽ lại bình thường, không cần bấm phím.
        """
        img = frame.copy()
        if self._t_ve_dau is None:
            self._t_ve_dau = time.monotonic()
        self._so_lan_ve += 1

        # 0) KHÔNG vẽ gì của vật khi đang MẤT DẤU (21-11, cùng luật với `bam` của worker live).
        # Lý do: banner "MAT DAU - TU TIM LAI" ở dưới mâu thuẫn trực tiếp với một ô bao còn trên ảnh —
        # ô đó là ô VOS ĐÓNG BĂNG (SAM 2 còn trả bbox khi mask đã rỗng), tức "ô ma" mà người xem không
        # phân biệt được với "đang bám". Đường worker (`_annotate`) đã ẩn; CLI phải giống thì buổi demo
        # mới không nói hai chuyện.
        # Ngưỡng DÙNG CHUNG với worker live (`live_tracking._BAM_NO_EVIDENCE_FRAMES = 2`): trước đó CLI
        # ẩn ngay frame mất dấu ĐẦU TIÊN còn worker dung sai 2 frame ⇒ hai đường demo hành xử khác nhau
        # (review 21-11, P3). Import trong hàm để `visualizer` không phụ thuộc nặng vào `live_tracking`.
        from src.live_tracking import _BAM_NO_EVIDENCE_FRAMES

        # 21-11 → 23-11: NGHI ĐỔI ĐỐI TƯỢNG (cổng nhảy, có NHỚ) **KHÔNG còn ẩn y như mất dấu** —
        # từ ticket #45 nó vẽ ô NÉT ĐỨT (`ve_o_net_dut`, xem `dang_nghi` bên dưới).
        # 27-11: bỏ HẲN chữ "NGHI" (nhãn trên ô và banner `NGHI DOI TUONG — r: … | c: …`) theo yêu
        # cầu của người demo: phiên `demoip_1127-180352` cổng này KHÔNG bật lần nào, còn chữ thì hiện
        # như một lời thú nhận không kèm hành động nào người xem làm được. Trạng thái vẫn còn nhìn
        # thấy (ô nét đứt, đỏ từ 03-12), phím `c`/`r` vẫn chạy — chỉ bỏ chữ.
        # Comment cũ ("ẩn y như mất dấu") chỉ đúng cho bản 21-11; giữ phần LÝ DO bên dưới vì vẫn đúng:
        # đo trên phiên
        # `demoip_1121-121732`, sau cú nhảy ở f178 hệ bám sang cửa/tường be CÙNG TÔNG và vẽ mask sai
        # thêm 65 frame; `track_cos` chứng minh KHÔNG phân biệt được (0,752–0,989 nằm trong dải ca
        # đúng) ⇒ chỗ duy nhất còn đúng là NGỪNG VẼ và xin người dùng quyết (r/c), thay vì vẽ một
        # vùng mà hệ không có bằng chứng.
        dang_mat_dau = (self.consecutive_lost >= _BAM_NO_EVIDENCE_FRAMES
                        or switch_warning)
        # "NGHI ĐỔI ĐỐI TƯỢNG" KHÁC "mất dấu": mất dấu thì không có gì để vẽ, còn nghi thì VẪN có ô
        # (chỉ là ô đáng ngờ) ⇒ vẽ NÉT ĐỨT thay vì ẩn sạch (ticket #45, xem `ve_o_net_dut`).
        dang_nghi = bool(switch_warning) and self.consecutive_lost < _BAM_NO_EVIDENCE_FRAMES
        # 24-11: trạng thái THỨ BA — "đã bám ổn định lại nhưng CHƯA ai xác nhận" (xem
        # `IdentityWatch.chua_xac_minh`). Phiên `demoip_1124-125109`: hệ **tự bám lại đúng vật** ở
        # t≈40 s mà vẫn bị ẩn ⇒ 109/246 = 44,3 % phiên chỉ có ô nét đứt. Ẩn tiếp là SAI (mất cả
        # buổi demo), vẽ y như đã kiểm cũng SAI (ca 21-11 bám sang cửa/tường cùng tông, 65 frame) ⇒
        # vẽ được nhưng KHÁC kiểu: viền nét đứt, KHÔNG tô, KHÔNG quỹ đạo, kèm câu xin xác nhận.
        dang_chua_xac_minh = (bool(chua_xac_minh) and not dang_mat_dau and not dang_nghi
                              and not bam_mat)

        # 28-11: cổng MẶT — vùng đang bám LÀ khuôn mặt người, không phải vật được chọn. Không vẽ
        # gì của "vật" (mask/ô/quỹ đạo): vùng đó không phải thứ đang cần theo dõi. Cũng KHÔNG dùng
        # kiểu "chưa xác minh" (nét đứt mời bấm `c`): không có gì để xác minh — đây là mặt người,
        # xác nhận nó chỉ khoá cái sai vào engine.
        dang_bam_mat = bool(bam_mat)
        dang_an = dang_mat_dau or dang_bam_mat
        # Ghi lại QUYẾT ĐỊNH của riêng lần vẽ này (không suy lại từ result ở nơi khác).
        self.dang_an = bool(dang_an)
        self.dang_nghi = bool(dang_nghi)
        self.dang_chua_xac_minh = bool(dang_chua_xac_minh)

        # 1) tô mask bán trong suốt
        if not dang_an and not dang_nghi and result.mask is not None and result.mask.any():
            if dang_chua_xac_minh:
                self._ve_vien_mask(img, result.mask)
            else:
                tint = img.copy()
                tint[result.mask] = _COLOR_MASK
                img = cv2.addWeighted(img, 1.0 - _MASK_ALPHA, tint, _MASK_ALPHA, 0)

        # 2) ô bao — CHỈ khi còn bằng chứng (xem mục 0); đang NGHI thì nét đứt để không ai đọc
        #    nhầm đây là kết quả đã kiểm.
        x1, y1, x2, y2 = [int(v) for v in result.bbox]
        # Nhãn dán TRÊN đỉnh ô — CHỈ khi đỉnh ô nằm dưới dải HUD. Nếu không thì BỎ nhãn (25-11):
        # dán xuống trong ô sẽ đè lên mask, còn dán ở `y1 - 6` sẽ chồng lên dòng banner cùng câu (đo
        # phiên `demoip_1125-100334` t≈37,8 s). Banner dài ở `y=104` LUÔN được vẽ ở cả hai trạng thái
        # này, nên bỏ nhãn ngắn không mất thông tin.
        co_cho_nhan = (y1 - 6) >= _HUD_DAY
        self.o_da_ve = False       # gán lại mỗi lần vẽ; nhánh nào vẽ ô thì bật True
        if not dang_an and not dang_nghi and dang_chua_xac_minh and x2 > x1 and y2 > y1:
            ve_o_net_dut(img, x1, y1, x2, y2)
            self.o_da_ve = True
            if co_cho_nhan:
                self._put_text(img, "CHUA XAC MINH", (x1, y1 - 6))
        elif not dang_an and not dang_nghi and x2 > x1 and y2 > y1:
            cv2.rectangle(img, (x1, y1), (x2, y2), _COLOR_BOX, _LINE_THICKNESS)
            self.o_da_ve = True
        elif dang_nghi and not dang_bam_mat and x2 > x1 and y2 > y1:
            # 27-11: KHÔNG dán nhãn lên ô nữa — chữ "NGHI" đã bỏ khỏi HUD (xem mục 4).
            # 28-11: cổng MẶT có thể NHẢY latch (`dang_nghi`) trong khi mask vẫn còn ⇒ thiếu
            # `not dang_bam_mat` thì ô nét đứt vẫn vẽ TRÊN MẶT, phá hợp đồng "bam_mat ⇒ không vẽ ô"
            # (review độc lập 28-11).
            ve_o_net_dut(img, x1, y1, x2, y2)
            self.o_da_ve = True

        # 3) QUỸ ĐẠO: ĐÃ BỎ HẲN việc vẽ lên HUD (03-12). Không còn nhánh nào vẽ polyline/marker;
        #    `show_trajectory` chỉ còn là tham số TƯƠNG THÍCH (True cũng không vẽ gì).
        #    Điểm vẫn được THU vào `_trajectory` vì `scripts/make_trajectory_media.py` dựng ảnh quỹ
        #    đạo offline cho báo cáo (yêu cầu 5 của đề cương) — bỏ phần thu là bỏ luôn khả năng đó.
        #    Muốn vẽ lại trên HUD phải viết code mới, kèm đo độ giật trước/sau.

        # 4) HUD (FPS/độ trễ/điểm tin cậy) + banner mất dấu + tuổi overlay nếu có
        fps = self.effective_fps if display_fps is None else display_fps
        self._draw_hud(img, result.score, fps=fps)
        if overlay_age_ms is not None:
            self._put_text(img, f"Overlay: {overlay_age_ms:.0f} ms truoc",
                           (8, 80))
        if dang_bam_mat:
            # Nói ĐÚNG việc hệ đang thấy, không mời bấm gì: vật quay lại khung là ô tự hiện lại
            # (cổng không latch). Chữ có dấu cần font; không có font thì `_put_text` tự hạ ASCII.
            self._put_text(img, _BAM_MAT if self._font_path else _BAM_MAT_ASCII, (8, 104))
        elif self.consecutive_lost > 0 and not switch_warning:
            # 24-11: khi đang NGHI thì KHÔNG in chồng banner "MẤT DẤU" (phiên `demoip_1124-125109`
            # t≈47 s có 2 banner cùng lúc, hai câu nói hai chuyện). Từ 27-11 trạng thái nghi không
            # còn chữ nào, nên càng không được để banner "MẤT DẤU" nói sai sự thật.
            self._draw_lost_banner(img, self.reid_enabled)
        if dang_chua_xac_minh:
            self._put_text(img, "CHUA XAC MINH — c: van dung, tin cay | r: chon lai", (8, 104))
        if reid_state == "reacquiring":
            # Hiện cả ngưỡng để người xem (thầy) hiểu đây là quyết định có ngưỡng, không phải bám bừa:
            # "khop 0.59 / can >= 0.70" = có ứng viên nhưng chưa đủ tin → vẫn đang tìm.
            thr = getattr(self, "reid_threshold", None)
            if reid_vetoed:
                # P1 review 21-11: ứng viên VƯỢT ngưỡng nhưng bị BỎ vì trùng khuôn mặt/đầu.
                # Không nói rõ thì HUD in "khop 0.90 / can 0.75" ⇒ người xem hiểu NGƯỢC
                # ("đủ điểm mà không nhận" = hệ hỏng), trong khi lý do thật là veto.
                detail = " (BO: ung vien trung KHUON MAT)"
            elif reid_score is None or reid_score < 0:
                # "không có ứng viên" thường vì CHƯA CÓ MẪU ĐẶC TRƯNG (ô chọn chạm mép khung —
                # xem src/reid.py HINT_CHAM_MEP); nói thẳng để người xem/demo không đoán mò.
                detail = " (chua co ung vien — kiem tra vat chon co cham mep khung)"
            elif thr:
                detail = f" (khop {reid_score:.2f} / can {float(thr):.2f})"
            else:
                detail = f" (khop {reid_score:.2f})"
            self._put_text(img, f"DANG TIM LAI...{detail}", (8, 128))

        # 4b) cảnh báo "ô chọn phủ khuôn mặt" (tự hết hạn) — vẽ ĐÈ lên mọi thứ
        self._draw_face_warning(img)

        # 5) ghi nếu recorder đang mở
        self._write(img)
        return img

    def clear_trajectory(self) -> None:
        """Chỉ xoá QUỸ ĐẠO (giữ số liệu FPS/mất dấu).

        Vì sao cần riêng (24-11, review P2): sau khi người dùng xác nhận (`c`) một vùng "chưa xác
        minh", nối điểm TRƯỚC cú nhảy với vùng mới sẽ vẽ một **đường thẳng xuyên khung** — mà đây là
        thứ đi thẳng vào video demo với nhãn "quỹ đạo theo thời gian thực". `reset()` thì xoá cả
        `_latencies` (làm HUD FPS nhảy về 0) nên không dùng lại được.
        """
        self._trajectory.clear()
        self._traj_ts.clear()

    def reset(self):
        """Xoá quỹ đạo + số liệu trượt + bộ đếm mất dấu (khi chọn lại đối tượng — phím r)."""
        self._trajectory.clear()
        self._traj_ts.clear()
        self._latencies.clear()
        self.lost_frames = 0
        self.consecutive_lost = 0

    @property
    def trajectory_points(self):
        return tuple(self._trajectory)

    @property
    def effective_fps(self):
        """FPS hiệu dụng theo độ trễ trung bình trong cửa sổ trượt (trung thực ADR-0002).

        Mẫu số là các bước **CÓ đo thời gian engine** (`consume()` bỏ mẫu `elapsed_ms = 0`: bước
        nghỉ dò lại không chạy model, gộp vào là tự bịa ra FPS cao — xem `consume`).
        """
        if not self._latencies:
            return 0.0
        mean_ms = float(np.mean(self._latencies))
        return 1000.0 / mean_ms if mean_ms > 0 else 0.0

    @property
    def mean_latency_ms(self):
        return float(np.mean(self._latencies)) if self._latencies else 0.0

    # ---------- ghi video ----------

    def open_recorder(self, path, fps=30.0, frame_size=None, pace_realtime=False):
        """Bật ghi mp4.

        frame_size=(W, H): mở ngay, trả True/False theo VideoWriter mở được.
        frame_size=None  : trả True và trì hoãn mở tận update() đầu tiên (khi mới biết
                           kích thước frame) — hợp hữu dụng với live/cam lạ.
        pace_realtime    : giữ nhịp theo ĐỒNG HỒ THỰC (lặp frame cho đủ) — CHỈ dùng cho nguồn LIVE.

        Vì sao phải là cờ riêng thay vì luôn bật (ticket #44): nguồn LIVE chạy chậm hơn fps khai báo
        (model ~6–11 bước/s, hiển thị ~20 fps) nên ghi 1:1 làm video NGẮN hơn thực 1,5 lần — đo trên
        phiên `demoip_1123-144505`: 30,76 s thực → file 20,83 s. Nhưng khi render một CLIP có sẵn thì
        điều ngược lại mới đúng: video phải chạy đúng fps của clip (30 fps), KHÔNG được kéo dài theo
        tốc độ model (một clip 333 frame sẽ thành 29 s thay vì 11 s). ⇒ mặc định TẮT, chỉ bật cho
        nguồn live ở `tools/run_live.py`.
        """
        self.close_recorder()
        # Đặt TRƯỚC nhánh `frame_size is not None`: nhánh đó `return` sớm, đặt sau là cờ bị bỏ rơi
        # mà `_write` vẫn chạy theo giá trị cũ (bug thật, test `...pace30frame` bắt được).
        self._pace_realtime = bool(pace_realtime)
        if frame_size is not None:
            return self._open_writer(path, fps, frame_size)
        self._pending_recorder = (str(path), float(fps))
        return True

    @property
    def recording(self):
        """Đã ghi được ít nhất 1 frame chưa (dùng để quyết định có chuyển mã bản H.264).

        Phải là "đã ghi frame", không phải "writer đã mở": nhánh `frame_size=None` (live) mở writer
        ở `update()` đầu, nên chỉ cần mở cũng có thể là file rỗng. Và `False` cũng đúng khi mở
        writer ra lỗi ⇒ không chuyển mã file CŨ cùng tên thành công giả (review 09-11).
        """
        return self._writer is not None and self._frames_written > 0

    def close_recorder(self):
        """Đóng recorder nếu đang mở (an toàn khi chưa mở)."""
        if self._writer is not None:
            self._writer.release()
            self._writer = None
        self._pending_recorder = None
        # Xoá mốc thời gian: để lại thì file MỚI mở trong cùng phiên bị coi là "đang nợ frame" của
        # file trước ⇒ bắt đầu bằng hàng chục frame lặp (P2 review 23-11).
        self._rec_t0 = None

    def _open_writer(self, path, fps, frame_size):
        # P1 review 23-11: TRƯỚC ĐÂY `_recorder_fps` chỉ được KHAI BÁO (30.0) mà không bao giờ gán
        # ⇒ pacing luôn dùng 30 fps kể cả khi file mở bằng `--record-fps 15` ⇒ file 15 fps bị nhồi
        # 30 frame/s = DÀI GẤP 2 LẦN thực, im lặng. Nay gán đúng fps của writer.
        self._recorder_fps = float(fps) if fps and fps > 0 else 30.0
        w, h = int(frame_size[0]), int(frame_size[1])
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        if not writer.isOpened():
            writer.release()
            print(f"[visualizer] KHONG ghi duoc video: {path} (codec/thu muc khong hop le)")
            return False
        self._writer = writer
        self._frames_written = 0
        return True

    def _write(self, img):
        """Ghi 1 frame hiển thị, giữ NHỊP THEO ĐỒNG HỒ THỰC (ticket #44).

        Vì sao: đo phiên `demoip_1123-144505` — thời gian suy luận thật **30,76 s** nhưng file chỉ
        **625 frame @30 fps = 20,83 s** ⇒ video *chạy nhanh 1,48×*. Nguyên nhân: ghi 1 frame cho
        mỗi frame hiển thị, mà nhịp hiển thị thật chỉ ~20 fps, còn nhãn fps khai báo là 30. Hệ quả
        là hỏng đúng yêu cầu "quỹ đạo theo thời gian thực" của video nộp bài.

        Cách sửa: mỗi lần ghi, tính số frame mà file PHẢI có tại thời điểm này
        (`(now - t0) * fps`) rồi lặp frame ĐANG hiển thị cho đủ. Frame lặp là frame thật vừa vẽ —
        không bịa nội dung, chỉ giữ đúng thời lượng.
        """
        if self._writer is None and self._pending_recorder is not None:
            path, fps = self._pending_recorder
            self._pending_recorder = None
            self._open_writer(path, fps, (img.shape[1], img.shape[0]))
        if self._writer is None:
            return
        if not self._pace_realtime:      # nguồn file: 1 lần vẽ = 1 frame, đúng fps khai báo
            self._writer.write(img)
            self._frames_written += 1
            return
        now = time.monotonic()
        if self._rec_t0 is None:
            self._rec_t0 = now
        fps = self._recorder_fps if self._recorder_fps > 0 else 30.0
        # +1: frame hiện tại tính là frame thứ `dich` (không phải "đã trễ 1 frame" ngay từ đầu).
        dich = int((now - self._rec_t0) * fps) + 1
        so_lan = dich - self._frames_written
        if so_lan < 0:
            # Nhịp hiển thị NHANH hơn fps khai báo (vd. `--record-fps 15` mà vẽ 30 lần/s) hoặc đồng
            # hồ nhảy lùi. `max(1, ...)` cũ sẽ VẪN ghi 1 frame ⇒ file dài hơn thực, im lặng.
            # Đúng ra: không ghi gì, và rebase để không tích nợ.
            self._rec_t0 = now - ((self._frames_written - 1) / fps)
            return
        if so_lan > _MAX_LAP_FRAMES:
            # Treo/đứng nhịp: ghi phần tối đa rồi REBASE mốc để không tích nợ cho các lần sau.
            self._writer.write(img)
            self._frames_written += 1
            self._rec_t0 = now - ((self._frames_written - 1) / fps)
            return
        for _ in range(max(0, so_lan)):
            self._writer.write(img)
            self._frames_written += 1

    def phat_stats(self):
        """Số của NHỊP PHÁT để ghi vào `summary.json` (ticket #44) — dict rỗng nếu chưa vẽ gì.

        Vì sao cần: bug "video ngắn hơn thực 1,48×" phát hiện được **chỉ** bằng cách mở file mp4
        (ffprobe) vì artifact không có số nào về nhịp phát. Nay chính phiên tự khai:
        `wall_s` (thời gian chạy), `display_fps_mean`, `frames_written`, `video_s`,
        `ti_le_thoi_luong` (= video_s / wall_s; **1,0 là đúng**, 0,68 = video nhanh 1,48×).
        """
        if self._t_ve_dau is None:
            return {}
        wall = max(time.monotonic() - self._t_ve_dau, 1e-9)
        stats = {
            "wall_s": round(wall, 3),
            "display_fps_mean": round(self._so_lan_ve / wall, 2),
            "frames_rendered": self._so_lan_ve,
            "frames_written": self._frames_written,
        }
        if self._frames_written and self._recorder_fps:
            video_s = self._frames_written / self._recorder_fps
            stats["video_s"] = round(video_s, 3)
            stats["ti_le_thoi_luong"] = round(video_s / wall, 3)
        return stats

    # ---------- HUD text ----------

    def _draw_lost_banner(self, img, tu_tim_lai=None):
        """Banner giữa khung khi mất dấu — để người xem biết hệ thống ĐANG mất dấu,
        không phải đang bám đúng (mask rỗng mà im lặng là phản hồi gây hiểu nhầm).

        `tu_tim_lai` = có re-ID hay không (None ⇒ đọc `self.reid_enabled`).
        """
        h, w = img.shape[:2]
        if tu_tim_lai is None:
            tu_tim_lai = bool(getattr(self, "reid_enabled", False))
        # Câu phải KHỚP khả năng thật (ticket #43): không có re-ID thì đừng hứa "tự tìm lại",
        # chỉ nói việc người dùng phải làm.
        text = lost_banner_text(tu_tim_lai, co_font=self._font_path is not None)
        if self._font_path is not None:
            _pil_put_text(img, text, _centered_org(img, text, self._font_path,
                                                    self._font_size + 6),
                          self._font_path, self._font_size + 6, _COLOR_LOST)
        else:
            cv2.putText(img, text, _centered_org_cv(img, text, 0.7), cv2.FONT_HERSHEY_SIMPLEX,
                        0.7, _COLOR_LOST, 2, cv2.LINE_AA)

    def _draw_hud(self, img, score, fps=None):
        """Vẽ HUD 3 dòng: FPS, độ trễ, điểm tin cậy (tiếng Việt qua PIL nếu có font)."""
        for i, text in enumerate(self.hud_lines(score,
                                               self.effective_fps if fps is None else fps,
                                               self.mean_latency_ms)):
            self._put_text(img, text, (8, 20 + 20 * i))

    def hud_lines(self, score, fps, ms):
        """Nội dung 3 dòng HUD — hàm thuần để test không cần pixel.

        Điểm tin cậy (`object_score_logits` của SAM 2) giúp người dùng so sánh các lần
        chọn đối tượng: ô chứa đối tượng thật thường có điểm cao hơn vùng nền.
        """
        if self._font_path is not None:
            return [f"FPS: {fps:.1f}",
                    f"Độ trễ: {ms:.0f} ms/frame",
                    f"Điểm tin cậy: {score:.1f}"]
        return [f"FPS: {fps:.1f}",
                f"Tre: {ms:.0f} ms/frame",
                f"Diem tin cay: {score:.1f}"]

    def _put_text(self, img, text, org):
        """Vẽ 1 dòng text: PIL (đủ tiếng Việt) nếu có font, cv2.putText nếu không."""
        if self._font_path is not None:
            _pil_put_text(img, text, org, self._font_path, self._font_size, _COLOR_TEXT)
        else:
            cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        _COLOR_TEXT, 2, cv2.LINE_AA)


def _pil_put_text(img_bgr, text, org, font_path, size, color_bgr):
    """Vẽ text tiếng Việt bằng PIL lên ndarray BGR tại chỗ (in-place).

    Tối ưu 05-11-2026: glyph được render MỘT lần cho mỗi (text, font, cỡ, màu) vào canvas nhỏ
    (lru_cache) rồi alpha-blend vào ĐÚNG vùng chữ. Cách cũ chuyển CẢ khung (640x480) sang PIL
    rồi chuyển lại cho MỖI dòng chữ — đo được 2,4 ms/dòng, 16,5 ms cho một lần render đủ
    HUD + banner; chế độ mượt vẽ 30 FPS nên riêng phần chữ đã đốt ~50% một lõi CPU.
    """
    try:
        from PIL import ImageFont  # noqa: F401 — chỉ để phát hiện thiếu PIL
    except ImportError:  # không có PIL — hạ xuống cv2.putText ASCII
        cv2.putText(img_bgr, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    color_bgr, 2, cv2.LINE_AA)
        return
    glyph = _glyph_bgr(text, font_path, int(size), tuple(color_bgr))
    if glyph is None:  # font lỗi → giữ hành vi cũ: không vẽ gì
        return
    patch, alpha, left, top = glyph
    h, w = patch.shape[:2]
    x0, y0 = int(org[0]) + left, int(org[1]) + top
    # Cắt phần chữ nằm ngoài khung (HUD sát mép phải/dưới)
    sx0, sy0 = max(0, -x0), max(0, -y0)
    ex, ey = min(w, img_bgr.shape[1] - x0), min(h, img_bgr.shape[0] - y0)
    if ex <= sx0 or ey <= sy0:
        return
    dst = img_bgr[y0 + sy0:y0 + ey, x0 + sx0:x0 + ex]
    src = patch[sy0:ey, sx0:ex]
    a = alpha[sy0:ey, sx0:ex, None]
    dst[:] = (src * a + dst * (1.0 - a)).astype(np.uint8)


@lru_cache(maxsize=256)
def _glyph_bgr(text, font_path, size, color_bgr):
    """Render 1 dòng chữ thành (patch BGR, alpha 0..1, offset_left, offset_top) đã cache.

    Trả None nếu không render được (thiếu font) — hàm gọi fallback im lặng.
    Patch có kích thước đúng bằng hộp mực của chữ (`font.getbbox`), nên chi phí ~vùng chữ
    thay vì cả khung hình.
    """
    try:
        from PIL import Image, ImageDraw, ImageFont
        font = ImageFont.truetype(font_path, size)
        left, top, right, bottom = font.getbbox(text)
        w, h = max(1, right - left), max(1, bottom - top)
        canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        # color_bgr truyền vào là BGR, PIL cần RGB
        ImageDraw.Draw(canvas).text((-left, -top), text, font=font,
                                    fill=(color_bgr[2], color_bgr[1], color_bgr[0], 255))
        arr = np.array(canvas)
        patch = np.ascontiguousarray(arr[:, :, [2, 1, 0]])       # RGB → BGR
        alpha = arr[:, :, 3].astype(np.float32) / 255.0
        return patch, alpha, left, top
    except Exception:  # font không đọc được / PIL lỗi → không vẽ, không crash pipeline
        return None

def _centered_org(img, text, font_path, size):
    """Toạ độ để text căn giữa ngang + giữa dọc khung (đo bằng font TTF thật)."""
    from PIL import ImageFont

    font = ImageFont.truetype(font_path, size)
    left, top, right, bottom = font.getbbox(text)
    w_text = right - left
    h_text = bottom - top
    h, w = img.shape[:2]
    return ((w - w_text) // 2 - left, (h - h_text) // 2 - top)


def _centered_org_cv(img, text, scale):
    """Như trên nhưng đo bằng cv2.getTextSize (khi máy không có font TTF)."""
    (w_text, h_text), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
    h, w = img.shape[:2]
    return ((w - w_text) // 2, (h + h_text) // 2)
