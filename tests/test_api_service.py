"""Test JobService — điều phối use case với adapter GIẢ (không HTTP, không model, không subprocess)."""

import io
import pathlib

import pytest

from src.api.domain import (
    InvalidBBox,
    JobConflict,
    JobNotFound,
    JobState,
    PayloadTooLarge,
    RunnerStartFailed,
    UnsupportedMedia,
)

BOX = (2, 2, 20, 16)


def _stream(data: bytes = b"video-gia") -> io.BytesIO:
    return io.BytesIO(data)


def _create(service, name="v.mp4", params=None):
    return service.create_job(
        original_name=name, stream=_stream(), params=params or {"cue": "object"}
    )


class TestCreateJob:
    def test_tao_job_luu_video_va_dat_trang_thai_uploaded(self, service, fs_store):
        job = _create(service)

        assert fs_store.get(job.job_id) is not None
        assert (fs_store.path(job.job_id) / "source.mp4").read_bytes() == b"video-gia"
        status = fs_store.read_status(job.job_id)
        assert status.state is JobState.UPLOADED
        assert "chờ chọn đối tượng" in status.message

    @pytest.mark.parametrize("name", ["tailieu.txt", "video.wmv", ""])
    def test_dinh_dang_khong_ho_tro_bi_tu_choi(self, service, name):
        with pytest.raises(UnsupportedMedia):
            service.create_job(original_name=name, stream=_stream(), params={})

    def test_cue_la_bi_tu_choi(self, service):
        with pytest.raises(UnsupportedMedia):
            _create(service, params={"cue": "lung-tung"})

    def test_video_qua_lon_thi_xoa_job_rac(self, service, fs_store, api_settings):
        """Vượt giới hạn → ném PayloadTooLarge và KHÔNG để lại thư mục job."""
        big = _stream(b"x" * (api_settings.max_upload_bytes + 10))

        with pytest.raises(PayloadTooLarge):
            service.create_job(original_name="v.mp4", stream=big, params={})

        assert fs_store.list_ids(100) == []


class TestSelect:
    def test_select_khoi_chay_pipeline_va_luu_bbox(self, service, fs_store, fake_runner):
        job = _create(service)
        service.select(job.job_id, BOX)

        assert fake_runner.started == [(job.job_id, {"cue": "object"}, BOX)]
        assert fs_store.get(job.job_id).bbox == BOX
        assert fs_store.read_status(job.job_id).state is JobState.RUNNING

    def test_select_job_khong_ton_tai(self, service):
        with pytest.raises(JobNotFound):
            service.select("20260101-000000-abcdef", BOX)

    def test_select_lan_hai_khi_dang_chay_bi_chan(self, service):
        job = _create(service)
        service.select(job.job_id, BOX)
        with pytest.raises(JobConflict):
            service.select(job.job_id, BOX)

    def test_select_khi_da_done_bi_chan(self, service, fake_runner):
        job = _create(service)
        service.select(job.job_id, BOX)
        fake_runner.complete(job.job_id, 0, summary={"total_frames": 3})
        with pytest.raises(JobConflict):
            service.select(job.job_id, BOX)

    def test_bbox_vuot_khung_bi_tu_choi(self, service, fake_probe):
        fake_probe.size = (64, 48)
        job = _create(service)
        with pytest.raises(InvalidBBox, match="64x48"):
            service.select(job.job_id, (60, 0, 20, 10))

    def test_runner_khong_khoi_dong_duoc_thi_job_ve_error(self, service, fs_store, fake_runner):
        job = _create(service)
        fake_runner.fail_start = True
        with pytest.raises(RunnerStartFailed):
            service.select(job.job_id, BOX)

        status = fs_store.read_status(job.job_id)
        assert status.state is JobState.ERROR
        assert "không chạy được" in status.message.lower()


    def test_runner_nem_valueerror_cung_ve_error_khong_ket_running(self, service, fs_store,
                                                                  fake_runner):
        """`build_command` có thể ném `ValueError` (tham số không hợp lệ, vd `device` lạ).

        Trước đây `service.select` chỉ bắt `OSError` ⇒ job kẹt `running` MÃI (không tiến trình,
        không watchdog cho job) + HTTP 500 (P3 review 10-11).
        """
        job = _create(service)

        # KHÔNG dùng `fail_start` (FakeRunner luôn raise OSError) — phải ném đúng ValueError.
        def _start_no(_job_id, _job_dir, *, params, bbox, on_exit=None):
            raise ValueError("device phải là một trong ('cpu', 'cuda')")

        fake_runner.start = _start_no
        with pytest.raises(RunnerStartFailed):
            service.select(job.job_id, BOX)
        assert fs_store.read_status(job.job_id).state is JobState.ERROR


