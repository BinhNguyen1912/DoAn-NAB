"""
MetricsLogger — ghi số liệu từng frame + thống kê tổng hợp cho mục "Đánh giá hiệu năng"
(yêu cầu 6 của đề cương; story 13–16 và 23 của spec, ticket 07).

Chức năng: thuần chức năng — nhận `FrameRecord` mỗi frame (thời gian xử lý ms, điểm tin
cậy mask, toạ độ tâm đối tượng, cờ mất dấu) rồi:
  - `write_csv(path)`  : CSV từng frame — tâm (x, y) ghi đủ để vẽ biểu đồ quỹ đạo;
  - `summary()`        : dict tổng hợp — mean/p95 latency, FPS hiệu dụng, tổng frame,
                         số/tỷ lệ frame mất dấu (mask rỗng hoặc điểm tin cậy dưới ngưỡng),
                         và `resources` (CPU/RAM/GPU) nếu truyền `sampler` (yêu cầu 10);
  - `write_summary_json(path)`: dump summary ra JSON để báo cáo/đọc lại.

Input  : FrameRecord (frame_idx, latency_ms, score, center, lost=None — None thì tự suy
         bằng `is_lost`: tâm None hoặc score <= LOST_SCORE_THRESHOLD).
Output : file CSV + JSON; summary trả dict thuần.
Lưu ý  : cờ mất dấu do caller biết chắc (explicit) được ưu tiên hơn suy đoán từ score;
         không phụ thuộc model — test nhanh trên list bản ghi giả.
"""
import csv
import datetime
import json
import time
import os
from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np

# object_score_logits của SAM 2 > 0 nghĩa là tin cậy → dưới bằng 0 coi là mất dấu
LOST_SCORE_THRESHOLD = 0.0

def now_ms() -> float:
    """Mốc **thời gian đơn điệu** (ms) cho cột CSV `ts_ms` — `perf_counter`, KHÔNG `time.time()`.

    Vì sao cần (đo 10-12): video HUD ghi theo **nhịp thực** nên số frame/bước dao động 2,5–11,3 và không
    đều trong một phiên. Ba cách ánh xạ bước→frame cho ba kết quả khác nhau trên cùng dữ liệu (tỉ lệ 0 /
    DTW 16 / phân loại nét ô 12) ⇒ câu "mask có bị tô lúc nghi không" KHÔNG trả lời được bằng CSV.

    Vì sao `perf_counter` chứ không `time.time()`/`monotonic()`: `time.time()` nhảy theo NTP/đổi giờ (đã
    gây một frame 90 ms ra 3 600 000 ms trong `tracker_engine`), còn `monotonic` (epoch tuỳ hệ) trộn hai
    phiên chạy khác nhau trong cùng một file CSV. `perf_counter` đơn điệu, độ phân giải cao — cùng loại
    đã dùng cho `latency_ms`/`pre_ms` (AGENTS §6). Đặt ở module này để CẢ `live_pipeline` (headless) lẫn
    `smooth_display` cùng dùng một định nghĩa (import vòng nếu để ở `smooth_display`).
    """
    return time.perf_counter() * 1000.0


