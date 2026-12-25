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
import math
import os
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import cv2
import numpy as np

from src import hud_style

# ---------- cấu hình vẽ (đổi qua tham số __init__, config YAML đầy đủ là ticket 08) ----------

# 11-12: bảng màu chuyển sang `src/hud_style.py` để ĐƯỜNG CLI (`./run demoip`) và ĐƯỜNG WEB
# (`live_tracking._annotate`) vẽ cùng một giao diện. Các tên cũ giữ lại làm bí danh — chúng đã được
# test và log trích dẫn nhiều lần, đổi tên hàng loạt chỉ tạo diff rỗng.
# (giữ tên cũ): vùng phân đoạn (11-12; trước là cam 0,140,255)
_COLOR_MASK = hud_style.MAU_MASK
_COLOR_BOX = hud_style.MAU_BOX        # xanh lá: ô đang bám bình thường (11-12; trước là đỏ)
_COLOR_TEXT = hud_style.MAU_CHU
_COLOR_LOST = hud_style.MAU_CANH_BAO  # đỏ — banner/chip mất dấu
# "nghi đổi đối tượng" / "chưa xác minh" / "trùng khuôn mặt": ĐỎ = "có chuyện, đừng tin ô này".
# Trước 03-12 là vàng; từ 11-12 ô bình thường là XANH nên đỏ vẫn là màu "khác thường" duy nhất.
_COLOR_NGHI = hud_style.MAU_CANH_BAO
_COLOR_XAC_NHAN = hud_style.MAU_XAC_NHAN   # hổ phách: cần người quyết (chưa xác minh)
_MASK_ALPHA = hud_style.ALPHA_MASK
_LINE_THICKNESS = 2
# Dải HUD phía trên chiếm tới ~y=110 ở khung 480p: nhãn dán trên ĐỈNH ô (`y1 - 6`) rơi vào dải này
# khi vật ở nửa trên khung ⇒ **chữ đè chữ** (đo 25-11, phiên `demoip_1125-100334` t≈37,8 s).
# 11-12: hằng số `_HUD_DAY = 130` đã XOÁ — layout mới canh bằng `_day_thanh_tren()` (tự đúng khi
# `--hud-scale` đổi cỡ chữ) và không còn ai đọc hằng số đó (review độc lập P3-3).
_LATENCY_WINDOW = 30             # cửa sổ trượt để tính FPS/độ trễ trên HUD
# Lề của thanh HUD (px trong KHUNG GỐC — `--hud-scale` chỉ đổi cỡ chữ, không đổi lề).
_LE_HUD = 10
# Lề dưới của chip trạng thái (thanh dưới).
_LE_DUOI = 18