class TestStatusVaTienTrinh:
    def test_job_uploaded_giu_nguyen_trang_thai(self, service):
        job = _create(service)
        view = service.status(job.job_id)
        assert view.status.state is JobState.UPLOADED
        assert view.summary is None

    def test_dang_chay_doc_tien_trinh_that_tu_progress(self, service, fake_runner):
        job = _create(service)
        service.select(job.job_id, BOX)
        fake_runner.progress[job.job_id] = {"frames": 50, "total": 100}

        view = service.status(job.job_id)
        assert view.status.state is JobState.RUNNING
        assert view.status.progress == 50     # literal: 50/100

    def test_chua_biet_tong_thi_giu_phan_tram_cu(self, service, fake_runner):
        job = _create(service)
        service.select(job.job_id, BOX)
        fake_runner.progress[job.job_id] = {"frames": 7, "total": None}

        assert service.status(job.job_id).status.progress == 0

    def test_co_summary_va_da_xong_thi_done_100(self, service, fake_runner):
        job = _create(service)
        service.select(job.job_id, BOX)
        fake_runner.summaries[job.job_id] = {"total_frames": 5}
        fake_runner.running.discard(job.job_id)      # pipeline đã thoát hẳn

        view = service.status(job.job_id)
        assert view.status.state is JobState.DONE
        assert view.status.progress == 100
        assert view.summary == {"total_frames": 5}

    def test_co_summary_nhung_con_dang_xuat_ban_thi_van_running(self, service, fake_runner):
        """Bug thật 08-11 (E2E): summary.json có TRƯỚC khi xuất out_web.mp4.

        Nếu báo done sớm, UI hiện player khi chưa có bản H.264 → Chrome không phát được.
        """
        job = _create(service)
        service.select(job.job_id, BOX)
        fake_runner.summaries[job.job_id] = {"total_frames": 5}
        # vẫn còn trong fake_runner.running = đang hoàn tất (xuất H.264)

        view = service.status(job.job_id)
        assert view.status.state is JobState.RUNNING
        assert view.status.progress < 100

    def test_tien_trinh_chet_khong_co_ket_qua_thi_error(self, service, fake_runner, fs_store):
        """Ca server restart: không còn process, không có summary → phải báo lỗi rõ ràng."""
        job = _create(service)
        service.select(job.job_id, BOX)
        fake_runner.running.discard(job.job_id)          # process biến mất (không gọi callback)

        status = service.status(job.job_id).status
        assert status.state is JobState.ERROR
        assert "worker.log" in status.message

    def test_callback_ket_thuc_that_bai_ghi_error(self, service, fake_runner, fs_store):
        job = _create(service)
        service.select(job.job_id, BOX)
        fake_runner.complete(job.job_id, 2)

        status = fs_store.read_status(job.job_id)
        assert status.state is JobState.ERROR
        assert "mã 2" in status.message


class TestListingVaArtifact:
    def test_liet_ke_moi_nhat_truoc(self, service, fs_store):
        """Sắp theo created_at (mili-giây) — tạo cách nhau để thứ tự xác định."""
        import time

        first = _create(service)
        time.sleep(0.02)          # đủ để created_at khác nhau ở độ phân giải mili-giây
        second = _create(service)

        ids = [view.job.job_id for view in service.listing()]
        assert ids == [second.job_id, first.job_id]

    def test_artifact_chi_hien_khi_file_ton_tai(self, service, fs_store, fake_runner):
        job = _create(service)
        assert service.status(job.job_id).artifacts == {}

        (fs_store.path(job.job_id) / "out.mp4").write_bytes(b"x")
        assert service.status(job.job_id).artifacts == {
            "out.mp4": f"/api/jobs/{job.job_id}/artifacts/out.mp4"
        }

    def test_ban_web_h264_duoc_lieu_ke_nhu_artifact(self, service, fs_store):
        """UI cần out_web.mp4 (H.264) — thiếu nó thì Chrome không phát được video."""
        job = _create(service)
        (fs_store.path(job.job_id) / "out.mp4").write_bytes(b"x")
        (fs_store.path(job.job_id) / "out_web.mp4").write_bytes(b"x")

        artifacts = service.status(job.job_id).artifacts
        assert "out_web.mp4" in artifacts
        assert artifacts["out_web.mp4"].endswith("/artifacts/out_web.mp4")

    def test_artifact_ngoai_whitelist_bi_chan(self, service, fs_store):
        job = _create(service)
        (fs_store.path(job.job_id) / "job.json").write_text("{}", encoding="utf-8")
        assert service.artifact_path(job.job_id, "job.json") is None
        assert service.artifact_path(job.job_id, "../job.json") is None