CSV_HEADER = ["frame_idx",
              # 10-12: mốc ĐƠN ĐIỆU (ms, `perf_counter`) lúc bước VOS **BẮT ĐẦU**.
              # Thiếu nó, ánh xạ bước ↔ frame video ghi theo nhịp thực phải ĐOÁN: ba cách cho ba
              # kết quả khác nhau trên cùng dữ liệu (đo 10-12: tỉ lệ 0 / DTW 16 / nét ô 12).
              #
              # ⚠️ CÔNG THỨC ĐÚNG — mask của bước `i` KHÔNG tồn tại lúc `ts_ms[i]` (mốc đó ở TRƯỚC
              # `engine.start/process`; đoạn [ts_ms_i, ts_ms_i + latency_ms] là lúc model đang chạy).
              # Vòng vẽ dán kết quả của bước i lên frame ngay khi nó publish và giữ tới khi có kết quả
              # mới ⇒ frame mang mask i nằm trong:
              #     [ts_ms[i] + latency_ms[i],  ts_ms[i+1] + latency_ms[i+1])
              # ⇒ tra frame:  t = ts_ms[i] + latency_ms[i]  rồi  frame = (t - ts_ms[0])/1000 * record_fps
              # Dùng `ts_ms[i]` trần (bỏ `+ latency`) là LỆCH SỚM ~1 bước — đúng lỗi làm ba phương
              # pháp ra ba kết quả (review độc lập 10-12, P1).
              #
              # TRỐNG = đường không khai: `run_tracking` headless (không có nhịp vẽ) và CSV cũ.
              "ts_ms",
              "latency_ms", "score", "center_x", "center_y", "lost",
              "state", "reid_score", "reacquired", "ncc", "vetoed",
              # Plan 21-11-2026 (log-only): cỡ ô + diện tích mask + cos với NEO danh tính.
              # Thiếu chúng thì KHÔNG chứng minh được bằng artifact câu "ô chọn quá rộng / mask ăn nền"
              # (phiên `demoip_1121-103854` chỉ có center_x/center_y ⇒ phải miêu tả bằng lời).
              "bbox_w", "bbox_h", "mask_area", "track_cos",
              # 21-11: `1` = frame này hệ NGHI đã bám sang đối tượng khác (cổng nhảy có NHỚ) ⇒ overlay
              # bị ẩn. Có cột này mới đo được "ẩn bao nhiêu frame" và soi lại xem ẩn có đúng không —
              # không có thì thay đổi hành vi là không kiểm chứng được. Trống = không nghi.
              "nghi_doi_tuong",
              # 23-11-2026 (review độc lập 3 ý kiến): `cos` của phép xác minh mask-vs-mask
              # (`ReIdSession._verify_ok`) Ở FRAME VỪA NHẬN LẠI. Thiếu cột này thì câu "tường có qua
              # được cổng xác minh không" chỉ là SUY LUẬN (phiên `demoip_1123-101110` nhận lại vào
              # tường: cos 0,976/ncc 0,484 mà không có một con số verify nào được ghi).
              # Trống = chưa chấm / không phải frame nhận lại.
              "verify_cos",
              # 23-11-2026 (review vòng 2): cosine CAO NHẤT của frame, chấm TRƯỚC mọi cổng.
              # `reid_score` chỉ là điểm của ứng viên ĐÃ QUA cổng ⇒ không tách được "bộ sinh không
              # đưa vật vào danh sách" với "cổng chặn". Cột này tách được. Trống = chưa chấm.
              "cos_truoc_cong",
              # 23-11-2026: số ứng viên ĐÃ CHẤM (sau prefilter NCC)
              "cand_n",
              # 23-11-2026 (P1 review): số ô BỘ SINH đưa ra (trước bán kính + trước cổng NCC) và số
              # bị cổng NCC loại — thiếu 2 số này thì `cand_n = 0` không phân biệt được
              # "bộ sinh rỗng" với "cổng chặn".
              "cand_sinh_n", "cand_ncc_loai",
              # 24-11-2026 (plan "chống tràn nền cùng tông", việc 4): `diện tích ô / EMA(diện tích ô)`
              # — CHỈ ĐỂ CHẨN ĐOÁN, KHÔNG phải cổng (xem `src/bbox_area_watch.py`). Đặt ở CUỐI để
              # CSV cũ vẫn đọc được bằng `DictReader` và thứ tự cột không lệch với dòng dữ liệu.
              "bbox_area_ratio",
              # Mốc (px) + số mẫu đã cập nhật: plan 24-11 đòi "công thức diện tích tham chiếu phải ghi
              # trong cột" — thiếu 2 cột này thì không ai kiểm lại được tỉ lệ (review 24-11).
              "bbox_area_ref", "bbox_area_n",
              # 28-11-2026: `1` = bước này cổng MẶT (`face_guard.CongMat`) kết luận vùng đang bám
              # LÀ khuôn mặt dù ô CHỌN không phải mặt ⇒ tầng vẽ không chiếu mask/ô. Trống = không ẩn.
              # Đặt ở CUỐI (cùng luật `bbox_area_ratio`): CSV cũ vẫn đọc được bằng `DictReader`.
              "bam_mat",
              # 29-11-2026: NGUYÊN LIỆU của cổng MẶT ở bước đó — đúng bộ ba mà `face_guard.CongMat`
              # dùng để quyết định (`phan_bi_phu`), cộng số mặt YuNet thấy. Vì sao cần: `bam_mat` chỉ
              # là KẾT LUẬN (1/trống), nên không ai chấm lại được ngưỡng cổng trên artifact đã commit;
              # và `scripts/do_bam_sang_mat.py` phải dò lại mặt trên video HUD (sau khi cổng ship thì
              # mask không còn đè mặt ⇒ YuNet dò tốt hơn ⇒ số tăng GIẢ TẠO). Ghi trên frame nguồn thì
              # so sánh được xuyên ngày, không cần `ti_le_bu` (ánh xạ bước→giây).
              # `phu` = phần diện tích **Ô** bị mặt phủ (ngưỡng cổng 0,5); `chua` = phần diện tích
              # **MẶT** nằm trong ô (ngưỡng cổng 0,6); `tam` = tâm ô nằm trong mặt. Cổng chỉ ẩn khi
              # đủ CẢ BA (`CongMat.kiem`), nên chấm lại offline phải dùng đúng bộ ba này — không được
              # thay bằng "diện tích mặt trong ô ≥ 0,5" của baseline `do_bam_sang_mat.py` (tiêu chí
              # khác, cho ra con số khác: 3,90 % là của tiêu chí đó).
              # Trống = bước đó cổng KHÔNG chấm (cổng bật ở ô chọn / mask rỗng).
              "mat_phu", "mat_chua", "mat_tam", "mat_n",
              # 30-11-2026: `1` = YuNet DÒ THẬT ở bước này; `0` = dùng lại danh sách mặt của bước
              # TRƯỚC (`CongMat.moi_buoc = 2`, YuNet 28,9 ms/lần) ⇒ `mat_phu/mat_chua/mat_tam` là số
              # **dán lại**, không phải phép đo của frame này. Thiếu cột này thì `mat_phu = 0,626` ở
              # một bước và `phu_mat = 0,0` đo lại trên chính frame đó là hai số "không thể cùng đúng"
              # (ticket `.scratch/cong-mat/ticket-mat-phu-la-so-cu.md`) — người đọc CSV không có cách
              # nào phân biệt. Ba cột cũ GIỮ NGUYÊN nghĩa (artifact cũ vẫn đọc được).
              "mat_moi",
              # 30-11-2026: số thứ tự lần SUY LUẬN (`StampedResult.seq`) mà dòng này lấy số liệu.
              # Dùng để ghi "bước nào sinh ra số liệu trong dòng" (cột `buoc_seq`): trước 30-11 vòng hiển thị đọc `bam_mat` và
              # `do_gan_day()` ở hai thời điểm SAU publish, nên dòng của bước N có thể mang nguyên
              # liệu cổng của bước N+1 (ticket `lech-buoc-smooth-display`). TRỐNG = đường không đi
              # qua `InferenceWorker` (headless/web) ⇒ chưa khai.
              "buoc_seq",
              # 02-12-2026: LÝ DO của quyết định ở frame đó (`Step.ly_do`) — từ vựng dùng chung với
              # `reid.quyet_dinh_nhan_lai` (`trung_mat`/`diem_thap`/`hinh_hoc`/`ncc`) cộng
              # `bo_sinh_rong`/`ban_kinh`/`cho_xac_nhan`/`nhan`/`xac_minh_truot`/`mask_thap`/
              # `nghi_goi_lai` (giá trị CUỐI = frame LOST **cố ý CHƯA THỬ** vì vừa bị cổng nhận loại
              # ⇒ đừng đếm vào mẫu số recall). Hai giá
              # trị CUỐI cùng một đại lượng (cos của mask vs `_obj_refs`) nhưng khác THỜI ĐIỂM:
              # `mask_thap` = chấm ngay frame `engine.start()` ở cổng NHẬN, `xac_minh_truot` = chấm
              # ở frame kiểm chứng sau đó ⇒ ĐỪNG cộng gộp hai cột rồi gọi là "cổng xác minh loại".
              # Sáu cột ĐẾM cũ chỉ
              # nói "bao nhiêu ứng viên bị loại", KHÔNG nói cổng NÀO giết ứng viên cuối cùng ⇒ câu
              # "FP/FN sinh ở cosine, NCC, hình học hay xác nhận" không trả lời được trên artifact.
              # TRỐNG có BỐN nghĩa (đừng lọc `ly_do == ""` thành "frame không tìm lại"): frame
              # TRACKING / re-ID tắt; cue MẶT (không chấm descriptor); detector thấy vật nhưng
              # `_confirm` chưa đạt; hoặc **có ô mà không cổng nào đếm được** (`object_signature`
              # trả None) — ca cuối chính là loại FN cột này sinh ra để phơi (review 02-12).
              # Cũng KHÁC `ly_do` của `shown.csv` (cổng LK: `seed_rong`/`lk_hong`/…) và của
              # `status.json` (`suc_khoe.ly_do`) — xem `GLOSSARY.md`.
              "ly_do"]


