"""
Nguồn frame LIVE có BÁM ĐỐI TƯỢNG: chạy worker model ở tiến trình riêng, đọc frame qua /dev/shm.

Chức năng: hiện thực `FrameSource` nhưng frame do `tools/live_worker.py` sinh ra (đã vẽ mask +
           ô bao + quỹ đạo). API chỉ đọc file `frame.jpg` mới nhất → **không cần import torch**.
Input  : source (0 | rtsp:// | http://snapshot | đường dẫn video), bbox (tuỳ chọn), image_size.
Output : bytes JPEG của frame đã overlay; file trạng thái nằm cùng thư mục.
Lưu ý  : thư mục mặc định là `/dev/shm/doan-live` (tmpfs) — ghi 15–30 ảnh/giây lên /mnt/d (9p)
         sẽ chậm và tạo rác; đổi bằng biến môi trường DOAN_LIVE_DIR.
         Worker nạp model 20–60 s trước khi có frame đầu ⇒ `start()` phải chờ (startup_timeout)
         và kiểm tra `status.json` để báo lỗi sớm thay vì treo.
"""

import logging
import os
import shutil
import signal
import time
from pathlib import Path

from src.api.domain import LiveState, LiveTelemetry, SourceHealth, SourceUnavailable
from src.api.ports import FrameSource
from src.live_tracking import (BBOX_NAME, CONFIRM_NAME, FRAME_NAME, PID_NAME, STATE_ERROR,
                               STATE_STOPPED, STATUS_NAME, write_json_atomic)
from src.proc_pid import is_live_worker_for, pid_con_song, read_cmdline as _read_cmdline_impl
from src.proc_pid import read_pid as _read_pid_impl
from src.worker import LOG_NAME, REPO_ROOT, build_live_worker_command, start as start_process

from src.url_safe import an_userinfo

logger = logging.getLogger("doan.api.worker_source")

DEFAULT_LIVE_DIR = "/dev/shm/doan-live"
LIVE_DIR_ENV = "DOAN_LIVE_DIR"
# `frame.jpg` đứng bao lâu thì coi là TREO (chỉ dùng cho ca "tiến trình còn sống nhưng đứng im"):
# **15 s**, không phải 2 s. Vì sao: nhịp ghi frame HỢP LỆ có thể rất chậm — `engine.start()` chạy
# inline trước frame tracking đầu tiên (`live_tracking.py:348`), `--vos-every 1` tắt nội suy LK nên
# nhịp ghi = nhịp model, và `image_size 1024` ≈ 4 s/frame (README). Ngưỡng 2 s sẽ giết phiên KHOẺ.
# Còn ca `kill -9` (ca cần ≤ 2 s) được bắt bằng `proc.poll()`, không phụ thuộc hằng số này.
FRAME_STALE_S = 15.0
# Nhưng nếu worker tự báo độ trễ model (`vos_ms`) thì ngưỡng phải co theo: 4 × độ trễ gần nhất.
# (worker đang chạy 4 s/frame mà 15 s không có frame mới = đã lỡ 4 frame ⇒ mới đáng ngờ).
FRAME_STALE_CYCLES = 4
# Trần: một mẫu `vos_ms` bất thường (model khựng 60 s) không được nới ngưỡng lên 4 phút — quá lâu
# để phát hiện treo thật. 120 s là mức "chắc chắn treo" cho đồ án.
FRAME_STALE_MAX_S = 120.0

# Dọn worker cũ: chờ SIGTERM rồi SIGKILL, và **chờ tới khi nó chết thật** sau SIGKILL.
# Thiếu bước chờ cuối cùng ⇒ hàm trả về khi tiến trình còn sống nửa nhịp, test `proc.poll()`
# chập chờn khi máy đang tải (bắt được ở lần chạy full suite 08-11).
TERM_WAIT_S = 2.0
KILL_WAIT_S = 1.0

# File do adapter quản lý trong thư mục live (dọn trước mỗi phiên để không đọc nhầm của phiên cũ)
_OWNED_FILES = (FRAME_NAME, STATUS_NAME, BBOX_NAME, PID_NAME, "status.json.tmp",
                "frame.jpg.tmp", LOG_NAME)


def live_dir() -> Path:
    """Thư mục chia sẻ giữa worker và API (mặc định tmpfs, đổi bằng DOAN_LIVE_DIR)."""
    override = os.environ.get(LIVE_DIR_ENV)
    if override:
        return Path(override)
    return Path(DEFAULT_LIVE_DIR) if Path("/dev/shm").is_dir() else Path(REPO_ROOT) / "data" / "live"