class TestDeleteVaPreview:
    def test_xoa_job(self, service, fs_store):
        job = _create(service)
        service.delete(job.job_id)
        assert fs_store.get(job.job_id) is None

    def test_xoa_job_dang_chay_bi_chan(self, service, fake_runner):
        job = _create(service)
        service.select(job.job_id, BOX)
        with pytest.raises(JobConflict):
            service.delete(job.job_id)

    def test_preview_di_qua_probe(self, service, fake_probe):
        job = _create(service)
        assert service.preview(job.job_id) == b"\xff\xd8fake-jpeg"
        assert fake_probe.requests[-1][1] == 0        # index frame mặc định

    def test_preview_chuyen_tiep_index_frame(self, service, fake_probe):
        job = _create(service)
        service.preview(job.job_id, index=7)
        assert fake_probe.requests[-1][1] == 7

    def test_preview_job_khong_ton_tai(self, service):
        with pytest.raises(JobNotFound):
            service.preview("20260101-000000-abcdef")


class TestHaiDuongLenhTachBiet:
    """12-12: `build_command` (UPLOAD) và `build_live_worker_command` (REALTIME) phải KHÔNG lẫn nhau.

    Vì sao cần: chính tôi mắc lỗi này — đo nhầm đường. Tôi chạy `tools/live_worker.py` với
    `--max-fps 1000`, thấy 12,25 s, rồi trả lời người dùng "upload chỉ nhanh hơn 1,4×". Sai:
    đường upload KHÔNG dùng `live_worker`, nó dùng `run_live.py` (qua `build_command`), chạy
    `vos_every=1` (model MỖI frame) ⇒ đo thật 400 frame: **49,0 / 50,4 / 50,1 s** — CHẬM hơn
    realtime ~3× (17,4 s), ngược hẳn kết luận ban đầu.

    Hai lệnh khác nhau ở chỗ quyết định tốc độ, và đây là thứ dễ bị "sửa bên này ảnh hưởng bên
    kia" nhất, nên khoá bằng test thay vì bằng trí nhớ:

        upload    : tools/run_live.py    — KHÔNG có `--max-fps`, KHÔNG có `sleep` trong vòng lặp
        realtime  : tools/live_worker.py — LUÔN có `--max-fps` (pace 30 fps), có LK nội suy
    """

    def test_upload_khong_co_max_fps_va_khong_dung_live_worker(self, tmp_path):
        from src.worker import build_command

        argv = build_command(tmp_path, params={}, bbox=(1, 2, 3, 4),
                             python_exe="python", repo_root=tmp_path)
        lenh = " ".join(argv)
        assert "tools/run_live.py" in lenh, f"upload phải chạy run_live.py, đang là: {lenh}"
        assert "live_worker" not in lenh, "upload KHÔNG được dùng live_worker (khác vòng lặp)"
        assert "--max-fps" not in lenh, (
            "upload không có --max-fps (run_live.py chạy hết tốc lực) — nếu thấy cờ này thì "
            "hai đường đã bị trộn vào nhau, và kết luận về tốc độ/độ trễ sẽ sai"
        )

    def test_realtime_co_max_fps_va_dung_live_worker(self, tmp_path):
        from src.worker import build_live_worker_command

        argv = build_live_worker_command("0", tmp_path, repo_root=tmp_path)
        lenh = " ".join(argv)
        assert "tools/live_worker.py" in lenh, f"realtime phải chạy live_worker, đang là: {lenh}"
        assert "run_live.py" not in lenh, "realtime KHÔNG được chạy run_live.py"
        assert "--max-fps" in lenh, "realtime LUÔN có --max-fps (pace 30 fps cho mượt như camera)"

    def test_duong_upload_khong_pace_theo_fps(self):
        """Đường upload KHÔNG pace: không có `sleep(1/fps)` trong vòng phát.

        ⚠ Vị trí pace KHÔNG nằm ở `run_live.py` (đó là lý do test đầu tiên của tôi khoá sai chỗ và
        đột biến "thêm sleep" vẫn XANH): vòng đọc frame nằm trong `LatestFrameSource._loop` của
        `src/smooth_display.py`. Ở đó `time.sleep` CHỈ được phép ở nhánh **nguồn cạn**
        (`frame is None` → file đọc hết → nghỉ 20 ms rồi thử lại), KHÔNG được pace theo `display_fps`.

        Đo để thấy hệ quả: `run_live.py` 400 frame = **49,0 / 50,4 / 50,1 s** (vos_every=1, model
        mỗi frame). Nếu ai thêm pace 30 fps vào đây, con số đó thành 13,3 s **tối thiểu** và trộn
        hai nguyên nhân chậm vào nhau, không còn chẩn đoán được.
        """
        from pathlib import Path

        src = (Path(__file__).resolve().parents[1] / "src" / "smooth_display.py").read_text(encoding="utf-8")
        # Chỉ xét thân `_loop` của LatestFrameSource (khác `_loop` của SmoothDisplay).
        than = src.split("    def _loop(self):", 1)[1].split("\n    def ", 1)[0]
        for dong in than.splitlines():
            if "sleep" not in dong:
                continue
            assert "0.02" in dong or "frame is None" in dong or "_stop.wait" in dong, (
                f"`LatestFrameSource._loop` có sleep không phải cho nhánh nguồn cạn: {dong.strip()!r} "
                "⇒ đường upload bị pace theo fps"
            )
        # Và tuyệt đối không đọc display_fps trong vòng capture (đó là việc của vòng PHÁT).
        assert "display_fps" not in than, "vòng capture không được biết display_fps (pace là việc của vòng phát)"
        assert "sleep(1/" not in than and "sleep(1.0/" not in than, (
            "có sleep(1/fps) trong vòng capture ⇒ đường upload bị pace"
        )