@dataclass
class FrameRecord:
    """Bản ghi 1 frame — đơn vị dữ liệu duy nhất của module (hàm thuần, không model)."""

    frame_idx: int
    latency_ms: float
    score: float                          # điểm tin cậy mask (object_score_logits)
    center: Optional[Tuple[int, int]]     # (cx, cy) tâm đối tượng; None = mất dấu
    lost: Optional[bool] = None           # cờ mất dấu; None → tự suy qua is_lost()
    # Trạng thái tái nhận diện (ADR-0003, ticket 09) — None khi không bật re-ID
    state: Optional[str] = None           # "tracking" | "lost" | "reacquiring"
    reid_score: Optional[float] = None    # cosine tốt nhất frame đó (-1 = không có ứng viên)
    reacquired: Optional[bool] = None     # True ở đúng frame vừa nhận lại đối tượng
    ncc: Optional[float] = None           # điểm NCC của ô được chọn (-1/None = không dùng)
    # P1 review vòng 2 (21-11): frame này có ứng viên bị BỎ vì trùng khuôn mặt/đầu. Thiếu cột này
    # thì `state` = "reacquiring" cho MỌI frame tìm lại ⇒ không đọc được bằng artifact cái gì đã
    # xảy ra (và `reid_score` một mình không nói được vì ứng viên bị bỏ cũng có điểm).
    vetoed: Optional[bool] = None
    # Cỡ ô + diện tích mask: chứng minh "ô chọn quá rộng/ mask ăn nền" bằng SỐ, không bằng lời.
    bbox_w: Optional[int] = None
    bbox_h: Optional[int] = None
    mask_area: Optional[int] = None
    # `cos` giữa mask đang bám và 3–5 NEO danh tính (`src/track_identity.py`). `None` = CHƯA ĐO
    # (không bật / chưa đủ neo) — không được ghi thành 0.
    track_cos: Optional[float] = None
    # `dien_tich ô / EMA(diện tích ô)` (24-11, plan chống tràn — CHỈ chẩn đoán, KHÔNG phải cổng).
    # None = chưa đo (ô rỗng/không hợp lệ hoặc phiên cũ) — khác `1.0` = ô đúng cỡ bình thường.
    bbox_area_ratio: Optional[float] = None
    # `True` = cổng nhảy đã báo nghi đổi đối tượng và CHƯA được xoá (overlay bị ẩn).
    nghi_doi_tuong: Optional[bool] = None
    # `cos` mask-vs-mask của lần XÁC MINH. CẨN THẬN: cổng xác minh chạy ở các frame **SAU** frame
    # nhận lại (`verify_frames = 2` ⇒ f119/f120 khi nhận lại ở f118), không phải ở chính frame nhận
    # lại (review vòng 2, 23-11: comment cũ ghi "frame vừa nhận lại" nên phân tích phiên `101110` đã
    # đọc nhầm f118 — f118 là frame NHẬN, số cos nằm ở f119/f120).
    # `None` = chưa chấm / không phải frame xác minh.
    verify_cos: Optional[float] = None
    # Cosine cao nhất của frame chấm TRƯỚC mọi cổng (`None` = chưa chấm).
    cos_truoc_cong: Optional[float] = None
    # Số ứng viên đã chấm điểm ở frame này (`None` = không ở chế độ tìm lại).
    cand_n: Optional[int] = None
    # Số ô bộ sinh đưa ra (trước lọc bán kính + trước cổng NCC) — `0` mới là "bộ sinh rỗng".
    cand_sinh_n: Optional[int] = None
    # Số ứng viên bị cổng NCC (`obj_ncc_min`) loại.
    cand_ncc_loai: Optional[int] = None
    # 28-11: bước này cổng MẶT đã ẩn mask (vùng bám là khuôn mặt, ô chọn không phải mặt).
    # `None` = không ẩn / cổng tắt (không phải "đo được 0").
    bam_mat: Optional[bool] = None
    # 29-11: nguyên liệu của `CongMat.kiem()` ở bước đó (xem `CSV_HEADER`) — `None` = cổng không chấm.
    mat_phu: Optional[float] = None
    mat_chua: Optional[float] = None
    mat_tam: Optional[bool] = None
    mat_n: Optional[int] = None
    # 30-11: bước đó có DÒ mặt thật không (`False` = `mat_*` là số dán lại của bước trước).
    # `None` = cổng không chấm bước đó / CSV sinh trước khi có cột này (chưa biết).
    mat_moi: Optional[bool] = None
    # 30-11: số thứ tự lần suy luận (`StampedResult.seq`) — `None` = đường không khai (headless/web).
    buoc_seq: Optional[int] = None
    # 10-12: mốc ĐƠN ĐIỆU (ms) lúc bước VOS BẮT ĐẦU — xem công thức ĐẦY ĐỦ ở `CSV_HEADER`.
    # KHÔNG phải lúc mask có mặt: mask chỉ tồn tại từ `ts_ms + latency_ms` trở đi (model còn đang chạy
    # trong đoạn đó). `None` = đường không khai.
    ts_ms: Optional[float] = None
    # 02-12: vì sao frame đó KHÔNG nhận lại được (hoặc đã nhận) — xem `CSV_HEADER` và
    # `reid.ly_do_khong_nhan`. `None` = frame không đi qua vòng tìm lại (không phải "không có lý do").
    ly_do: Optional[str] = None


