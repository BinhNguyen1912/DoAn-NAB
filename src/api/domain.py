"""
Miền nghiệp vụ (domain) — trạng thái job, thực thể, quy tắc chuyển trạng thái, lỗi miền.

Chức năng: định nghĩa "job là gì" và "được phép làm gì" mà KHÔNG biết gì về HTTP,
           filesystem, subprocess hay OpenCV.
Input  : trạng thái + số liệu thô từ tầng ngoài.
Output : enum/dataclass/lỗi miền dùng chung cho service và routes.
Lưu ý  : mọi phụ thuộc ở đây phải là stdlib. Nếu cần import fastapi/cv2/numpy → SAI TẦNG.
"""

from dataclasses import dataclass
from enum import Enum


class JobState(str, Enum):
    """Vòng đời một job xử lý video.

    uploaded → queued → running → done
                            └──→ error
    """

    UPLOADED = "uploaded"
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"


class LiveState(str, Enum):
    """Trạng thái của một phiên phát trực tiếp."""

    STOPPED = "stopped"
    LOADING = "loading"      # đang mở nguồn/nạp model — KHÔNG phải lỗi, KHÔNG phải đang chạy
    RUNNING = "running"
    ERROR = "error"


# Trạng thái đang chiếm tài nguyên (không cho chọn lại/xoá)
ACTIVE_STATES = frozenset({JobState.QUEUED, JobState.RUNNING})

# --------------------------------------------------------------------------- lỗi miền


class DomainError(Exception):
    """Gốc của mọi lỗi nghiệp vụ — tầng HTTP tự ánh xạ sang mã trạng thái."""


class JobNotFound(DomainError):
    """Không có job với id này."""


class JobConflict(DomainError):
    """Thao tác không hợp lệ với trạng thái hiện tại (đang chạy / đã xong)."""


class InvalidBBox(DomainError):
    """Ô chọn không hợp lệ (rỗng hoặc vượt ra ngoài khung hình)."""


class UnsupportedMedia(DomainError):
    """Định dạng video không được hỗ trợ."""


class PayloadTooLarge(DomainError):
    """Video vượt quá giới hạn dung lượng."""


class LiveBusy(DomainError):
    """Đang mở một phiên live khác (POST /api/live/start đồng thời) → 409, không chờ 240 s."""


class SourceUnavailable(DomainError):
    """Không mở được nguồn frame live (webcam bận, RTSP sai địa chỉ, file không tồn tại)."""


class RunnerStartFailed(DomainError):
    """Không khởi chạy được tiến trình pipeline."""


# --------------------------------------------------------------------------- thực thể


@dataclass(frozen=True)
class Job:
    """Một yêu cầu xử lý video (bất biến — sửa bằng cách tạo bản mới qua store)."""

    job_id: str
    created_at: str
    original_name: str
    params: dict
    bbox: tuple[int, int, int, int] | None = None


@dataclass(frozen=True)
class JobStatus:
    """Trạng thái quan sát được của job tại một thời điểm."""

    state: JobState
    progress: int = 0
    message: str = ""
    updated_at: float = 0.0