class WorkerFrameSource(FrameSource):
    """Frame có bám đối tượng: worker chạy model, adapter chỉ đọc file mới nhất."""

    def __init__(self, source: str, *, bbox=None, points=None, labels=None,
                 image_size: int | None = None,
                 max_fps: float = 30.0, vos_every: int | None = None,
                 mask_smoothing: float | None = None, device: str | None = None,
                 out_dir=None,
                 python_exe: str | None = None, startup_timeout: float = 240.0) -> None:
        self._source = str(source)
        self._bbox = tuple(int(v) for v in bbox) if bbox else None
        self._points = points
        self._labels = labels
        self._image_size = image_size
        self._max_fps = max_fps
        self._vos_every = vos_every
        self._mask_smoothing = mask_smoothing
        # `None` = để worker dùng mặc định `cpu`; `"cuda"` = chạy model trên GPU (Colab/NVIDIA).
        # API không có torch nên KHÔNG kiểm CUDA ở đây — worker kiểm rồi báo `state=error` kèm lý do.
        self._device = device
        self._out = Path(out_dir) if out_dir is not None else live_dir()
        self._python = python_exe
        self._startup_timeout = startup_timeout
        self._proc = None
        self._log = self._out / LOG_NAME

    # ------------------------------------------------------------------ FrameSource

    def start(self) -> None:
        self._prepare_dir()
        if self._bbox is not None:
            self._write_bbox(self._bbox, points=self._points, labels=self._labels)

        argv = build_live_worker_command(
            self._source, self._out, image_size=self._image_size,
            max_fps=self._max_fps, vos_every=self._vos_every,
            mask_smoothing=self._mask_smoothing, device=self._device,
            # 28-11: đường WEB bật cổng MẶT tường minh. Worker mặc định TẮT để script đo (spawn
            # thẳng `tools/live_worker.py`) giữ nguyên hành vi trước 28-11 — xem
            # `LiveTrackConfig.cong_mat`.
            cong_mat=True,
            python_exe=self._python, repo_root=REPO_ROOT,
        )
        self._proc = start_process(argv, log_path=self._log, cwd=REPO_ROOT)
        try:
            (self._out / PID_NAME).write_text(str(self._proc.pid), encoding="utf-8")
        except OSError:                              # không ghi được pidfile thì vẫn chạy
            logger.warning("không ghi được %s", PID_NAME)
        self._wait_first_frame()

    def read_jpeg(self):
        try:
            return (self._out / FRAME_NAME).read_bytes()
        except OSError:
            return None

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:                              # worker chạy trong session riêng → dừng cả nhóm
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:                 # noqa: BLE001 — không được treo khi dọn dẹp
            proc.kill()
        finally:
            # Chỉ xoá pidfile NẾU nó vẫn là của mình: `stop()` có thể chạy sau khi phiên mới đã
            # spawn worker và ghi pidfile mới (watchdog đóng nguồn trong luồng riêng) ⇒ xoá mù
            # sẽ làm mất pidfile của phiên mới, và lần `uvicorn --reload` sau không reap được
            # worker mồ côi (bug đã sửa ở PR vòng đời 08-11).
            pidfile = self._out / PID_NAME
            if _read_pid(pidfile) == proc.pid:
                pidfile.unlink(missing_ok=True)

    @property
    def label(self) -> str:
        # Che `user:pass@` (ticket 29): nhãn này đi thẳng ra `/api/live/status` (`source`) nên credential
        # của `rtsp://user:pass@host/s` từng hiện trong trình duyệt.
        return f"bám-đối-tượng:{an_userinfo(str(self._source))}"

    # ------------------------------------------------------------------ LiveTelemetrySource

    def telemetry(self) -> LiveTelemetry:
        """Số liệu worker ghi ra status.json: nhịp mask thật + độ ổn định + độ trễ.

        Vì sao cần: FPS phát (30) không nói gì về việc **mask có mới hay không** — worker chạy
        model ~8,5 lần/giây và nội suy phần còn lại. UI phải hiện đúng hai con số này.
        """
        status = _read_status(self._out / STATUS_NAME)
        return LiveTelemetry(
            display_fps=float(status.get("measured_fps") or 0.0),
            mask_fps=float(status.get("vos_fps") or 0.0),
            # `""` = status.json KHÔNG có khoá `device` (worker bản cũ) ⇒ UI ẩn dòng thiết bị, thay
            # vì in "cpu" — một lời khẳng định sai (ticket 21).
            device=str(status.get("device") or ""),
            # `None` = CHƯA ĐO (khác `0,0` = đo được 0 / đang mất dấu) — ticket 18.
            stability=_so_hoac_none(status.get("stability")),
            stability_n=int(status.get("stability_n") or 0),
            latency_ms=float(status.get("vos_ms") or 0.0),
            lk_ms=float(status.get("lk_ms") or 0.0),
            empty_runs=int(status.get("empty_runs") or 0),
            # `None` phải giữ nguyên `None`: `float(... or 0.0)` biến "chưa đo" thành "đo được 0"
            # (AGENTS §6 — bẫy đã gặp 3 lần trong repo).
            empty_frac_window=_so_hoac_none(status.get("empty_frac_window")),
            empty_window_n=int(status.get("empty_window_n") or 0),
            drift_p05=_so_hoac_none(status.get("drift_iou_p05")),
            drift_n=int(status.get("drift_n") or 0),
            # Tuổi dữ liệu ảnh: `None` giữ nguyên "chưa đo" (worker bản cũ chưa ghi khoá này) —
            # `float(... or 0.0)` sẽ biến chưa-đo thành "0 ms" = "mask tươi tuyệt đối" (AGENTS §6).
            mask_age_total_ms=_so_hoac_none(status.get("mask_age_total_ms")),
            mask_age_p95=_so_hoac_none(status.get("mask_age_p95")),
            age_n=int(status.get("age_n") or 0),
            # Cấu hình lệch (15-11): khoá VẮNG MẶT ⇒ `None` = CHƯA BIẾT (worker bản cũ), khác `()` =
            # "đã kiểm và khớp". Đổi vắng mặt thành `()` sẽ biến "không biết" thành "khớp" — đúng bẫy
            # `None` vs `0` của AGENTS §6.
            cau_hinh_lech=_lech_cau_hinh(status),
            image_size_hieu_luc=_so_nguyen_hoac_none(_gia_tri_cau_hinh(status,
                                                                         "image_size_hieu_luc")),
            # Khoá VẮNG MẶT ⇒ `None` = worker bản cũ CHƯA có cờ (ticket #14) — đổi thành `{"co":"ok"}`
            # là biến "chưa đo" thành "chất lượng tốt" (bẫy `None` vs `0`, AGENTS §6).
            suc_khoe=_dict_hoac_none(status.get("suc_khoe")),
            suc_khoe_cau=_chuoi_hoac_none(status.get("suc_khoe_cau")),
            # Khoá VẮNG MẶT ⇒ `None` (worker bản cũ) — đổi thành "tracking" là khẳng định bừa.
            bam=_chuoi_hoac_none(status.get("bam")),
            bam_ly_do=_chuoi_hoac_none(status.get("bam_ly_do")),
            bam_no_evidence_n=int(status.get("bam_no_evidence_n") or 0),
            # 21-11: `True` = worker đang nghi đổi đối tượng. Từ 23-11 (#45) là VẼ ô nét đứt,
            # không phải ẩn. Khoá vắng mặt (worker bản
            # cũ) ⇒ `False` — an toàn vì khi đó worker cũng không ẩn gì.
            nghi_doi_tuong=bool(status.get("nghi_doi_tuong")),
            nghi_doi_tuong_n=int(status.get("nghi_doi_tuong_n") or 0),
            # 24-11 (review P0): khoá VẮNG MẶT ⇒ `False`/`0` — an toàn vì worker bản cũ cũng không
            # hạ mức (nó ẩn sạch khi nghi, và `nghi_doi_tuong` đã nói điều đó).
            chua_xac_minh=bool(status.get("chua_xac_minh")),
            chua_xac_minh_n=int(status.get("chua_xac_minh_n") or 0),
            # 28-11: cổng MẶT. Khoá VẮNG MẶT ⇒ `False`/`0` — đúng sự thật, vì worker bản cũ KHÔNG
            # có cổng nên cũng không ẩn gì.
            bam_mat=bool(status.get("bam_mat")),
            bam_mat_n=int(status.get("bam_mat_n") or 0),
            # 28-11 (review độc lập, P2): khoá VẮNG MẶT ⇒ `False`/`None` (worker bản cũ, hoặc cổng
            # tắt) — KHÔNG được quy thành "đo được 0" (bẫy 0/None ≠ đã đo).
            cong_mat_tat_do_o_chon=bool(status.get("cong_mat_tat_do_o_chon")),
            cong_mat_ms=(None if status.get("cong_mat_ms") is None
                         else float(status.get("cong_mat_ms"))),
        )

    # ------------------------------------------------------------------ HealthReportingSource

    def health(self) -> SourceHealth | None:
        """Worker còn sống và còn ghi frame không? None = khoẻ.

        Ba tín hiệu, theo thứ tự tin cậy:
        1. **tiến trình** (`proc.poll()`): đã thoát ⇒ phân biệt "kết thúc bình thường"
           (`status.state == stopped`, ví dụ hết video/`stop_after_frames`) với lỗi thật;
        2. **status.json**: worker tự báo `error` (model lỗi, nguồn frame đọc lỗi) ⇒ giữ message của nó;
        3. **tuổi `frame.jpg`** quá `_stale_limit_s` (15 s, co theo `vos_ms` worker tự báo):
           còn tiến trình nhưng frame đứng ⇒ treo (deadlock trong model). Không dùng ngưỡng nhỏ:
           nhịp ghi frame hợp lệ có thể là 4 s/frame (`image_size 1024`, `vos_every=1`).

        Vì sao heartbeat là mtime của `frame.jpg` chứ KHÔNG phải `ts` trong `status.json`: trong giai
        đoạn chờ người dùng kéo ô chọn, vòng lặp ghi frame mỗi vòng nhưng **không** gọi
        `_publish_status` (`src/live_tracking.py:342-348`) ⇒ `ts` sẽ cũ 2 phút trong khi phiên hoàn
        toàn khoẻ, và watchdog sẽ giết phiên đúng oan.
        """
        proc = self._proc
        if proc is None:
            return None                     # chưa start (hoặc đã stop) — không phải lỗi của phiên
        status = _read_status(self._out / STATUS_NAME)
        state = status.get("state")
        code = proc.poll()
        if code is not None:
            message = str(status.get("message") or "")
            # `state == stopped` do chính worker ghi trong `finally` — kể cả khi nó CHẾT vì ngoại lệ
            # (bản cũ chỉ nhìn `state` nên traceback + mã thoát 1 vẫn báo "đã kết thúc phiên", người
            # xem không phân biệt được với việc bấm Dừng). Mã thoát KHÁC 0 ⇒ phải là ERROR.
            if state == STATE_STOPPED and code == 0:
                return SourceHealth(LiveState.STOPPED,
                                    message or "worker đã kết thúc phiên")
            # Nêu rõ đây là status CUỐI worker kịp ghi: worker chết lúc đang nạp để lại câu
            # "Đang nạp model..." và đọc trơn sẽ tưởng phiên vẫn đang nạp bình thường (review P3).
            detail = f": status cuối: {message}" if message else ""
            return SourceHealth(
                LiveState.ERROR,
                f"worker đã dừng (mã {code}){detail} — xem {self._log}",
            )
        if state == STATE_ERROR:
            return SourceHealth(LiveState.ERROR,
                                str(status.get("message") or f"worker báo lỗi — xem {self._log}"))
        age = _age_s(self._out / FRAME_NAME)
        limit = _stale_limit_s(status)
        if age is not None and age > limit:
            return SourceHealth(
                LiveState.ERROR,
                f"worker không ghi frame mới trong {age:.0f} s (treo?) — xem {self._log}",
            )
        return None

    # ------------------------------------------------------------------ nội bộ

    def _prepare_dir(self) -> None:
        """Reap worker của phiên TRƯỚC rồi mới dọn file.

        Vì sao: `./run api` chạy uvicorn `--reload`, mỗi lần lưu file API chết nhưng worker SAM 2
        (start_new_session) sống tiếp và **ghi đè frame.jpg** — phiên mới sẽ `_wait_first_frame`
        thấy frame của worker cũ, báo "running" bằng ảnh của phiên trước, và hai worker cùng ghi
        một file. Đã xác nhận bằng đọc mã (review độc lập 08-11).
        """
        self._out.mkdir(parents=True, exist_ok=True)
        self._reap_stale_worker()
        for name in _OWNED_FILES:
            (self._out / name).unlink(missing_ok=True)

    def _reap_stale_worker(self) -> None:
        """Kill worker cũ nếu pidfile còn sống và ĐÚNG là worker live của CHÍNH thư mục này.

        Chốt an toàn (review độc lập 08-11 chỉ ra bản đầu quá lỏng — `killpg` có thể giết cả
        nhóm tiến trình của API):
        1. bỏ qua pidfile hỏng/pid <= 0/pid của chính mình;
        2. `/proc/<pid>/cmdline` phải có **một phần tử argv** đúng tên `live_worker.py`
           (không dùng substring: `grep live_worker`, `vim tools/live_worker.py` cũng khớp);
        3. argv phải chứa `--out-dir <self._out>` ⇒ không giết worker của instance khác;
        4. pid phải là **session leader** (`getsid(pid) == pid`, nhờ `start_new_session=True`)
           và **không** cùng process group với API ⇒ `killpg` không bao giờ chạm nhóm của mình.
        """
        pid = _read_pid(self._out / PID_NAME)
        if pid is None or pid == os.getpid():
            return
        argv = _read_cmdline(pid)
        if not argv or not _is_our_live_worker(argv, self._out):
            return
        try:
            if os.getsid(pid) != pid or os.getpgid(pid) == os.getpgid(0):
                return                              # không phải session leader của riêng nó
        except OSError:
            return
        logger.warning("dọn worker live còn sót của phiên trước: pid=%s", pid)
        self._terminate_process(pid)

    @staticmethod
    def _terminate_process(pid: int) -> None:
        """SIGTERM, chờ `TERM_WAIT_S` rồi SIGKILL — và **chờ tới khi chết thật**.

        Bản trước trả về ngay sau `killpg(SIGKILL)`; dưới tải, tiến trình còn sống thêm vài chục ms
        ⇒ test (và `_reap_stale_worker`) thấy "vẫn sống" dù lệnh giết đã gửi.
        """
        try:
            os.killpg(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                return
        if _wait_pid_gone(pid, TERM_WAIT_S):
            return
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        if not _wait_pid_gone(pid, KILL_WAIT_S):
            logger.warning("không dọn được worker cũ pid=%s (vẫn còn sống sau SIGKILL)", pid)

    def confirm(self) -> None:
        """Xác nhận "vẫn đúng đối tượng" ⇒ ghi `confirm.json` cho worker (worker tự xoá sau khi đọc).

        Vì sao qua FILE: worker là tiến trình riêng; hợp đồng giữa API và worker vốn đã là file trong
        cùng thư mục live (`bbox.json`/`status.json`/`frame.jpg`). Signal/socket là kênh mới phải test
        riêng, còn file thì `write_json_atomic` đã có sẵn (ghi nguyên tử, worker không đọc nửa file).
        """
        write_json_atomic(self._out / CONFIRM_NAME, {"ts": time.time()})

    def select(self, bbox, points=None, labels=None) -> None:
        """Ghi nhận ô chọn mới và điểm prompt (tuỳ chọn) cho worker."""
        self._bbox = tuple(int(v) for v in bbox)
        self._points = points
        self._labels = labels
        self._write_bbox(self._bbox, points=points, labels=labels)

    def _write_bbox(self, bbox, points=None, labels=None) -> None:
        import json

        x, y, w, h = bbox
        data = {"x": x, "y": y, "w": w, "h": h}
        if points is not None and labels is not None:
            data["points"] = [[float(p[0]), float(p[1])] for p in points]
            data["labels"] = [int(lbl) for lbl in labels]
        (self._out / BBOX_NAME).write_text(
            json.dumps(data), encoding="utf-8"
        )

    def _wait_first_frame(self) -> None:
        """Chờ frame đầu tiên; báo lỗi sớm nếu worker chết hoặc ghi status lỗi."""
        deadline = time.time() + self._startup_timeout
        while time.time() < deadline:
            if (self._out / FRAME_NAME).is_file():
                return
            status = _read_status(self._out / STATUS_NAME)
            if status.get("state") == STATE_ERROR:
                raise SourceUnavailable(str(status.get("message") or "worker báo lỗi"))
            if self._proc is not None and self._proc.poll() is not None:
                raise SourceUnavailable(
                    f"worker dừng khi khởi động (mã {self._proc.returncode}) — xem {self._log}"
                )
            time.sleep(0.1)
        raise SourceUnavailable(
            f"worker không đưa được frame trong {self._startup_timeout:.0f}s — xem {self._log}"
        )


def _stale_limit_s(status: dict) -> float:
    """Ngưỡng "frame đứng bao lâu là treo", co theo độ trễ model mà worker TỰ BÁO.

    Vì sao không dùng một số cố định: nhịp ghi frame hợp lệ = nhịp model khi `vos_every=1` (tắt LK)
    hoặc trong lúc `engine.start()` chạy inline; `image_size 1024` ≈ 4 s/frame. Ngưỡng cứng 2 s sẽ
    giết phiên khoẻ (review độc lập 09-11, P1).
    """
    try:
        vos_ms = float(status.get("vos_ms") or 0.0)
    except (TypeError, ValueError):
        vos_ms = 0.0
    limit = max(FRAME_STALE_S, FRAME_STALE_CYCLES * vos_ms / 1000.0)
    return min(limit, FRAME_STALE_MAX_S)


def _wait_pid_gone(pid: int, timeout: float) -> bool:
    """Chờ tới khi tiến trình chết (zombie cũng tính là chết); False nếu quá `timeout`."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not _pid_alive(pid):
            return True
        time.sleep(0.02)
    return not _pid_alive(pid)


def _age_s(path: Path) -> float | None:
    """File cũ bao nhiêu giây rồi; None nếu không có/không đọc được."""
    try:
        return max(0.0, time.time() - path.stat().st_mtime)
    except OSError:
        return None


# Ba hàm dưới đây chuyển sang `src/proc_pid.py` (một bản duy nhất, CLI cũng dùng được mà không phải
# import module API); giữ TÊN cũ vì test + `scripts/demo_preflight.py` import trực tiếp từ đây.
_read_pid = _read_pid_impl


_read_cmdline = _read_cmdline_impl
_is_our_live_worker = is_live_worker_for
_pid_alive = pid_con_song


def _so_hoac_none(value) -> float | None:
    """Số từ `status.json`; `None` nếu thiếu/không đọc được. KHÔNG đổi `None` thành `0.0`."""
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _dict_hoac_none(value) -> dict | None:
    """Dict từ `status.json`; `None` nếu thiếu/không phải dict.

    Dùng cho `suc_khoe`: status.json hỏng kiểu `"suc_khoe": "ok"` phải thành `None` (chưa đọc được),
    KHÔNG được lọt lên HTTP dưới dạng chuỗi rồi làm `JSON.parse` phía web nhận một hình dạng khác.
    """
    return value if isinstance(value, dict) else None


def _chuoi_hoac_none(value) -> str | None:
    """Chuỗi từ `status.json`; `None` nếu thiếu/không phải chuỗi. `""` cũng thành `None` (không có câu)."""
    if not isinstance(value, str) or not value.strip():
        return None
    return value


def _gia_tri_cau_hinh(status: dict, khoa: str):
    """Một khoá trong khối `cau_hinh` của status.json (None nếu khối thiếu/không phải dict)."""
    khoi = status.get("cau_hinh")
    return khoi.get(khoa) if isinstance(khoi, dict) else None


def _lech_cau_hinh(status: dict) -> tuple[str, ...] | None:
    """`cau_hinh_lech` từ status.json → `tuple` | `None`.

    `None` = **CHƯA BIẾT**: khoá vắng mặt (worker bản cũ) HOẶC khoá có mặt nhưng `null` (cách viết tự
    nhiên nhất của "chưa biết" trong JSON). `()` = có danh sách và rỗng ⇒ không có khoá nào lệch
    (nhưng xem `image_size_hieu_luc == None` ⇒ vẫn có thể là CHƯA KIỂM ĐƯỢC). Hai nghĩa này KHÔNG được
    gộp (AGENTS §6) — `or []` từng biến "không biết" thành "đã khớp" (P2 review 15-11).
    """
    if "cau_hinh_lech" not in status:
        return None
    gia_tri = status.get("cau_hinh_lech")
    if gia_tri is None:
        return None
    if isinstance(gia_tri, str):                 # phòng khi file bị sửa tay
        return (gia_tri,)
    try:
        return tuple(str(x) for x in gia_tri)
    except TypeError:
        return None


def _so_nguyen_hoac_none(gia_tri) -> int | None:
    """int | None — `None` giữ nguyên là "chưa biết", không đổi thành 0.

    Bắt cả `OverflowError`: `json.loads` chấp nhận `Infinity` nên một `status.json` rác có thể làm
    `int(float("inf"))` ném lỗi (P3 review 15-11).
    """
    try:
        return None if gia_tri is None else int(gia_tri)
    except (TypeError, ValueError, OverflowError):
        return None


def _read_status(path: Path) -> dict:
    import json

    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def reset_live_dir(out_dir=None) -> None:
    """Xoá thư mục live (dùng cho test và khi cần dọn tay)."""
    target = Path(out_dir) if out_dir is not None else live_dir()
    shutil.rmtree(target, ignore_errors=True)