def is_lost(record: FrameRecord, threshold: float = LOST_SCORE_THRESHOLD) -> bool:
    """Suy cờ mất dấu: ưu tiên `lost` explicit; ngược lại tâm None hoặc score <= ngưỡng."""
    if record.lost is not None:
        return bool(record.lost)
    return record.center is None or record.score <= threshold


# Trạng thái KHÔNG phát mask của VOS (đang tìm lại / đóng băng). CẤM suy "frozen ⇒ latency = 0":
# từ 02-12 frame frozen CÓ THỂ mang chi phí THẬT của `engine.start()`/`engine.process()` bị vứt
# (`mask_thap`, `xac_minh_truot`) — chúng vẫn bị loại khỏi `mean_latency_ms`/FPS của phiên bám, nhưng
# được đếm riêng ở `search_mean_ms`.
FROZEN_STATES = ("lost", "reacquiring")


def is_frozen(record: FrameRecord) -> bool:
    """True nếu frame này KHÔNG phát mask của VOS (đang tìm lại/đóng băng).

    Dùng để loại khỏi `mean_latency_ms`/FPS của phiên bám — nếu tính cả, FPS bị bóp méo. KHÔNG có
    nghĩa "không chạy model": `mask_thap`/`xac_minh_truot` vẫn chạy model rồi vứt kết quả và mang
    `latency_ms > 0` (chi phí đó vào `search_mean_ms`, không vào mean của phiên).
    """
    return record.state in FROZEN_STATES