@dataclass(frozen=True)
class LiveStatus:
    """Trạng thái quan sát được của phiên phát trực tiếp."""

    state: LiveState
    source: str = ""
    # Thiết bị model THẬT SỰ chạy (`cpu` | `cuda`) do worker báo. `""` = chưa biết (chế độ raw, hoặc
    # nguồn không phải worker). Không đổi `""` thành `"cpu"`: đó sẽ là một lời khẳng định sai.
    device: str = ""
    frames: int = 0
    measured_fps: float = 0.0
    display_fps: float = 0.0    # FPS PHÁT do CHÍNH worker đo (nguồn gốc của mọi con số trong báo cáo)
    mask_fps: float = 0.0       # nhịp MASK MỚI (số lần model thật sự chạy/giây)
    # IoU trung bình giữa hai mask liên tiếp (1,0 = không nhấp nháy). `None` = CHƯA ĐO;
    # `stability_n` = số mẫu của cửa sổ (0 ⇒ None). Đừng đổi `None` thành 0 (AGENTS §6).
    stability: float | None = None
    stability_n: int = 0
    latency_ms: float = 0.0     # độ trễ suy luận gần nhất
    empty_runs: int = 0         # số lần model trả mask RỖNG (mất dấu thật) — TRỌN ĐỜI phiên
    empty_frac_window: float | None = None  # tỉ lệ mất dấu trong 200 lần VOS gần nhất (None = chưa đủ)
    empty_window_n: int = 0     # số mẫu của cửa sổ đó (0 ⇒ chưa có số)
    # `drift_p05` = phân vị 5 % của IoU(ô bao đã phát, ô bao VOS sửa lại) trên TỐI ĐA 200 mẫu drift
    # gần nhất (mẫu bị bỏ khi VOS trả hộp suy biến ⇒ `drift_n` có thể < `vos_runs`). Đây là **độ tự
    # nhất quán**, KHÔNG phải độ chính xác (AGENTS §6). `drift_n` < 30 ⇒ None.
    drift_p05: float | None = None
    drift_n: int = 0
    # Tuổi dữ liệu ảnh của mask đang hiển thị (ms) + p95 của cửa sổ; `None` = CHƯA ĐO.
    mask_age_total_ms: float | None = None
    mask_age_p95: float | None = None
    age_n: int = 0
    # Cấu hình YÊU CẦU vs HIỆU LỰC (15-11): `cau_hinh_lech` = danh sách khoá model chạy KHÁC yêu cầu;
    # `image_size_hieu_luc` = độ phân giải model THẬT SỰ dùng. Ba trạng thái: `None` = CHƯA BIẾT (worker
    # bản cũ), `()` = không khoá nào lệch nhưng `image_size_hieu_luc is None` ⇒ vẫn có thể **chưa kiểm
    # được**, có phần tử = LỆCH thật. Cấm đọc `()` thành "đã kiểm và khớp" (AGENTS §6).
    cau_hinh_lech: tuple[str, ...] | None = None
    image_size_hieu_luc: int | None = None
    # Cờ phán quyết chất lượng bám (ticket #14): `ok | model_lost | drift_trend | not_measured` +
    # lý do + `p05` của CỬA SỔ RIÊNG (`cua_so`, mặc định 30 mẫu — KHÁC `drift_p05` ở trên dùng 200
    # mẫu) + `empty_frac` của cùng cửa sổ đó. `None` = worker bản cũ CHƯA có cờ (KHÔNG đọc là "ok").
    suc_khoe: dict | None = None
    suc_khoe_cau: str | None = None
    # "Có bằng chứng về vật" (plan 21-11 P4): `state` chỉ nói tiến trình (running), KHÔNG nói được
    # hệ đang bám hay đang bịa ô. Ba trạng thái: `"tracking"` | `"no_evidence"` | `None` = CHƯA BIẾT
    # (worker bản cũ / frame đầu) — cấm đọc `None` thành "đang bám".
    bam: str | None = None
    bam_ly_do: str | None = None
    bam_no_evidence_n: int = 0
    # Cổng nhảy CÓ NHỚ (21-11): `True` = worker ĐANG nghi đã bám sang đối tượng khác. Từ 23-11 (ticket
    # #45) worker không ẩn nữa mà VẼ ô NÉT ĐỨT + nhãn "NGHI" (không tô mask).
    # UI phải hiện banner + nút "vẫn đúng" (`POST /api/live/confirm`), KHÔNG được im lặng.
    nghi_doi_tuong: bool = False
    nghi_doi_tuong_n: int = 0
    # 24-11: trạng thái THỨ BA — "đã bám ổn định lại nhưng CHƯA ai xác nhận". `bam` vẫn là
    # `"tracking"` (VẪN vẽ) ở CẢ hai ca ⇒ không suy ra được từ `bam`, phải có field riêng.
    # REVIEW 24-11 (P0): thiếu field ở `domain`/`schemas`/`live.status()`/`telemetry()` thì
    # `status.json` của worker có mà **API vứt đi** ⇒ banner+nút trên web không bao giờ hiện mà test
    # vẫn xanh (đúng bẫy "trường số liệu mới chết trong adapter", `src/api/live.py`).
    chua_xac_minh: bool = False
    chua_xac_minh_n: int = 0
    # 28-11: cổng MẶT (`src/face_guard.CongMat`) — vùng đang bám là KHUÔN MẶT người trong khi ô
    # CHỌN không phải mặt ⇒ worker KHÔNG chiếu mask/ô/quỹ đạo. Phải là field RIÊNG: `bam` vẫn là
    # `"tracking"` (vẫn có bằng chứng) ở cả hai ca, nên nếu không có cờ này thì UI in "đang bám"
    # trong khi màn hình trống — đúng kiểu im lặng đã bị bắt ngày 24-11 (`chua_xac_minh`).
    bam_mat: bool = False
    bam_mat_n: int = 0
    # 28-11 (review độc lập, P2): `True` = cổng MẶT đã bị TẮT vì ô CHỌN phủ một khuôn mặt (người
    # dùng cố ý bám mặt) ⇒ `bam_mat_n = 0` KHÔNG có nghĩa "chưa gặp mặt". `cong_mat_ms` = chi phí
    # cổng của bước VOS gần nhất (`None` = cổng tắt/chưa chấm) — cần để so `post_ms`/`vos_fps`
    # giữa phiên CÓ và KHÔNG có cổng.
    cong_mat_tat_do_o_chon: bool = False
    cong_mat_ms: float | None = None
    message: str = ""