def _safe_warning(message):
    """Cảnh báo đầu ra phụ không được làm lỗi render nếu stdout/stderr đã đóng."""
    try:
        print(message)
    except OSError:
        return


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

    ⚠ Từ 11-12 `render()`/`_annotate` KHÔNG dùng hàm này nữa mà dùng
    `hud_style.ve_o_net_dut_tron` (bo góc, cùng bảng màu). Hàm này giữ lại vì (a) API đã có test
    (`TestBienOVeONetDut`) và caller ngoài có thể gọi, (b) nó là bản GÓC có hợp đồng chịu bbox hỏng.
    Đừng sửa một nửa: nếu cần đổi kiểu nét đứt thì sửa `hud_style` (đường đang vẽ) và ghi rõ ở đây.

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
                 show_trajectory=False, trajectory_seconds=None, show_thanh=False,
                 cham_mat_dau=True):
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
        show_thanh    : vẽ **thanh thông số phía trên** (FPS/Độ trễ/Điểm mô hình/VOS/Mask). Mặc định
            **TẮT** từ 11-12 theo yêu cầu người dùng (*"bỏ thanh trên đi, số chạy lag quá"*): đo
            riêng phần thanh = **6,14 ms/frame = 89 %** thời gian vẽ HUD (font 24) vì
            `_do_rong_chu` nạp font từ đĩa 40 lần/frame. Số vẫn vào CSV/`status.json` — chỉ HUD
            CLI không vẽ nữa. Bật lại bằng `show_thanh=True`.
        cham_mat_dau : vẽ **chấm đỏ ở góc trên-trái** khi mất dấu (mặc định BẬT, 12-12). Thay cho
            toàn bộ chip/banner chữ đã bị bỏ theo yêu cầu người dùng. Tắt bằng `cham_mat_dau=False`
            nếu cần ảnh sạch tuyệt đối (dựng hình cho báo cáo).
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
        self._pha_nhip = 0.0          # vị trí chấm "nhịp bám" trên NÉT ô (12-12: 4 góc chữ L)
        self._font_path = font_path or find_vietnamese_font()
        self._font_size = int(font_size)
        # TƯƠNG THÍCH: giữ thuộc tính để caller/test cũ không vỡ, nhưng KHÔNG nhánh vẽ nào đọc nó
        # nữa (03-12 đã bỏ hẳn đường quỹ đạo khỏi HUD).
        self.show_trajectory = bool(show_trajectory)
        self.selection_box = None
        # 11-12: THANH THÔNG SỐ mặc định TẮT (đo: 6,14/6,91 ms mỗi frame, 89 % chi phí vẽ HUD).
        self.show_thanh = bool(show_thanh)
        # 12-12 (yêu cầu người dùng): mất dấu chỉ báo bằng MỘT CHẤM ĐỎ ở góc trên-trái, không chữ.
        self.cham_mat_dau = bool(cham_mat_dau)
        # Ngưỡng nhận lại (do run_live set) — chỉ để HUD hiện "khop X / can Y" cho minh bach.
        self.reid_threshold = None
        self._writer = None      # cv2.VideoWriter của video HUD
        self._raw_writer = None   # cv2.VideoWriter của nguồn sạch, trước khi vẽ HUD
        self._frames_written = 0 # số frame ĐÃ ghi thật (để `recording` không nói dối khi 0 frame)
        self._raw_frames_written = 0
        self._pending_recorder = None  # (path, fps) chờ frame đầu để biết kích thước
        self._pending_raw_recorder = None
        self._recorder_fps = 30.0    # fps khai báo của file đang ghi
        self._rec_t0 = None          # mốc thời gian của frame ĐẦU trong file (pacing, #44)
        self._pace_realtime = False  # giữ nhịp thời gian thực (chỉ nguồn LIVE)
        self._encoder = None
        self._jobs = deque()
        self.record_dropped = 0
        self._record_error = None
        self._t_ve_dau = None        # mốc frame ĐẦU ĐƯỢC VẼ (đo nhịp phát, ticket #44)
        self._last_render_at = None
        self._active_seconds = 0.0
        self._paused_seconds = 0.0
        self._pause_at = None
        self._intervals = 0
        self._so_lan_ve = 0          # số lần gọi render() (frame hiển thị)
        self.lost_frames = 0     # tổng số frame mask rỗng (độ ổn định bám bắt)
        self.consecutive_lost = 0  # số frame mất dấu liền tiếp (hiện tại)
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
        # `elapsed` phải HỮU HẠN, không chỉ `> 0`: `inf > 0` là True, và `inf / 1200 % 1.0 = nan` ⇒
        # `_pha_nhip` thành NaN **VĨNH VIỄN** (`nan % 1` vẫn nan) ⇒ mọi frame sau đó đều ném ở
        # `ve_nhip_bam` và phiên chết giữa buổi demo. Nguồn `elapsed` là đồng hồ đo engine nên
        # một phép chia hỏng / giá trị sentinel lạ là chuyện có thật với nguồn live.
        if elapsed > 0 and math.isfinite(elapsed):
            self._latencies.append(elapsed)
            # Nhịp chạy 1 vòng / ~1,2 s: đủ chậm để mắt thấy chuyển động, đủ nhanh để không ai
            # tưởng ảnh đứng. Đặt ở `consume` (mỗi bước VOS) chứ không ở `render` (mỗi frame hiển
            # thị) — nếu đặt ở render thì chấm chạy ~3× nhanh hơn nhịp cập nhật thật.
            self._pha_nhip = (self._pha_nhip + elapsed / 1200.0) % 1.0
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
            # 11-12 (review P2-4): cùng trạng thái thì cùng màu — "chưa xác minh" là HỔ PHÁCH
            # (`_COLOR_XAC_NHAN`, như ô nét đứt bên dưới), không phải ĐỎ. Đỏ chỉ dành cho
            # "có chuyện" (nghi/mất dấu) — bảng màu mới ở `hud_style`. Trước đó một frame mang
            # hai màu cho một trạng thái, người xem đọc "viền đỏ" thành cảnh báo nặng hơn ô.
            cv2.drawContours(img, contours, -1, _COLOR_XAC_NHAN, 1)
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
               chua_xac_minh=False, bam_mat=False, motion_confirmed=False, panel_warning=False):
        """Vẽ mask + ô bao + quỹ đạo + HUD lên bản sao frame (KHÔNG đổi trạng thái tích luỹ).

        `bam_mat`: vùng đang bám là KHUÔN MẶT (cổng `src/face_guard.CongMat`, 28-11) ⇒ KHÔNG vẽ
        mask/ô/quỹ đạo, chỉ nói lý do. Khác `switch_warning` ở chỗ nó KHÔNG latch: mặt ra khỏi
        vùng bám là bước sau vẽ lại bình thường, không cần bấm phím.
        """
        img = frame.copy()
        now_render = time.monotonic()
        if self._t_ve_dau is None:
            self._t_ve_dau = now_render
        if self._pause_at is not None:
            self._paused_seconds += max(0., now_render-self._pause_at)
            self._pause_at = None
        if self._last_render_at is not None:
            self._active_seconds += max(0., now_render-self._last_render_at)
            self._intervals += 1
        self._last_render_at = now_render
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
        # Chỉ dùng bằng chứng độc lập trên ảnh hiện tại. Không đặt lại bộ
        # đếm SAM2 để tránh hiện ô cũ ở lần vẽ sau.
        motion_confirmed = (motion_confirmed and not switch_warning and not bam_mat
                            and not chua_xac_minh and result.mask is not None
                            and result.mask.shape == frame.shape[:2] and result.mask.any())
        dang_mat_dau = ((self.consecutive_lost >= _BAM_NO_EVIDENCE_FRAMES and not motion_confirmed)
                        or switch_warning)
        # "NGHI ĐỔI ĐỐI TƯỢNG" KHÁC "mất dấu": mất dấu thì không có gì để vẽ, còn nghi thì VẪN có ô
        # (chỉ là ô đáng ngờ) ⇒ vẽ NÉT ĐỨT thay vì ẩn sạch (ticket #45, xem `ve_o_net_dut`).
        # Khi SAM2 mất dấu, chỉ cho phép nét đứt có bằng chứng bàn phím độc lập.
        panel_warning = (panel_warning and not bam_mat and not reid_vetoed
                         and result.mask is not None and result.mask.shape == frame.shape[:2]
                         and result.mask.any())
        dang_nghi = bool(switch_warning) and (
            self.consecutive_lost < _BAM_NO_EVIDENCE_FRAMES or panel_warning)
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
        self.dang_nghi = dang_nghi
        self.dang_an = dang_an
        self.dang_chua_xac_minh = dang_chua_xac_minh
        self.o_da_ve = False

        # 1) tô mask bán trong suốt — LUÔN kiểm cỡ: nguồn live có thể trả mask của khung khác
        #    (đổi độ phân giải giữa phiên). Bản cũ để `tint[mask]` ném IndexError ⇒ giết cả phiên.
        mask = result.mask
        if mask is not None and getattr(mask, "shape", None) != img.shape[:2]:
            mask = None
        if not dang_an and not dang_nghi and mask is not None and mask.any():
            if dang_chua_xac_minh:
                self._ve_vien_mask(img, mask)
            else:
                tint = img.copy()
                tint[mask] = _COLOR_MASK
                img = cv2.addWeighted(img, 1.0 - _MASK_ALPHA, tint, _MASK_ALPHA, 0)

        # 2) ô bao — CHỈ khi còn bằng chứng (xem mục 0); đang NGHI thì nét đứt để không ai đọc
        #    nhầm đây là kết quả đã kiểm.
        x1, y1, x2, y2 = [int(v) for v in result.bbox]
        # 12-12 (yêu cầu người dùng): *"bỏ các banner"* ⇒ KHÔNG dán nhãn chữ nào lên ô nữa, kể cả
        # "CHƯA XÁC MINH". Trạng thái vẫn đọc được bằng HÌNH: ô nét đứt hổ phách (chưa xác minh),
        # ô nét đứt đỏ (nghi đổi đối tượng), không ô + chấm đỏ góc trên-trái (mất dấu).
        if not dang_an and not dang_nghi and dang_chua_xac_minh and x2 > x1 and y2 > y1:
            hud_style.ve_o_net_dut_tron(img, x1, y1, x2, y2, mau=_COLOR_XAC_NHAN)
            self.o_da_ve = True
        elif not dang_an and not dang_nghi and x2 > x1 and y2 > y1:
            # Giữ bốn góc khi bút xoay hoặc cạnh ngắn thay đổi vài pixel.
            hud_style.ve_o_bon_goc(img, x1, y1, x2, y2, mau=_COLOR_BOX)
            self.o_da_ve = True
            # 11-12 tối: VẠCH NHỊP chạy trên nét ô — thay cho FPS/độ trễ đã bỏ. Nó nói "hệ đang
            # cập nhật" bằng hình, nên người xem phân biệt được *ống kính đứng* với *hệ treo*.
            # `pha` tính theo SỐ BƯỚC VOS (không theo frame hiển thị) — xem `ve_nhip_bam`.
            # 12-12: ô đổi sang 4 GÓC nên chấm phải chạy trong 4 đoạn góc (`bon_goc=True` mặc định)
            # — nếu không nó bay lơ lửng giữa cạnh trống (đã đo bằng ảnh: 15/40 pha).
            # Khi Motion đã xác nhận, giữ bốn góc xanh tĩnh. Chấm chạy làm
            # góc sáng lên rồi tắt theo nhịp SAM2, nhất là trên bút hẹp.
            if not motion_confirmed:
                hud_style.ve_nhip_bam(img, x1, y1, x2, y2, self._pha_nhip)
            # 11-12 (tối, yêu cầu người dùng nguyên văn): *"focus đối tượng là box thôi, bỏ text
            # đối tượng ... gì đi"* ⇒ KHÔNG vẽ chip tên/điểm trên đỉnh ô nữa. Chip đó khiến ô trông
            # như một widget trang trí và đè lên vật khi vật ở nửa trên khung; bản thân ô xanh đã
            # nói "đây là thứ đang được bám". Điểm mô hình vẫn vào CSV + `status.json`.
        elif dang_nghi and not dang_bam_mat and x2 > x1 and y2 > y1:
            # 27-11: KHÔNG dán nhãn lên ô nữa — chữ "NGHI" đã bỏ khỏi HUD (xem mục 4).
            # 28-11: cổng MẶT có thể NHẢY latch (`dang_nghi`) trong khi mask vẫn còn ⇒ thiếu
            # `not dang_bam_mat` thì ô nét đứt vẫn vẽ TRÊN MẶT, phá hợp đồng "bam_mat ⇒ không vẽ ô"
            # (review độc lập 28-11).
            hud_style.ve_o_net_dut_tron(img, x1, y1, x2, y2, mau=_COLOR_NGHI)
            self.o_da_ve = True

        # 3) QUỸ ĐẠO: ĐÃ BỎ HẲN việc vẽ lên HUD (03-12). Không còn nhánh nào vẽ polyline/marker;
        #    `show_trajectory` chỉ còn là tham số TƯƠNG THÍCH (True cũng không vẽ gì).
        #    Điểm vẫn được THU vào `_trajectory` vì `scripts/make_trajectory_media.py` dựng ảnh quỹ
        #    đạo offline cho báo cáo (yêu cầu 5 của đề cương) — bỏ phần thu là bỏ luôn khả năng đó.
        #    Muốn vẽ lại trên HUD phải viết code mới, kèm đo độ giật trước/sau.

        # 4) HUD: thanh thông số trên + CHIP trạng thái dưới (11-12). Thứ tự vẽ quan trọng: chip
        #    trạng thái vẽ SAU cùng để nó luôn đọc được, kể cả khi vật đi vào đáy khung.
        fps = self.effective_fps if display_fps is None else display_fps
        # 11-12 tối: góc ngắm và ô cùng nói "vùng quan tâm ở ĐÂY" ⇒ chỉ vẽ góc ngắm khi KHÔNG có ô
        # (đang mất dấu / cổng MẶT ẩn). Có cả hai thì chúng chồng nhau ở 4 góc khung và mắt phải
        # chọn giữa hai khung — nhiễu thị giác không mang thông tin mới.
        if dang_an or dang_nghi or dang_chua_xac_minh:
            hud_style.ve_goc_ngam(img)
        # 11-12 (review P2-2): hai ô "VOS"/"LK" từng đọc `getattr(self, "vos_fps"/"lk_pct")` mà
        # KHÔNG chỗ nào trong repo gán hai thuộc tính đó (`grep '\.vos_fps\s*='` chỉ ra
        # `_stats.vos_fps` của đường WEB) ⇒ hai ô **không bao giờ hiện** = đúng lớp "cờ chết"
        # AGENTS §6 đã ghi 2 lần. Nay tính từ CHÍNH kết quả của bước này.
        #
        # ⚠ `TrackingResult` KHÔNG có trường `vos_ms` (chỉ có `elapsed_ms` = phần model THUẦN, và
        # `pre_ms` = tiền xử lý, mặc định `None` = chưa đo). Dựng nhịp VOS từ `elapsed_ms` là thứ
        # DUY NHẤT có nguồn thật trên cả hai đường; đừng cộng thêm `pre_ms` vì nó không luôn có
        # (thiếu thì ra 0 và ô sẽ già đi một cách im lặng). Không có số ⇒ bỏ ô, KHÔNG in "0.0"
        # (bẫy 0/None).
        _vos_ms = float(getattr(result, "elapsed_ms", 0.0) or 0.0)
        cam_bay = 1000.0 / _vos_ms if _vos_ms > 0 else None
        # 11-12 (tối, yêu cầu người dùng): *"bỏ thanh trên đi, số chạy lag quá"* ⇒ KHÔNG vẽ thanh
        # thông số mỗi frame nữa.
        #
        # Đo được TRƯỚC khi bỏ (font 24, khung 640×480, `render` đầy đủ):
        #     render đầy đủ 6,91 ms · **riêng thanh 6,14 ms = 89 %** thời gian vẽ HUD
        # Gốc của chi phí: `_do_rong_chu` nạp `ImageFont.truetype` **mỗi lần gọi** (0,52 ms) và
        # thanh gọi nó **40 lần/frame** (vòng thu cỡ chữ + từng ô) ⇒ ~21 ms nếu không cache glyph.
        # `_glyph_bgr` đã có `lru_cache` nhưng phần ĐO chữ thì chưa ⇒ đã thêm cache riêng ở
        # `_do_rong_chu`. Dù vậy, bỏ thanh là cách chắc chắn nhất để hết "số chạy lag".
        #
        # Số liệu KHÔNG mất: `fps`/`cam_bay`/`tuoi_mask_ms` vẫn đi vào CSV + `status.json` + HUD
        # của đường web. Muốn xem lại trên CLI thì `show_thanh=True` (mặc định TẮT).
        if self.show_thanh:
            self._ve_thanh_tren(img, result.score, fps,
                                cam_bay=cam_bay,
                                tuoi_mask_ms=overlay_age_ms)
        # 12-12 (yêu cầu người dùng nguyên văn): *"bỏ các banner như mất dấu ... Khi mất dấu, có
        # chấm đỏ phía trên bên trái thôi"* ⇒ BỎ HẲN mọi chip/banner chữ khỏi HUD (chip trạng thái
        # ở đáy, banner "MẤT DẤU", chip "NGHI ĐỔI ĐỐI TƯỢNG", chip "CHƯA XÁC MINH", chip "ĐANG TÌM
        # LẠI", chip "vùng bám là KHUÔN MẶT"). Thay bằng MỘT dấu hiệu duy nhất, không chữ:
        # **chấm đỏ ở góc trên-trái** khi mất dấu.
        #
        # Vì sao chấm chứ không phải im lặng: mask rỗng mà màn hình không có dấu hiệu nào là phản
        # hồi gây hiểu nhầm (người xem tưởng hệ hỏng). Chấm nhỏ ở góc không che vật và không chạy
        # theo ô, nên nó không bao giờ đè lên thứ đang được bám.
        #
        # Bốn trạng thái phân biệt được bằng HÌNH, không cần chữ:
        #   - đang bám           : ô xanh 4 góc + mask (không chấm)
        #   - mất dấu            : **CHẤM ĐỎ góc trên-trái** ← dấu hiệu DUY NHẤT của "mất dấu"
        #   - nghi đổi đối tượng : ô nét đứt ĐỎ (không chấm) — còn ô nghĩa là còn thứ để nghi
        #   - chưa xác minh      : ô nét đứt HỔ PHÁCH (không chấm)
        #   - vùng bám là MẶT    : không mask, không ô (chấm cũng không — chấm dành riêng cho mất dấu)
        #
        # ⚠ Chấm phải DÀNH RIÊNG cho "mất dấu". Bản nháp đầu vẽ chấm cho cả 4 trạng thái không-bám,
        # đo bằng ảnh 4 trạng thái: "nghi" và "chưa xác minh" cũng có chấm ⇒ chấm mất nghĩa (không
        # còn phân biệt được "không thấy vật" với "thấy nhưng chưa chắc"), và bạn yêu cầu đúng câu
        # "khi mất dấu, có chấm đỏ". Hai trạng thái kia đã có ô nét đứt làm dấu hiệu rồi.
        #
        # "Mất dấu" ở đây = KHÔNG có gì để vẽ (không bám đúng, không nghi, không chưa-xác-minh) mà
        # cũng không có mask. Không cần `reid_state == "reacquiring"` riêng: lúc đang tìm lại thì
        # `consecutive_lost > 0` đã đúng.
        # Số liệu (FPS/độ trễ/tuổi mask/trạng thái re-ID) KHÔNG mất: vẫn vào CSV + `status.json` +
        # panel web. Muốn xem lại trên CLI thì `show_thanh=True`.
        # Ba trạng thái ĐÃ có dấu hiệu riêng thì không chấm: đang bám (ô xanh), "nghi" mà CÒN ô
        # (nét đứt đỏ), "chưa xác minh" (nét đứt hổ phách). Còn lại — kể cả "nghi" nhưng đã mất
        # dấu thật (`dang_nghi` đòi `lost < 2`) — thì chấm.
        da_co_dau_hieu = (motion_confirmed or dang_bam_mat or dang_chua_xac_minh
                          or (dang_nghi and self.consecutive_lost < _BAM_NO_EVIDENCE_FRAMES))
        if self.cham_mat_dau and not da_co_dau_hieu and self.consecutive_lost > 0:
            self._ve_cham_mat_dau(img)

        # 5) Ghi cả nguồn sạch (nếu bật) lẫn HUD. `frame` chưa bị sửa; `img` đã có overlay.
        # Khung đầu của video upload hiển thị đúng ô người dùng kéo, giữ nguyên số frame.
        if self.selection_box is not None:
            x1, y1, x2, y2 = self.selection_box
            img = frame.copy()
            cv2.rectangle(img, (x1, y1), (x2 - 1, y2 - 1), (30, 35, 245),
                          max(2, round(min(img.shape[:2]) / 180)))
            self.selection_box = None
        if self._encoder is None:
            self._write(img, raw_frame=frame)
        else:
            self._enqueue_record(img, frame)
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
        # Chỉ cộng khoảng cách giữa hai lần vẽ trong cùng một phiên bám.
        if self._last_render_at is not None:
            self._pause_at = self._last_render_at
        self._last_render_at = None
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
    def raw_recording(self):
        """Video nguồn sạch đã mở được và ghi ít nhất một frame chưa."""
        return self._raw_writer is not None and self._raw_frames_written > 0

    @property
    def recording(self):
        """Đã ghi được ít nhất 1 frame chưa (dùng để quyết định có chuyển mã bản H.264).

        Phải là "đã ghi frame", không phải "writer đã mở": nhánh `frame_size=None` (live) mở writer
        ở `update()` đầu, nên chỉ cần mở cũng có thể là file rỗng. Và `False` cũng đúng khi mở
        writer ra lỗi ⇒ không chuyển mã file CŨ cùng tên thành công giả (review 09-11).
        """
        return self._writer is not None and self._frames_written > 0

    def open_raw_recorder(self, path, fps=30.0, frame_size=None):
        """Ghi riêng frame nguồn trước HUD; lỗi sidecar không làm hỏng recorder HUD."""
        try:
            self.close_raw_recorder()
        except Exception as exc:  # noqa: BLE001 — sidecar là đầu ra phụ.
            _safe_warning(f"[cảnh báo] không đóng được video nguồn sạch cũ: {exc}")
        if frame_size is not None:
            return self._open_raw_writer(path, fps, frame_size)
        self._pending_raw_recorder = (str(path), float(fps))
        return True

    def close_raw_recorder(self):
        """Đóng recorder nguồn sạch nếu đang mở."""
        self.finish_live_recording()
        writer = self._raw_writer
        self._raw_writer = None
        self._pending_raw_recorder = None
        if writer is not None:
            writer.release()

    def close_recorder(self):
        """Đóng cả video HUD và nguồn sạch; luôn thử đóng cả hai nếu một lần release lỗi."""
        self.finish_live_recording()
        hud_writer, raw_writer = self._writer, self._raw_writer
        self._writer = None
        self._raw_writer = None
        self._pending_recorder = None
        self._pending_raw_recorder = None
        # Xoá mốc thời gian: để lại thì file MỚI mở trong cùng phiên bị coi là "đang nợ frame" của
        # file trước ⇒ bắt đầu bằng hàng chục frame lặp (P2 review 23-11).
        self._rec_t0 = None
        loi, self._record_error = self._record_error, None
        for writer in (hud_writer, raw_writer):
            if writer is None:
                continue
            try:
                writer.release()
            except Exception as exc:  # noqa: BLE001 — phải thử đóng writer còn lại trước khi báo lỗi.
                if loi is None:
                    loi = exc
        if loi is not None:
            raise loi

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

    def _open_raw_writer(self, path, fps, frame_size):
        w, h = int(frame_size[0]), int(frame_size[1])
        writer = None
        try:
            writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
            if not writer.isOpened():
                writer.release()
                _safe_warning(f"[cảnh báo] không ghi được video nguồn sạch: {path}")
                return False
        except Exception as exc:  # noqa: BLE001 — không để đầu ra phụ làm dừng pipeline.
            if writer is not None:
                try:
                    writer.release()
                except Exception as cleanup_exc:  # noqa: BLE001 — báo lỗi cleanup riêng, giữ lỗi mở.
                    _safe_warning(f"[cảnh báo] lỗi thu hồi video nguồn sạch {path}: {cleanup_exc}")
            _safe_warning(f"[cảnh báo] không mở được video nguồn sạch {path}: {exc}")
            return False
        self._raw_writer = writer
        self._raw_frames_written = 0
        return True

    def _write_raw_frame(self, frame):
        """Ghi sidecar; nếu lỗi thì tắt riêng sidecar, không làm dừng video HUD/live."""
        if self._raw_writer is None:
            return
        writer = self._raw_writer
        try:
            writer.write(frame)
            self._raw_frames_written += 1
        except Exception as exc:  # noqa: BLE001 — video nguồn sạch là đầu ra phụ.
            self._raw_writer = None
            self._pending_raw_recorder = None
            try:
                writer.release()
            except Exception as cleanup_exc:  # noqa: BLE001 — báo lỗi cleanup, không che lỗi ghi.
                _safe_warning(f"[cảnh báo] lỗi thu hồi video nguồn sạch: {cleanup_exc}")
            _safe_warning(f"[cảnh báo] lỗi ghi video nguồn sạch; tiếp tục HUD/live: {exc}")

    def start_live_recording(self):
        """Một luồng ghi cả hai tệp theo thứ tự khi chạy camera."""
        if self._pace_realtime and self._encoder is None:
            self.record_dropped = 0
            self._encoder = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ghi-video")

    def _enqueue_record(self, img, raw):
        while self._jobs and self._jobs[0].done():
            self._collect_record(self._jobs.popleft())
        if self._record_error is not None:
            return
        # Không để đĩa chậm chặn cửa sổ hoặc làm tăng bộ nhớ vô hạn.
        if len(self._jobs) >= 8:
            self.record_dropped += 1
            return
        now = time.monotonic() - self._paused_seconds
        self._jobs.append(self._encoder.submit(self._write, img.copy(), raw.copy(), now))

    def _collect_record(self, job):
        try:
            job.result()
        except Exception as exc:
            if self._record_error is None:
                self._record_error = exc
                _safe_warning(f"[ghi] dừng nhận ảnh mới vì lỗi ghi video: {exc}")

    def finish_live_recording(self):
        if self._encoder is None:
            return
        encoder, self._encoder = self._encoder, None
        encoder.shutdown(wait=True)
        jobs, self._jobs = self._jobs, deque()
        for job in jobs:
            self._collect_record(job)
        if self.record_dropped:
            _safe_warning(f"[ghi] bỏ {self.record_dropped} cặp ảnh vì hàng đợi đầy")

    def _write(self, img, raw_frame=None, captured_at=None):
        """Ghi HUD và nguồn sạch theo cùng nhịp đồng hồ thực (ticket #44).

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
        if self._raw_writer is None and self._pending_raw_recorder is not None:
            path, fps = self._pending_raw_recorder
            self._pending_raw_recorder = None
            self._open_raw_writer(path, fps, (img.shape[1], img.shape[0]))
        if self._writer is None and self._raw_writer is None:
            return
        raw = img if raw_frame is None else raw_frame
        if not self._pace_realtime:      # nguồn file: 1 lần vẽ = 1 frame, đúng fps khai báo
            if self._writer is not None:
                self._writer.write(img)
                self._frames_written += 1
            self._write_raw_frame(raw)
            return
        now = time.monotonic() - self._paused_seconds if captured_at is None else captured_at
        if self._rec_t0 is None:
            self._rec_t0 = now
        fps = self._recorder_fps if self._recorder_fps > 0 else 30.0
        frames_written = (self._frames_written if self._writer is not None
                          else self._raw_frames_written)
        # +1: frame hiện tại tính là frame thứ `dich` (không phải "đã trễ 1 frame" ngay từ đầu).
        dich = int((now - self._rec_t0) * fps) + 1
        so_lan = dich - frames_written
        if so_lan < 0:
            # Nhịp hiển thị NHANH hơn fps khai báo (vd. `--record-fps 15` mà vẽ 30 lần/s) hoặc đồng
            # hồ nhảy lùi. `max(1, ...)` cũ sẽ VẪN ghi 1 frame ⇒ file dài hơn thực, im lặng.
            # Đúng ra: không ghi gì, và rebase để không tích nợ.
            self._rec_t0 = now - ((frames_written - 1) / fps)
            return
        if so_lan > _MAX_LAP_FRAMES:
            # Treo/đứng nhịp: ghi phần tối đa rồi REBASE mốc để không tích nợ cho các lần sau.
            if self._writer is not None:
                self._writer.write(img)
                self._frames_written += 1
            self._write_raw_frame(raw)
            frames_written = (self._frames_written if self._writer is not None
                              else self._raw_frames_written)
            self._rec_t0 = now - ((frames_written - 1) / fps)
            return
        for _ in range(max(0, so_lan)):
            if self._writer is not None:
                self._writer.write(img)
                self._frames_written += 1
            self._write_raw_frame(raw)

    def phat_stats(self):
        """Số của NHỊP PHÁT để ghi vào `summary.json` (ticket #44) — dict rỗng nếu chưa vẽ gì.

        Vì sao cần: bug "video ngắn hơn thực 1,48×" phát hiện được **chỉ** bằng cách mở file mp4
        (ffprobe) vì artifact không có số nào về nhịp phát. Nay chính phiên tự khai:
        `wall_s` (thời gian chạy), `display_fps_mean`, `frames_written`, `video_s`,
        `ti_le_thoi_luong` (= video_s / wall_s; **1,0 là đúng**, 0,68 = video nhanh 1,48×).
        """
        if self._t_ve_dau is None:
            return {}
        wall = self._active_seconds
        stats = {
            "wall_s": round(wall, 3),
            "display_fps_mean": round(self._intervals / wall, 2) if wall else 0.0,
            "frames_rendered": self._so_lan_ve,
            "frames_written": self._frames_written,
        }
        if self._frames_written and self._recorder_fps:
            video_s = self._frames_written / self._recorder_fps
            stats["video_s"] = round(video_s, 3)
            if wall:
                stats["ti_le_thoi_luong"] = round(video_s / wall, 3)
        return stats

    # ---------- HUD text ----------

    def thanh_tren(self, score, fps, ms, cam_bay=None, ti_le_cham=None, tuoi_mask_ms=None):
        """DANH SÁCH Ô của thanh thông số phía trên — hàm THUẦN (test không cần pixel).

        Trả `[(nhan, gia_tri, dinh_kem), ...]`, `dinh_kem` là cờ phụ của ô (xem `_o_thanh_tren`).
        Tách khỏi phần vẽ vì nội dung là thứ phải đúng (tên đại lượng, có bịa số hay không), còn vị
trí
        pixel là thứ phải đẹp — hai thứ sửa ở hai nhịp khác nhau.

        `cam_bay` / `ti_le_cham`: số VOS (lần/giây) và tỉ lệ LK của **đường web** (`live_tracking`);
        đường CLI nay cũng truyền `cam_bay` tính từ `result.vos_ms` (11-12). `None` ⇒ **bỏ ô đó**,
        KHÔNG in "—" cho có ("—" đọc thành "0" với người xem).
        """
        # "—" khi CHƯA ĐO ĐƯỢC: in "0.0 FPS / 0 ms" là bịa một phép đo (bẫy 0/None, AGENTS §6).
        # FPS/độ trễ lấy từ cửa sổ trượt 30 mẫu ⇒ frame đầu tiên luôn chưa có số.
        o = [("FPS", f"{float(fps):.1f}" if float(fps) > 0 else "—", None),
             ("Độ trễ", f"{float(ms):.0f} ms" if float(ms) > 0 else "—", None),
             ("Điểm mô hình", f"{float(score):.2f}", None)]
        if cam_bay is not None and float(cam_bay) > 0:
            o.append(("VOS", f"{float(cam_bay):.1f} /s", None))
        if ti_le_cham is not None and float(ti_le_cham) > 0:
            o.append(("LK", f"{float(ti_le_cham):.0f}%", None))
        if tuoi_mask_ms is not None:
            o.append(("Mask", f"{float(tuoi_mask_ms):.0f} ms", None))
        return o

    def nhan_doi_tuong(self, score):
        """Chữ của chip dán trên ô: tên đối tượng + điểm mô hình (KHÔNG phải xác suất).

        Tên "Đối tượng #1" chứ không "Target #1" (ảnh mẫu dùng tiếng Anh): mọi chữ khác trên HUD
        là tiếng Việt, trộn hai ngôn ngữ trong cùng một khung là thứ đầu tiên hội đồng nhìn thấy.
        """
        return f"Đối tượng #1  ·  {float(score):.2f}" if self._font_path else \
            f"Doi tuong #1  |  {float(score):.2f}"

    def _do_rong_chu(self, text, size=None):
        """Bề rộng chữ theo đúng font đang vẽ (PIL nếu có, Hershey nếu không).

        Dùng để đo panel/chip cho vừa chữ thay vì đoán theo số ký tự — bản cũ vẽ nền giả định nên lệch
        khi chữ có dấu (glyph rộng hơn ASCII).
        """
        size = int(self._font_size if size is None else size)
        if self._font_path is not None:
            try:
                return _do_rong_chu_pil(text, self._font_path, size)
            except Exception:  # noqa: BLE001 — font lỗi ⇒ hạ xuống đo bằng cv2
                pass
        (w_chu, h_chu), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX,
                                            max(0.35, size / 26.0), 1)
        return int(w_chu), int(h_chu)

    def _cao_thanh(self):
        """Chiều cao thanh thông số (theo cỡ chữ hiện tại) — MỘT công thức cho cả vẽ và canh lề."""
        return int(round(self._font_size * 2.1))

    def _day_thanh_tren(self):
        """y ĐÁY của thanh thông số + lề: mọi thứ khác phải nằm dưới mốc này mới không chồng chữ."""
        return _LE_HUD // 2 + self._cao_thanh() + 4

    def _o_thanh_tren(self, img, o, x, y, cao, co_dau_ngan=True, co_chinh=None, co_phu=None):
        """Vẽ MỘT ô của thanh thông số: nhãn mờ bên trái + giá trị đậm bên phải. Trả x mới.

        Hai cỡ chữ trong cùng một dòng (nhãn 0,72× cỡ chính) là thứ làm thanh này "gọn mà vẫn đọc":
        mắt bắt số trước, nhãn chỉ để tra nghĩa. Bản cũ in cả dòng cùng cỡ ⇒ phải to cả dòng mới đọc
        được số ở xa, và đó là lý do `--hud-scale 1.5` trông nặng nề.

        `co_chinh`/`co_phu`: cỡ chữ ĐÃ THU cho vừa khung (11-12) — `None` = dùng cỡ gốc.
        """
        nhan, gia_tri, _ = o
        size_chinh = int(self._font_size if co_chinh is None else co_chinh)
        size_phu = (max(9, int(round(size_chinh * 0.72))) if co_phu is None else int(co_phu))
        w_nhan, h_nhan = self._do_rong_chu(nhan, size_phu)
        w_gia, h_gia = self._do_rong_chu(gia_tri, size_chinh)
        if x + w_nhan + 6 + w_gia > img.shape[1] - _LE_HUD:
            return x                       # hết chỗ (khung hẹp) ⇒ bỏ phần còn lại, không tràn
        # `org` là ĐỈNH hộp mực của chữ (PIL: `getbbox` offset) ⇒ canh giữa là (cao - h)/2.
        # Bản đầu dùng (cao + h)/2 ⇒ nhãn rơi xuống đáy panel, lệch hẳn so với số (ảnh soi 11-12).
        y_nhan = y + (cao - h_nhan) // 2
        self._chu(img, nhan, (x, y_nhan), hud_style.MAU_CHU_MO, size_phu)
        x += w_nhan + 6
        y_gia = y + (cao - h_gia) // 2
        self._chu(img, gia_tri, (x, y_gia), hud_style.MAU_CHU, size_chinh)
        x += w_gia
        if co_dau_ngan:
            x += 10
            cv2.line(img, (x, y + cao // 3), (x, y + 2 * cao // 3), (96, 96, 100), 1, cv2.LINE_AA)
            x += 10
        return x

    def _chu(self, img, text, org, mau=None, size=None):
        """Vẽ 1 dòng chữ với CỠ + MÀU chỉ định — ĐIỂM DUY NHẤT vẽ chữ lên HUD.

        Vì sao gom về một hàm: test dùng spy (`monkeypatch.setattr(viz, "_chu", ...)`) để kiểm NỘI
        DUNG HUD mà không phụ thuộc pixel. Khi chữ đi qua hai ba đường khác nhau thì spy chỉ bắt được
        một phần — đúng lỗi làm `test_o_sat_dai_hud...` xanh giả ở bản trước.
        """
        size = int(self._font_size if size is None else size)
        if self._font_path is not None:
            _pil_put_text(img, text, org, self._font_path, size, mau)
        else:                              # không có TTF ⇒ Hershey (ASCII) — `text` phải là bản không dấu
            cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX,
                        max(0.35, size / 26.0), mau, 1, cv2.LINE_AA)

    def _ve_thanh_tren(self, img, score, fps, cam_bay=None, ti_le_cham=None, tuoi_mask_ms=None):
        """Thanh thông số phía trên: panel tối bo tròn, các ô ngăn bằng dấu sổ dọc.

        Không vẽ nút bấm nào (yêu cầu nguyên văn 11-12: *"không cần các button đâu"*) — thanh
        của ảnh mẫu có ⏸ ⏹ ⛶ nhưng đó là UI của trình phát video, không phải của hệ này.

        ⚠ `--hud-scale 1.5` + đủ 4 ô (FPS/Độ trễ/Điểm mô hình/VOS) cần **601 px** trong khi ngân
        sách khung 640 chỉ **596 px** ⇒ luật cũ ("bỏ ô không vừa") làm ô VOS/Mask **biến mất ở
        đúng cấu hình đang ship** (đo trên bản ghi thật `demoip_1211-144800`: thanh chỉ có 3 ô).
        Vì vậy: trước khi bỏ ô, **thu cỡ chữ** (giữ đủ nội dung); hết mức mới bỏ ô CUỐI (thông tin
        phụ), không bao giờ bỏ nhóm "FPS/Độ trễ/Điểm mô hình".
        """
        o = self.thanh_tren(score, fps, self.mean_latency_ms, cam_bay=cam_bay,
                            ti_le_cham=ti_le_cham, tuoi_mask_ms=tuoi_mask_ms)
        le_ngoai, le_trong, dai_o = 10, 12, 20
        rong_toi_da = img.shape[1] - 2 * le_ngoai - 2 * le_trong

        def _do_rong(ds, co_chinh, co_phu):
            tong = 0
            for i, o_mot in enumerate(ds):
                tong += (self._do_rong_chu(o_mot[0], co_phu)[0] + 6
                         + self._do_rong_chu(o_mot[1], co_chinh)[0]
                         + (dai_o if i < len(ds) - 1 else 0))
            return tong

        # Thu cỡ chữ từng bậc 0,9× (tối đa 3 bậc ⇒ không nhỏ hơn ~0,73× cỡ gốc) TRƯỚC khi bỏ ô.
        co_chinh = int(self._font_size)
        co_phu = max(9, int(round(co_chinh * 0.72)))
        rong = _do_rong(o, co_chinh, co_phu)
        for _ in range(3):
            if rong <= rong_toi_da:
                break
            co_chinh = max(11, int(round(co_chinh * 0.9)))
            co_phu = max(9, int(round(co_chinh * 0.72)))
            rong = _do_rong(o, co_chinh, co_phu)

        # Vẫn không vừa ⇒ bỏ ô CUỐI cho tới khi vừa; giữ ít nhất nhóm ba số đầu.
        giu = list(o)
        while len(giu) > 1 and rong > rong_toi_da:
            giu.pop()
            rong = _do_rong(giu, co_chinh, co_phu)
        if not giu or rong > rong_toi_da:
            return
        # Chiều cao panel theo cỡ ĐÃ THU để chữ và panel cân nhau.
        cao = self._cao_thanh() if co_chinh == self._font_size else int(round(co_chinh * 2.1))
        x = le_ngoai
        y = le_ngoai // 2
        hud_style.ve_panel_tron(img, x, y, x + rong + 2 * le_trong, y + cao, ban_kinh=cao // 2)
        x += le_trong
        for i, o_mot in enumerate(giu):
            x = self._o_thanh_tren(img, o_mot, x, y, cao, co_dau_ngan=(i < len(giu) - 1),
                                   co_chinh=co_chinh, co_phu=co_phu)

    def _co_dau(self, co_dau, ascii_text):
        """Chữ hiển thị theo font đang có: TTF ⇒ bản có dấu, Hershey ⇒ bản ASCII.

        Không có font TTF thì `cv2.putText` không vẽ được dấu tiếng Việt (Hershey thuần ASCII) —
        dấu sẽ thành ô vuông/dấu hỏi. Một chỗ quyết định, không rải `if self._font_path` khắp nơi.
        """
        return co_dau if self._font_path is not None else ascii_text

    def _cao_chip(self):
        """Chiều cao chip nhãn trên ô (theo cỡ chữ hiện tại)."""
        return int(round(self._font_size * 0.82)) + 8

    def _ve_chip_tren_o(self, img, x1, y1, text, mau, co_cho):
        """Chip bo tròn dán TRÊN đỉnh ô (tên đối tượng), hoặc BỎ nếu đỉnh ô nằm trong dải HUD.

        Ở lại `y1 - 6` như hợp đồng cũ (test `test_o_sat_dai_hud_thi_khong_dan_nhan_de_len_mask`):
        dán xuống TRONG ô là đè lên mask, mà mask là thứ đang được đánh giá.
        """
        if not co_cho:
            return
        size = max(10, int(round(self._font_size * 0.82)))
        le = 8
        w = img.shape[1]
        # Chip bám MÉP TRÁI ô nhưng phải nằm TRONG khung: nguồn nhỏ (clip e2e 160×120) hoặc vật ở
        # sát mép phải làm chip tràn và bị cắt cụt (ảnh soi e2e 11-12: "Đối tượng #1 · 0.65" mất
        # đuôi). Thu cỡ chữ trước, chỉ cắt theo TỪ khi vẫn không vừa — cùng luật với chip trạng thái.
        x_tra = max(0, min(int(x1), w - 1))
        rong_toi_da = max(24, w - x_tra - 2)
        while size > 9 and self._do_rong_chu(text, size)[0] + 2 * le > rong_toi_da:
            size -= 1
        if self._do_rong_chu(text, size)[0] + 2 * le > rong_toi_da:
            text = self._cat_theo_tu(text, size, max(8, rong_toi_da - 2 * le))
            if not text:
                return
        w_chu, h_chu = self._do_rong_chu(text, size)
        cao = h_chu + 8
        xa = min(x_tra + w_chu + 2 * le, w - 1)
        ya = y1 - 4
        if ya - cao < 0:
            return
        hud_style.ve_panel_tron(img, x_tra, ya - cao, xa, ya, mau=mau, alpha=0.92,
                                ban_kinh=min(cao // 2, 14))
        self._chu(img, text, (x_tra + le, ya - cao + 4), hud_style.MAU_CHU, size)

    def _ngat_dong(self, text, size, rong_toi_da):
        """Ngắt `text` thành các dòng vừa `rong_toi_da` (theo TỪ, không cắt giữa từ)."""
        dong, hien = [], ""
        for tu in text.split():
            thu = f"{hien} {tu}".strip()
            if hien and self._do_rong_chu(thu, size)[0] > rong_toi_da:
                dong.append(hien)
                hien = tu
            else:
                hien = thu
        if hien:
            dong.append(hien)
        return dong

    def _cat_theo_tu(self, text, size, rong_toi_da):
        """Bỏ dần TỪ ở cuối cho tới khi vừa `rong_toi_da`; trả "" nếu từ đầu tiên đã quá rộng.

        Vì sao không cắt theo ký tự: `text[:-2]` biến "…TRÙNG KHUÔN MẶT" thành "…TRÙNG KHUÔN M" —
        người đọc thấy một từ cụt và không biết đó là cắt chữ hay lỗi font. Câu cảnh báo là thứ
        đi vào video nộp bài, nên cắt phải rơi vào ranh giới từ.
        """
        tu = text.split()
        while tu:
            ung = " ".join(tu)
            if self._do_rong_chu(ung, size)[0] <= rong_toi_da:
                return ung
            tu.pop()
        return ""

    def _bo_cuc_chip(self, text, size, rong_toi_da, toi_da_dong=2, le=14, dem=4, khe=10, w=640,
                     toi_da_rong=None):
        """Chọn (cỡ chữ, các dòng) cho chip: ưu tiên giữ NGUYÊN CÂU trong ≤ `toi_da_dong` dòng.

        Vì sao không cắt bớt chữ ngay: câu cảnh báo dài nhất ("KHÔNG PHẢI VẬT — VÙNG ĐANG BÁM TRÙNG
        KHUÔN MẶT") và lý do của re-ID ("(BO: ung vien trung KHUON MAT)") — cắt đuôi là cắt đúng
        phần giải thích tại sao hệ không nhận lại. Ngắt 2 dòng rồi thu cỡ chữ giữ được cả hai.
        Chỉ khi vẫn không vừa ở cỡ nhỏ nhất mới cắt theo TỪ.
        """
        for size_thu in range(int(size), max(9, int(round(size * 0.7))) - 1, -1):
            dong = self._ngat_dong(text, size_thu, rong_toi_da)
            if len(dong) <= toi_da_dong:
                return size_thu, dong
        cuoi = max(9, int(round(size * 0.7)))
        da_cat = self._cat_theo_tu(text, cuoi, rong_toi_da)
        if not da_cat:
            return cuoi, []
        return cuoi, self._ngat_dong(da_cat, cuoi, rong_toi_da)[:toi_da_dong]

    def _ve_cham_mat_dau(self, img):
        """CHẤM ĐỎ ở góc trên-trái khung — dấu hiệu DUY NHẤT khi mất dấu (12-12).

        Yêu cầu người dùng nguyên văn: *"bỏ các banner như mất dấu ... Khi mất dấu, có chấm đỏ phía
        trên bên trái thôi"*.

        Vì sao đặt ở GÓC KHUNG chứ không theo ô: (a) ô có thể đang ở bất kỳ đâu, thậm chí biến mất
        hẳn — lúc đó không còn chỗ nào để gắn dấu hiệu; (b) chấm ở góc không bao giờ đè lên vật đang
        được bám; (c) vị trí cố định nên mắt tìm thấy ngay sau lần đầu, không phải quét màn hình.

        Có VIỀN TỐI phía ngoài (cùng lý do ô 2 lớp): chấm đỏ trần trên nền gỗ/da đỏ gần như vô hình.
        """
        h, w = img.shape[:2]
        r = 9 if min(h, w) >= 240 else 6
        cx, cy = r + 10, r + 10
        cv2.circle(img, (cx, cy), r, hud_style.MAU_VIEN_NGOAI, -1, cv2.LINE_AA)
        cv2.circle(img, (cx, cy), max(2, r - 3), _COLOR_LOST, -1, cv2.LINE_AA)

    def _ve_chip_trang_thai(self, img, text, mau, mau_chu=None):
        """Chip trạng thái ở ĐÁY khung (chỗ thanh điều khiển của ảnh mẫu), căn giữa.

        Chỉ gọi khi CÓ việc để nói (mất dấu / đang tìm lại / chưa xác minh). Chấm màu bên trái +
        nền tối bo tròn, để câu này không lẫn với "thông số" ở thanh trên.
        """
        h, w = img.shape[:2]
        le, dem, khe = 14, 4, 10
        # Bề rộng khả dụng: trừ ĐỦ 2 lề ngoài + 2 đệm trong + chấm + khe chấm↔chữ. Thiếu một khoản là
        # panel chạm biên và chữ bị cắt ở khung hẹp (ảnh soi 11-12: "…TRÙNG KHUÔN MẶT" cụt chữ "T").
        rong_toi_da = w - 2 * _LE_HUD - 2 * le - 2 * dem - 4 - khe
        size, dong = self._bo_cuc_chip(text, self._font_size, rong_toi_da, le=le, dem=dem,
                                       khe=khe, w=w)
        if not any("".join(dong).strip()):
            return                          # không còn gì để nói ⇒ không vẽ chip rỗng
        rong_chu = max(self._do_rong_chu(d, size)[0] for d in dong) if dong else 0
        cao_dong = self._do_rong_chu(dong[0], size)[1] + 4
        cao = cao_dong * len(dong) + 14
        rong = min(rong_chu + 2 * le + 2 * dem + 4 + khe, w - 2 * _LE_HUD)
        x1 = max(_LE_HUD, (w - rong) // 2)
        y2 = h - _LE_DUOI
        y1 = y2 - cao
        if y1 < 0:
            return
        hud_style.ve_panel_tron(img, x1, y1, x1 + rong, y2, alpha=0.80, ban_kinh=min(cao // 2, 18))
        hud_style.ve_cham_tron(img, x1 + le + dem, (y1 + y2) // 2, max(3, self._font_size // 5), mau)
        x_chu = x1 + le + dem + 4 + khe
        for i, d in enumerate(dong):
            self._chu(img, d, (x_chu, y1 + 7 + i * cao_dong), mau_chu or hud_style.MAU_CHU, size)

    def ve_goi_y(self, img, text):
        """Dòng gợi ý phím (nhỏ, mờ) ngay DƯỚI thanh thông số.

        Thay `cv2.putText(_HINT_TRACK, (8, 50))` của `smooth_display`/`live_pipeline`: với HUD mới,
        y=50 rơi vào đúng thanh thông số ⇒ chữ ASCII trắng đè lên chữ thanh. Gợi ý phím là thông tin
        phụ nên để mờ, và nằm dưới đáy thanh (đo bằng `_day_thanh_tren`, tự đúng khi đổi cỡ chữ).
        """
        size = max(9, int(round(self._font_size * 0.68)))
        self._chu(img, text, (_LE_HUD, self._day_thanh_tren()), hud_style.MAU_CHU_MO, size)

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
        # 11-12: không còn chữ trần giữa khung (chồng lên vật đúng lúc người xem đang tìm nó) ⇒
        # xuống thành CHIP ở đáy, cùng vị trí và cùng kiểu với các chip trạng thái khác.
        self._ve_chip_trang_thai(img, text, _COLOR_LOST)

    def hud_lines(self, score, fps, ms):
        """Ba dòng HUD dạng văn bản — TƯƠNG THÍCH (11-12: HUD vẽ dạng thanh, không dùng hàm này).

        Giữ lại vì nó là API đã có test và caller ngoài có thể đọc. Từ 11-12 nhãn của ô thứ ba là
        **"Điểm mô hình"**: score là logits thô của SAM 2 (âm được — đo 24-11: frame bám đúng trung
        vị 3,85 / p05 0,76, ô phủ mặt −0,54…−1,00), KHÔNG phải xác suất trong 0..1 ⇒ gọi nó là
        "độ tin cậy" là bịa một đại lượng hệ không có.
        """
        if self._font_path is not None:
            return [f"FPS: {fps:.1f}",
                    f"Độ trễ: {ms:.0f} ms/frame",
                    f"Điểm mô hình: {score:.2f}"]
        return [f"FPS: {fps:.1f}",
                f"Tre: {ms:.0f} ms/frame",
                f"Diem mo hinh: {score:.2f}"]

    def _put_text(self, img, text, org):
        """TƯƠNG THÍCH: một dòng chữ cỡ/màu mặc định. Mọi đường mới dùng `_chu`.

        11-12 (review độc lập P3-2): bản cũ chỉ đi qua `_chu` khi CÓ font TTF, nhánh không-font
        gọi thẳng `cv2.putText` ⇒ khẳng định "mọi chữ đi qua một cửa `_chu()`" sai, và spy `_chu`
        **hụt** 2 dòng của `_draw_face_warning` (đúng lớp "spy bám sai cửa" repo đã ghi). Nay cả
        hai nhánh đi qua `_chu` — nó đã tự chọn PIL/Hershey theo `_font_path`.
        """
        self._chu(img, text, org, _COLOR_TEXT)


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


@lru_cache(maxsize=512)
def _do_rong_chu_pil(text, font_path, size):
    """Đo bề rộng/cao của chữ bằng PIL — CACHE theo (text, font, size).

    Vì sao phải cache (đo 11-12, font 24): `ImageFont.truetype(...)` mở font từ ĐĨA mỗi lần gọi
    (**0,52 ms**), và một frame HUD gọi hàm này **40 lần** (vòng thu cỡ chữ + từng ô của thanh) ⇒
    riêng phần ĐO chữ ~21 ms, làm thanh thông số chiếm **89 %** thời gian vẽ HUD. Glyph đã có
    `_glyph_bgr` cache từ trước; phần đo chữ thì chưa — đó là chỗ rò.
    """
    from PIL import ImageFont

    hop = ImageFont.truetype(font_path, int(size)).getbbox(text)
    return max(0, int(hop[2] - hop[0])), max(0, int(hop[3] - hop[1]))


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