class MetricsLogger:
    """Thu thập FrameRecord từng frame; xuất CSV + summary — thuần, test không cần model.

    `sampler` (tuỳ chọn, `src.resource_usage.ResourceSampler`): mỗi lần `log()` sẽ lấy 1 mẫu
    CPU/RAM/GPU → `summary()["resources"]`. Không truyền → summary **không đổi** (giữ nguyên
    hành vi cũ, mọi test cũ xanh).
    """

    def __init__(self, sampler=None):
        self.records = []
        # EMA diện tích ô cho cột chẩn đoán `bbox_area_ratio` (24-11). Một instance / một phiên.
        from src.bbox_area_watch import BboxAreaWatch

        self._area_watch = BboxAreaWatch()
        # Kích thước khung THẬT của phiên (`(h, w)`). Vì sao phải ghi: các ngưỡng cổng nghi tính
        # theo `0,25 × đường chéo` ⇒ 640×480 cho trần 200 px, còn 1280×720 cho 367 px. Scorer replay
        # đang GIẢ ĐỊNH 640×480 mà CSV không có cột nào nói khác ⇒ một phiên điện thoại sẽ được chấm
        # bằng ngưỡng 200 px trong im lặng (review độc lập 24-11, P1).
        self.frame_shape = None
        # Số lần khung ĐỔI kích thước giữa phiên. Repo có ca nguồn đổi độ phân giải
        # (`live_tracking` phát hiện lại kích thước khi frame đổi) ⇒ im lặng giữ shape đầu tiên là
        # ghi một nửa sự thật (review độc lập 24-11, P3).
        self.frame_shape_doi = 0
        self.sampler = sampler

    def note_frame_shape(self, shape) -> None:
        """Ghi kích thước khung; lần ĐỔI thứ hai trở đi chỉ đếm (`frame_shape_doi`)."""
        if shape is None:
            return
        shape = tuple(shape)
        if len(shape) < 2:
            return
        moi = [int(shape[0]), int(shape[1])]
        if self.frame_shape is None:
            self.frame_shape = moi
        elif moi != self.frame_shape:
            self.frame_shape_doi += 1

    def log(self, record: FrameRecord) -> None:
        """Nhận 1 bản ghi thêm vào phiên (thứ tự gọi = thứ tự frame).

        `bbox_area_ratio` được tính Ở ĐÂY để đường CLI (tuần tự + `--smooth`) có cùng cột và luật EMA
        chỉ tồn tại ở MỘT chỗ. **Worker web KHÔNG dựng `MetricsLogger`** (nó ghi `status.json` +
        `drift_samples.csv`/`shown.csv`) ⇒ đừng đọc "không thấy cột" thành "chưa đo" trên artifact web
        (P2 review 24-11).
        """
        # Luôn TIẾN EMA, kể cả khi record đã có sẵn ratio (nhánh replay) — nếu chỉ cập nhật khi `None`
        # thì các frame sau lệch mốc (P3 review 24-11).
        ti_le = self._area_watch.update(record.bbox_w, record.bbox_h)
        if record.bbox_area_ratio is None:
            record.bbox_area_ratio = ti_le
        self.records.append(record)
        if self.sampler is not None:
            self.sampler.sample()

    def summary(self) -> dict:
        """Thống kê tổng hợp: mean/p95 latency, FPS hiệu dụng, số/tỷ lệ mất dấu (+ tài nguyên)."""
        data = self._summary_core()
        if self.sampler is not None:
            data["resources"] = self.sampler.stats()
        return data

    def _summary_core(self) -> dict:
        """Phần thống kê thuần từ records (không phụ thuộc sampler → test được độc lập)."""
        if not self.records:
            return {
                "total_frames": 0,
                # `mean_latency_ms` giữ `0,0` vì `effective_fps = 1000/mean` là hợp đồng cũ (đổi nó
                # phải sửa API/web/báo cáo) — nhưng đi kèm `mean_latency_ms_n = 0` để không ai trích
                # "mean 0 ms" như một số đo được (ticket #32, P2 review 17-11).
                "mean_latency_ms": 0.0,
                "mean_latency_ms_n": 0,
                # `None` = CHƯA ĐO (không có frame nào đo được), khác `0,0` = đo được 0 ms.
                # `p95_latency_ms_n` là cỡ mẫu — thiếu nó thì người đọc artifact không biết
                # p95 dựa trên 1 frame hay 600 frame (ticket #32).
                "p95_latency_ms": None,
                "p95_latency_ms_n": 0,
                "effective_fps": 0.0,
                # `mean_score`/`lost_ratio` giữ `0,0` (KHÔNG `None`): `summary.json` là hợp đồng của
                # phiên — consumer cũ (`web/src/components/SummaryTable.tsx`, notebook Colab) đọc
                # thẳng số. `plot_metrics.summarize` trả `None` cho `lost_ratio` rỗng vì nó VẼ hình
                # (vẽ 0 thành cột thấp là nói "không mất dấu lần nào"). Hai encoding khác nhau là
                # CHỦ Ý; phân biệt "chưa đo" với "đo được 0" ở đây do `total_frames == 0` + `_n` của
                # từng số quyết định (P2 review 17-11, ticket #32).
                "mean_score": 0.0,
                "lost_count": 0,
                "lost_ratio": 0.0,
                "frozen_frames": 0,
                "reacquiring_frames": 0,
                "reacquired_count": 0,
                # 23-11-2026 (review độc lập, F2): frame ĐÓNG BĂNG bị loại khỏi `mean_latency_ms`
                # (`FROZEN_STATES`) ⇒ chi phí TÌM LẠI không nằm trong con số nào. Phiên
                # `demoip_1123-095901` in `mean 161,8 ms (n=93)` trong khi 160 bước tìm lại
                # (66 ms/bước) không được đếm ⇒ mọi tuyên bố "thêm probe có chậm không" KHÔNG kiểm được.
                # `None` = chưa có frame đóng băng nào (KHÁC `0` = đo được 0 ms).
                "search_mean_ms": None,
                "search_p95_ms": None,
                "search_n": 0,
            "search_khong_do_n": 0,
            }
        lost_count = sum(1 for r in self.records if is_lost(r))
        # Frame đóng băng KHÔNG phát mask của VOS. Gộp chúng vào mean sẽ làm FPS của phiên bám báo
        # sai (lỗi thật 22-10: 236 thay vì 311 ms). Lý do là "không phải bước bám", KHÔNG phải
        # "không gọi model" — từ 02-12 chúng mang chi phí thật và được đếm ở `search_mean_ms`.
        frozen = [r for r in self.records if is_frozen(r)]
        measured = [r for r in self.records if not is_frozen(r)]
        latencies = np.array([r.latency_ms for r in measured], dtype=float)
        # Chi phí TÌM LẠI: latency của chính các frame bị loại khỏi `mean` — tách riêng để
        # "thêm bước thử ứng viên có làm chậm phiên không" trả lời được bằng artifact.
        #
        # P1 review độc lập 23-11: CHỈ lấy frame có `latency_ms > 0` (tức bước tìm THẬT SỰ chạy).
        # Gộp 0,0 vào đây làm `search_mean_ms` bị PHA LOÃNG: càng thêm cờ nghi (⇒ càng nhiều frame
        # bail-out) thì "chi phí tìm lại" càng **giảm** — đúng chiều ngược của sự thật. Số frame đóng
        # băng mà KHÔNG đo được đếm riêng ở `search_khong_do_n` (bẫy "0/None ≠ đã đo").
        #
        # 02-12: `_abandon_reacquire` NAY mang chi phí thật (`engine.start()` ~75-97 ms bị vứt, hoặc
        # `engine.process()` của frame xác minh trượt) ⇒ `latency_ms = 0` chỉ còn nghĩa "KHÔNG gọi
        # model" cho `_auto_recover` + bước nghỉ `nghi_goi_lai`. Hệ quả khi ĐỌC số: `search_mean_ms`
        # của phiên `--reid` trước 02-12 **không so được** với sau 02-12 (trước đó nó loại đúng
        # những frame đắt nhất), và `search_khong_do_n` tụt theo.
        frozen_do = [r for r in frozen if r.latency_ms and r.latency_ms > 0.0]
        search_lat = np.array([r.latency_ms for r in frozen_do], dtype=float)
        if latencies.size == 0:
            mean_ms, p95_ms = 0.0, None
        else:
            mean_ms = float(np.mean(latencies))
            p95_ms = float(np.percentile(latencies, 95))
        if search_lat.size == 0:
            search_mean, search_p95 = None, None
        else:
            search_mean = float(np.mean(search_lat))
            search_p95 = float(np.percentile(search_lat, 95))
        return {
            "total_frames": len(self.records),
            "mean_latency_ms": mean_ms,
            "mean_latency_ms_n": int(latencies.size),
            "p95_latency_ms": p95_ms,
            "p95_latency_ms_n": int(latencies.size),
            "effective_fps": 1000.0 / mean_ms if mean_ms > 0 else 0.0,
            "mean_score": float(np.mean([r.score for r in self.records])),
            "lost_count": lost_count,
            "lost_ratio": lost_count / len(self.records),
            "frozen_frames": len(frozen),
            "reacquiring_frames": sum(1 for r in self.records if r.state == "reacquiring"),
            "reacquired_count": sum(1 for r in self.records if r.reacquired),
            "search_khong_do_n": len(frozen) - int(search_lat.size),
            "search_mean_ms": search_mean,
            "search_p95_ms": search_p95,
            "search_n": int(search_lat.size),
        }

    def write_csv(self, path: str) -> str:
        """Ghi CSV từng frame — cột tâm trống khi mất dấu (không vẽ điểm rác)."""
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(CSV_HEADER)
            for r in self.records:
                cx, cy = (r.center[0], r.center[1]) if r.center is not None else ("", "")
                writer.writerow([
                    r.frame_idx,
                    # TRỐNG = chưa khai (cùng luật `track_cos`); KHÔNG ghi 0 vì 0 là mốc hợp lệ.
                    f"{float(r.ts_ms):.1f}" if r.ts_ms is not None else "",
                    f"{float(r.latency_ms):.1f}", f"{float(r.score):.6g}",
                    cx, cy, 1 if is_lost(r) else 0,
                    r.state if r.state is not None else "",
                    f"{float(r.reid_score):.6g}" if r.reid_score is not None else "",
                    (1 if r.reacquired else 0) if r.reacquired is not None else "",
                    f"{float(r.ncc):.6g}" if r.ncc is not None else "",
                    (1 if r.vetoed else 0) if r.vetoed is not None else "",
                    r.bbox_w if r.bbox_w is not None else "",
                    r.bbox_h if r.bbox_h is not None else "",
                    r.mask_area if r.mask_area is not None else "",
                    f"{float(r.track_cos):.6g}" if r.track_cos is not None else "",
                    "" if r.nghi_doi_tuong is None else (1 if r.nghi_doi_tuong else 0),
                    # `verify_cos`: TRỐNG = chưa chấm (không phải 0) — cùng luật với `track_cos`.
                    f"{float(r.verify_cos):.6g}" if r.verify_cos is not None else "",
                    f"{float(r.cos_truoc_cong):.6g}" if r.cos_truoc_cong is not None else "",
                    "" if r.cand_n is None else str(int(r.cand_n)),
                    "" if r.cand_sinh_n is None else str(int(r.cand_sinh_n)),
                    "" if r.cand_ncc_loai is None else str(int(r.cand_ncc_loai)),
                    # TRỐNG = chưa đo, không phải 0 (ô rỗng hoặc ô < 8×8 px).
                    f"{float(r.bbox_area_ratio):.3f}" if r.bbox_area_ratio is not None else "",
                    f"{self._area_watch.ema:.0f}" if self._area_watch.ema else "",
                    self._area_watch.n or "",
                    "" if r.bam_mat is None else (1 if r.bam_mat else 0),
                    # Nguyên liệu cổng MẶT: TRỐNG = bước đó không chấm (cùng luật `track_cos`) —
                    # `0.0` nghĩa là "đã chấm và không có mặt trong ô", khác hẳn "không chấm".
                    f"{float(r.mat_phu):.4f}" if r.mat_phu is not None else "",
                    f"{float(r.mat_chua):.4f}" if r.mat_chua is not None else "",
                    "" if r.mat_tam is None else (1 if r.mat_tam else 0),
                    "" if r.mat_n is None else str(int(r.mat_n)),
                    # 30-11: `1` = bước này YuNet DÒ THẬT; `0` = dùng lại danh sách mặt của bước trước
                    # (`moi_buoc = 2`) ⇒ `mat_*` là số DÁN LẠI, không phải phép đo của frame này.
                    # TRỐNG = bước đó cổng không chấm. Chấm offline phải lọc theo cột này.
                    "" if r.mat_moi is None else (1 if r.mat_moi else 0),
                    # Lần suy luận sinh ra số liệu của dòng: đúng cho 27 cột lấy từ `StampedResult`
                    # (`bam_mat`, `mat_*`, 9 cột re-ID…). Ba cột `bbox_area_*` thì tính ngay trong
                    # `MetricsLogger.log()` từ `bbox_w/h` của chính dòng; `nghi_doi_tuong` do vòng HIỂN THỊ.
                    "" if r.buoc_seq is None else str(int(r.buoc_seq)),
                    # 02-12: lý do quyết định (TRỐNG = frame không đi qua vòng tìm lại). Đặt ở CUỐI
                    # cùng luật `bbox_area_ratio`/`bam_mat`: CSV cũ vẫn đọc được bằng `DictReader`,
                    # thứ tự cột không lệch với dòng dữ liệu.
                    r.ly_do if r.ly_do is not None else "",
                ])
        return str(path)

    def write_summary_json(self, path: str, extra: Optional[dict] = None) -> str:
        """Đổ summary ra JSON (báo cáo đọc lại/pandas).

        `extra`: field của **nhịp phát / độ dài video** (ticket #44 — `wall_s`, `display_fps_mean`,
        `frames_written`, `video_s`, `ti_le_thoi_luong`). Vì sao phải nằm TRONG summary: bug "video
        ngắn hơn thực 1,48×" sống nhiều tuần vì **không file artifact nào** chứa số về nhịp phát —
        phải mở mp4 bằng ffprobe mới biết. Chỉ THÊM key, không đổi key cũ (summary là hợp đồng của
        `web/` + notebook Colab).
        """
        data = self.summary()
        if extra:
            data.update({k: v for k, v in extra.items() if k not in data})
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return str(path)