@dataclass(frozen=True)
class LiveTelemetry:
    """Số liệu chi tiết do nguồn live báo về (worker ghi ra status.json)."""

    display_fps: float = 0.0
    mask_fps: float = 0.0
    # Thiết bị model chạy (`cpu` | `cuda`); `""` = status.json không có khoá này (worker bản cũ).
    device: str = ""
    stability: float | None = None
    stability_n: int = 0
    latency_ms: float = 0.0
    lk_ms: float = 0.0
    empty_runs: int = 0
    empty_frac_window: float | None = None
    empty_window_n: int = 0
    drift_p05: float | None = None
    drift_n: int = 0
    # Tuổi dữ liệu ảnh người xem đang thấy: `mask_age_total_ms` = queue + pre + vos + post + age của
    # MẪU CUỐI (số đúng để nói "mask cũ bao nhiêu"), `mask_age_p95` = phân vị 95 trên cửa sổ
    # (`age_n` mẫu; 0 ⇒ chưa đo, KHÔNG phải "0 ms").
    mask_age_total_ms: float | None = None
    mask_age_p95: float | None = None
    age_n: int = 0
    # Xem `LiveStatus.cau_hinh_lech`. `None` = CHƯA BIẾT (worker bản cũ / khoá null); `()` = không khoá
    # nào lệch (kèm `image_size_hieu_luc is None` thì vẫn là "chưa kiểm được"). `image_size_hieu_luc` đi
    # kèm để UI nói được "model đang chạy 1024 px".
    cau_hinh_lech: tuple[str, ...] | None = None
    image_size_hieu_luc: int | None = None
    # Xem `LiveStatus.suc_khoe`. `None` = status.json không có khoá (worker bản cũ) — KHÔNG phải "ok".
    suc_khoe: dict | None = None
    suc_khoe_cau: str | None = None
    # Xem `LiveStatus.bam`. `None` = status.json KHÔNG có khoá (worker bản cũ) — KHÔNG phải "tracking".
    bam: str | None = None
    bam_ly_do: str | None = None
    bam_no_evidence_n: int = 0
    nghi_doi_tuong: bool = False
    nghi_doi_tuong_n: int = 0
    # Xem `LiveStatus.chua_xac_minh` (24-11).
    chua_xac_minh: bool = False
    chua_xac_minh_n: int = 0
    # Xem `LiveStatus.bam_mat` (28-11). Khoá VẮNG MẶT trong `status.json` = worker bản cũ (không có
    # cổng MẶT) ⇒ `False`/`0` là đúng sự thật, không phải "chưa đo".
    bam_mat: bool = False
    bam_mat_n: int = 0
    # 28-11 (review độc lập, P2) — xem `LiveStatus.cong_mat_tat_do_o_chon`/`cong_mat_ms`.
    cong_mat_tat_do_o_chon: bool = False
    cong_mat_ms: float | None = None


@dataclass(frozen=True)
class SourceHealth:
    """Kết quả kiểm tra sức sống của nguồn live: **None = khoẻ**, có giá trị = nguồn đã dừng/hỏng.

    Vì sao cần: sau `start()`, worker có thể chết mà API không biết (frame.jpg đứng yên) ⇒ UI vẫn
    báo `running` với số liệu cũ. `state` cho biết nên báo `error` (chết/hỏng) hay `stopped`
    (nguồn kết thúc bình thường — hết video, `stop_after_frames`).
    """

    state: LiveState
    message: str = ""


@dataclass(frozen=True)
class JobView:
    """Tổng hợp để tầng HTTP trả cho client (job + trạng thái + artifact + số liệu)."""

    job: Job
    status: JobStatus
    artifacts: dict
    summary: dict | None = None


# --------------------------------------------------------------------------- quy tắc


def parse_state(value: str | None) -> JobState:
    """Chuyển chuỗi (đọc từ JSON) thành JobState; giá trị lạ → UPLOADED (an toàn, không nổ)."""
    try:
        return JobState(value)
    except (ValueError, TypeError):
        return JobState.UPLOADED


def clamp_percent(value: int | float) -> int:
    """Ép phần trăm về khoảng 0..100."""
    return max(0, min(100, int(round(value))))


def progress_percent(frames: int, total: int | None) -> int | None:
    """Tính % từ số frame đã xử lý.

    Output: None khi chưa biết tổng (webcam/stream) — caller tự quyết định dùng giá trị nào.
    Lưu ý : chặn ở 99% khi đang chạy; chỉ tầng gọi mới được đặt 100 (khi đã có file kết quả).
    """
    if not total or total <= 0:
        return None
    return max(0, min(99, int(round(max(0, int(frames)) * 100.0 / int(total)))))


def can_select(status: JobStatus) -> bool:
    """Chỉ cho chọn đối tượng khi job chưa chạy và chưa xong."""
    return status.state not in ACTIVE_STATES and status.state is not JobState.DONE


def assert_bbox_inside(bbox: tuple[int, int, int, int], size: tuple[int, int] | None) -> None:
    """Kiểm tra ô chọn nằm trong khung hình; size=None (không đọc được video) thì bỏ qua."""
    x, y, w, h = bbox
    if w <= 0 or h <= 0 or x < 0 or y < 0:
        raise InvalidBBox("ô chọn phải có kích thước dương và toạ độ không âm")
    if size is None:
        return
    width, height = size
    if x >= width or y >= height or x + w > width or y + h > height:
        raise InvalidBBox(f"ô chọn vượt ra ngoài khung {width}x{height}")