class TestStartFrameDiHetDuong:
    """12-12: `start_frame` phải đi hết chuỗi UI → API → worker command → `run_live --start-frame`.

    Vì sao khoá: pipeline áp **ô chọn lên frame ĐỌC ĐẦU TIÊN** (`live_pipeline` gọi
    `engine.start(frame, bbox)` với frame vừa `read()`). Thanh tua cho người dùng trỏ vào frame 800
    rồi vẽ ô ở đó — thiếu tham số này thì ô bị áp lên frame 0, **không lỗi, không log**. Đo trên
    `data/test-binh.mp4`: frame 0 KHÔNG có chai, chai vào khung ~frame 200 (ảnh
    `.scratch/tb_0_vs_200.jpg`).
    """

    def test_command_co_co_start_frame(self, tmp_path):
        from src.worker import build_command

        argv = build_command(tmp_path, params={"start_frame": 200}, bbox=(1, 2, 3, 4),
                             python_exe="python", repo_root=tmp_path)
        lenh = " ".join(argv)
        assert "--start-frame 200" in lenh, f"start_frame không tới được run_live: {lenh[-200:]}"

    def test_khong_truyen_thi_khong_co_co(self, tmp_path):
        """Đối chứng: vắng `start_frame` thì KHÔNG thêm cờ (mặc định 0 của run_live lo)."""
        from src.worker import build_command

        argv = build_command(tmp_path, params={}, bbox=(1, 2, 3, 4),
                             python_exe="python", repo_root=tmp_path)
        assert "--start-frame" not in " ".join(argv)

    def test_file_source_doc_dung_frame_yeu_cau(self, tmp_path):
        """`FileVideoSource(start_frame=N)` phải trả ĐÚNG frame N (so với cv2 seek trực tiếp).

        Test này bắt được ca "seek im lặng sai frame" — trên video VFR đổi tốc độ,
        `set(CAP_PROP_POS_FRAMES, 180)` có thể trả frame 347 mà `cap.get()` vẫn báo 181
        (đo 12-12). Với clip CFR ở đây thì phải khớp từng pixel.
        """
        import cv2
        import numpy as np

        from src.video_source import open_video_source

        clip = pathlib.Path(__file__).resolve().parents[1] / "data" / "test-binh.mp4"
        if not clip.is_file():
            pytest.skip("thiếu data/test-binh.mp4 (file nặng, không commit)")

        src = open_video_source(str(clip), start_frame=200).open()
        try:
            doc = src.read()
        finally:
            src.close()
        cap = cv2.VideoCapture(str(clip))
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 200)
            _ok, chuan = cap.read()
        finally:
            cap.release()
        assert doc is not None and chuan is not None
        assert np.array_equal(doc, chuan), "start_frame=200 không trả đúng frame 200"

def test_worker_finishes_while_polling_progress(service, fake_runner, monkeypatch):
    job = _create(service)
    service.select(job.job_id, BOX)

    def finish(job_dir):
        fake_runner.summaries[job.job_id] = {"total_frames": 5}
        fake_runner.running.discard(job.job_id)
        return {"frames": 5, "total": 5}

    monkeypatch.setattr(fake_runner, "read_progress", finish)
    view = service.status(job.job_id)
    assert view.status.state is JobState.DONE
    assert view.status.progress == 100