# ---------------------------------------------------------------------------
# Provenance lần đo — `{tag}_run_info.json` (khớp whitelist `!data/*_run_info.json`)
# ---------------------------------------------------------------------------

def run_info_path_for(metrics_csv: Optional[str] = None,
                      metrics_summary: Optional[str] = None) -> Optional[str]:
    """Suy đường dẫn run_info từ file metrics: `X_summary.json`/`X_metrics.csv` → `X_run_info.json`.

    Ưu tiên summary (cùng tag với CSV), không có file nào → None (không bật metrics ⇒ không ghi).
    Giữ nguyên kiểu phân cách của đường dẫn đầu vào (chạy đúng trên Windows lẫn Linux).
    """
    path = metrics_summary or metrics_csv
    if not path:
        return None
    path = str(path)
    for suffix in ("_summary.json", "_metrics.csv"):
        if path.endswith(suffix):
            return path[: -len(suffix)] + "_run_info.json"
    # Tên không theo quy ước → bỏ đuôi file, gắn hậu tố
    root, _ext = os.path.splitext(path)
    return root + "_run_info.json"


def write_run_info(path: str, timestamp: Optional[str] = None, **fields) -> str:
    """Ghi `{tag}_run_info.json`: nguồn/config/git_rev của lần đo → lần đo THẤT BẠI tự giải thích được.

    Nhờ file này, vài tuần sau mở lại báo cáo: so `git_rev` với `git log -1` hiện tại — giống
    nhau = số liệu còn đúng; khác = đã sửa code, cần chạy lại. `timestamp` tự thêm nếu không truyền.
    Tự tạo thư mục cha. Trả lại đường dẫn đã ghi.
    """
    info = {"timestamp": timestamp or datetime.datetime.now().isoformat(timespec="seconds")}
    info.update(fields)
    parent = os.path.dirname(str(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    return str(path)