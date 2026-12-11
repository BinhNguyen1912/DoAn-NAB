"""Test `src/live_tracking.py` (phiên bám trực tiếp) + `tools/live_worker.py` (dựng lệnh).

Dùng engine GIẢ (FakeEngine duck-type start/process) — không cần torch, không cần checkpoint.
"""

import csv
import json
import sys
import threading
import time
from collections import deque

import numpy as np
import pytest

from src.drift_samples import DRIFT_CSV_NAME
from src.live_tracking import (
    BBOX_NAME,
    CONFIRM_NAME,
    FRAME_NAME,
    STATE_ERROR,
    STATE_STOPPED,
    STATE_TRACKING,
    STATE_WAITING,
    STATUS_NAME,
    LiveTrackConfig,
    LiveTrackStats,
    LiveTrackingSession,
    read_bbox,
)


class _Result:
    """Giống `TrackingResult` của src/tracker_engine (duck-type).

    `pre_ms` CÓ giá trị (khác `None`): đường đơn luồng phải ghi `pre_ms` vào status/tuối mask, và
    `None` khi engine không khai. Thiếu hẳn thuộc tính này thì vế `pre` của test tuổi mask thành
    vô răng (luôn `(stats.pre_ms or 0.0) == 0.0` — review độc lập 17-11, P2).
    """

    def __init__(self, frame_idx, bbox, mask, elapsed_ms=12.5, pre_ms=7.0):
        self.frame_idx = frame_idx
        self.bbox = bbox
        self.mask = mask
        self.elapsed_ms = elapsed_ms
        self.pre_ms = pre_ms


class FakeEngine:
    """Engine giả: start() cần bbox, process() trả mask chữ nhật dịch dần."""

    def __init__(self):
        self.started_with = None
        self.processed = 0

    def start(self, frame, bbox):
        self.started_with = tuple(int(v) for v in bbox)
        self.processed = 1
        return self._result(0, self.started_with, frame.shape)

    def process(self, frame):
        self.processed += 1
        x = self.started_with[0] + self.processed
        bbox = (x, self.started_with[1], x + 10, self.started_with[1] + 10)
        return self._result(self.processed, bbox, frame.shape)

    @staticmethod
    def _result(index, bbox, shape):
        mask = np.zeros(shape[:2], bool)
        mask[bbox[1]:bbox[3], bbox[0]:bbox[2]] = True
        return _Result(index, bbox, mask)


@pytest.fixture
def video_source(write_video, tmp_path):
    frames = np.full((6, 48, 64, 3), 90, np.uint8)
    return str(write_video(tmp_path / "live.mp4", frames, fps=10))


def _config(source, tmp_path, **kwargs):
    # vos_every=1: chạy VOS mỗi frame để test logic cũ (hybrid có test riêng bên dưới)
    return LiveTrackConfig(source=source, out_dir=tmp_path / "live", display_fps=100,
                           vos_every=1, **kwargs)


class TestLiveTrackingSession:
    def test_chua_co_bbox_thi_phat_khung_hinh_va_o_waiting(self, video_source, tmp_path):
        # Chưa có bbox thì vòng lặp CHỜ vô hạn (đúng ý đồ: người dùng còn đang chọn) →
        # test phải tự dừng bằng stop_event, giống worker thật dừng bằng SIGTERM.
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path))
        stats = session.run(stop_event=_StopAfter(4))

        # không có bbox → engine không bao giờ start, nhưng vẫn có frame để UI hiện
        assert stats.state == STATE_STOPPED
        assert stats.frames == 0
        assert (tmp_path / "live" / FRAME_NAME).is_file()
        assert json.loads((tmp_path / "live" / STATUS_NAME).read_text(encoding="utf-8"))["state"] \
            == STATE_STOPPED

    def test_co_bbox_thi_bam_va_ghi_frame_overlay(self, video_source, tmp_path):
        engine = FakeEngine()
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 5, "y": 5, "w": 20, "h": 16}),
                                     encoding="utf-8")

        stats = LiveTrackingSession(engine, _config(video_source, tmp_path,
                                                     stop_after_frames=3)).run()

        # bbox.json là (x, y, w, h); SAM 2 nhận (x1, y1, x2, y2) ⇒ (5,5,5+20,5+16)
        assert engine.started_with == (5, 5, 25, 21)
        assert stats.frames == 3
        assert stats.measured_fps > 0
        assert stats.bbox and len(stats.bbox) == 4
        frame = (out / FRAME_NAME).read_bytes()
        assert frame[:2] == b"\xff\xd8"                    # JPEG hợp lệ

    def test_o_chon_xywh_duoc_doi_sang_xyxy_truoc_khi_start(self, video_source, tmp_path):
        """`bbox.json` là (x, y, w, h) nhưng SAM 2 nhận (x1, y1, x2, y2) — bug thật 10-11."""
        engine = FakeEngine()
        out = tmp_path / "live"
        _pre_select(out, (10, 12, 20, 24))          # x=10, y=12, w=20, h=24
        LiveTrackingSession(engine, LiveTrackConfig(
            source=video_source, out_dir=out, display_fps=100, vos_every=1,
            loop_files=True)).run(stop_event=_StopAfter(3))

        assert engine.started_with == (10, 12, 30, 36), "phải là (x1,y1,x2,y2), không phải (x,y,w,h)"

    def test_status_duoc_ghi_moi_frame(self, video_source, tmp_path):
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 5, "y": 5, "w": 20, "h": 16}),
                                     encoding="utf-8")
        LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path,
                                                  stop_after_frames=1)).run()
        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        bat_buoc = {
            "state", "device", "cau_hinh", "cau_hinh_lech", "frames", "vos_runs",
            "measured_fps", "vos_fps", "vos_ms", "lk_ms",
            "pre_ms", "queue_ms", "post_ms", "cycle_ms", "idle_ms", "mask_age_cu_ms",
            "stability", "stability_n", "stability_shown", "stability_shown_n",
            "empty_runs", "mask_holds",
            "mask_drops",
            "drift_iou", "drift_iou_p05", "drift_n", "mask_age_ms", "mask_age_total_ms",
            "mask_age_p95", "age_n", "empty_frac_window", "empty_window_n",
            "lost_streak", "bbox", "message", "dump_ms",
            # Cờ phán quyết chất lượng bám (ticket #14): dict máy đọc được + câu cho HUD.
            "suc_khoe", "suc_khoe_cau",
            # Lý do ghi CSV ô-hiển-thị HỎNG (khác "không yêu cầu ghi") — ticket #38/PR #61.
            "dump_shown_loi"}
        # SUPERSET + ALLOWLIST: thêm chỉ số mới cho báo cáo không phải sửa test mỗi lần, NHƯNG
        # khoá lạ vẫn phải đỏ (typo `vos_fsp` bên cạnh `vos_fps` sẽ lọt nếu chỉ dùng superset —
        # adapter đọc theo tên nên typo = báo 0 im lặng; review 08-11).
        # Thêm khoá mới vào đây khi mở rộng status.json:
        #   `chan_doan_lk` — chẩn đoán LK của frame gần nhất (ticket #39)
        # `bam`/`bam_ly_do`/`bam_no_evidence_n` = "có bằng chứng về vật" (plan 21-11 P4) — thêm vào
        # allowlist là CỐ Ý: khoá mới phải được khai báo để người đọc status.json biết nó tồn tại.
        # Plan 21-11-2026 (`src/track_identity.py`, LOG-ONLY): `bbox_w/bbox_h/mask_area` + `cos` với
        # neo danh tính. Đường WEB không có re-ID nên đây là tín hiệu DUY NHẤT bắt được kiểu sai
        # "mask có nhưng bám sang nền cùng màu" (phiên `demoip_1121-103854`: bám máy lạnh 9 s).
        # P3 review vòng 2: 5 khoá danh tính phải nằm trong `bat_buoc`, không chỉ `cho_phep` —
        # để allowlist không xanh khi ai đó xoá chúng khỏi `status_payload` (tiêu chí của plan).
        bat_buoc = bat_buoc | {"bbox_w", "bbox_h", "mask_area", "track_cos", "track_cos_n",
                               # 21-11: cổng nhảy CÓ NHỚ. BẮT BUỘC — web cần `bam`/cờ này để hiện
                               # banner + nút "vẫn đúng"; xoá khỏi `status_payload` thì test phải đỏ.
                               "nghi_doi_tuong", "nghi_doi_tuong_n",
                               # 24-11: trạng thái thứ ba "đã bám ổn định lại nhưng CHƯA xác nhận"
                               # (`_Stats.chua_xac_minh`). `bam` = "tracking" ở CẢ hai ca (vẫn vẽ)
                               # ⇒ UI KHÔNG suy ra được từ `bam`, phải có khoá riêng.
                               "chua_xac_minh", "chua_xac_minh_n",
                               # 28-11: cổng MẶT (`src/face_guard.CongMat`). BẮT BUỘC — `bam` vẫn
                               # là "tracking" khi cổng ẩn mask ⇒ thiếu hai khoá này thì một phiên
                               # ẩn 40 % số frame TRÔNG Y HỆT phiên không ẩn.
                               "bam_mat", "bam_mat_n",
                               # 28-11 vòng 5 (review độc lập, P2): "cổng bị TẮT vì ô CHỌN phủ
                               # mặt" khác "cổng bật, chưa gặp mặt" — cả hai đều `bam_mat_n = 0`
                               # nếu thiếu khoá này. `cong_mat_ms` = chi phí cổng bước gần nhất.
                               "cong_mat_tat_do_o_chon", "cong_mat_ms"}
        cho_phep = bat_buoc | {"chan_doan_lk", "bam", "bam_ly_do", "bam_no_evidence_n"}
        assert bat_buoc <= set(status), f"thiếu khoá: {bat_buoc - set(status)}"
        la = set(status) - cho_phep
        assert not la, f"khoá lạ chưa khai báo trong allowlist: {la}"

    def test_file_duoc_lap_lai_khi_chay_lien_tuc(self, video_source, tmp_path):
        """Video 6 frame nhưng chạy liên tục → phải lặp lại, không dừng ở frame 6."""
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 5, "y": 5, "w": 20, "h": 16}),
                                     encoding="utf-8")
        stats = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path)).run(
            stop_event=_StopAfter(15)
        )
        assert stats.frames >= 10

    def test_stop_event_dung_vong_lap(self, video_source, tmp_path):
        stats = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path)).run(
            stop_event=_StopAfter(3)
        )
        assert stats.state == STATE_STOPPED


class _StopAfter:
    """stop_event giả: set sau N lần kiểm tra (để test vòng lặp có đường thoát)."""

    def __init__(self, checks):
        self._left = checks

    def is_set(self):
        self._left -= 1
        return self._left <= 0


class TestReadBbox:
    @pytest.mark.parametrize("payload", [
        {}, {"x": 0, "y": 0, "w": 0, "h": 5}, {"x": "a"}, None,
    ])
    def test_bbox_hong_tra_none(self, tmp_path, payload):
        path = tmp_path / BBOX_NAME
        if payload is not None:
            path.write_text(json.dumps(payload), encoding="utf-8")
        assert read_bbox(path) is None

    def test_bbox_hop_le(self, tmp_path):
        path = tmp_path / BBOX_NAME
        path.write_text(json.dumps({"x": 1, "y": 2, "w": 30, "h": 40}), encoding="utf-8")
        assert read_bbox(path) == (1, 2, 30, 40)

    def test_read_selection_co_points_va_labels(self, tmp_path):
        from src.live_tracking import read_selection

        path = tmp_path / BBOX_NAME
        payload = {
            "x": 10, "y": 20, "w": 30, "h": 40,
            "points": [[25.0, 35.0], [5.0, 5.0]],
            "labels": [1, 0],
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        sel = read_selection(path)
        assert sel is not None
        assert sel.bbox == (10, 20, 30, 40)
        assert sel.points == [(25.0, 35.0), (5.0, 5.0)]
        assert sel.labels == [1, 0]

    def test_live_session_truyen_points_sang_engine_khi_co(self, video_source, tmp_path):
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession
        out = tmp_path / "live_points"
        out.mkdir(parents=True, exist_ok=True)
        payload = {
            "x": 5, "y": 5, "w": 20, "h": 16,
            "points": [[10.0, 10.0], [2.0, 2.0]],
            "labels": [1, 0],
        }
        (out / BBOX_NAME).write_text(json.dumps(payload), encoding="utf-8")

        class EngineWithPoints(FakeEngine):
            def __init__(self):
                super().__init__()
                self.received_points = None
                self.received_labels = None

            def start(self, frame, bbox, points=None, labels=None):
                self.received_points = points
                self.received_labels = labels
                return super().start(frame, bbox)

        engine = EngineWithPoints()
        cfg = LiveTrackConfig(source=video_source, out_dir=out, display_fps=100,
                              vos_every=1, stop_after_frames=2)
        LiveTrackingSession(engine, cfg).run()
        assert engine.received_points == [(10.0, 10.0), (2.0, 2.0)]
        assert engine.received_labels == [1, 0]


class TestHangSoTrangThai:
    def test_cac_trang_thai_duoc_dung_dung_ten(self):
        assert (STATE_WAITING, STATE_TRACKING, STATE_ERROR, STATE_STOPPED) == (
            "waiting_selection", "tracking", "error", "stopped",
        )


class TestLenhWorker:
    def test_lenh_chua_source_outdir_va_image_size(self, tmp_path):
        from src.worker import build_live_worker_command

        argv = build_live_worker_command("0", tmp_path, image_size=192, repo_root=tmp_path)
        cmd = argv[2]
        assert argv[0] == "bash"
        assert "conda activate samurai" in cmd
        assert "tools/live_worker.py" in cmd
        assert "--source 0" in cmd
        assert "--out-dir" in cmd
        assert "--image-size 192" in cmd

    def test_khong_truyen_image_size_khi_none(self, tmp_path):
        from src.worker import build_live_worker_command

        assert "--image-size" not in build_live_worker_command("0", tmp_path,
                                                               repo_root=tmp_path)[2]


def _pre_select(out_dir, bbox=(20, 12, 10, 10)):
    """Ghi sẵn ô chọn (như người dùng đã kéo trên UI) để vào thẳng chế độ bám."""
    out_dir = out_dir if isinstance(out_dir, __import__("pathlib").Path) else __import__("pathlib").Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / BBOX_NAME).write_text(
        json.dumps({"x": bbox[0], "y": bbox[1], "w": bbox[2], "h": bbox[3]}), encoding="utf-8"
    )


class _SlowFakeEngine(FakeEngine):
    """Engine giả ĐẮT như SAM 2 thật: mỗi lần process "tốn" thời gian để lộ chi phí thật."""

    def __init__(self, cost_s=0.05):
        super().__init__()
        self.cost_s = cost_s

    def process(self, frame):
        import time

        time.sleep(self.cost_s)
        return super().process(frame)


@pytest.fixture
def textured_video(write_video, tmp_path):
    """Video có TEXTURE + ô sáng dịch dần: LK cần gradient mới bám được (nền phẳng thì LK bó tay)."""
    rng = np.random.default_rng(11)
    frames = []
    for step in range(12):
        frame = rng.integers(50, 110, size=(48, 64, 3), dtype=np.uint8)
        x = 20 + step
        frame[12:22, x:x + 10] = 230
        frames.append(frame)
    return str(write_video(tmp_path / "textured.mp4", np.stack(frames), fps=10))


class TestHybridVosAndLk:
    """Phase 4c: VOS cách quãng + LK lấp frame giữa (mask chỉ mới ở nhịp VOS)."""

    def test_chi_chay_vos_moi_n_frame(self, textured_video, tmp_path):
        engine = FakeEngine()
        out = tmp_path / "live"
        _pre_select(out)
        config = LiveTrackConfig(source=textured_video, out_dir=out,
                                 display_fps=100, vos_every=3, loop_files=True)
        stats = LiveTrackingSession(engine, config).run(stop_event=_StopAfter(24))

        # literal: start() 1 lần + process() cho các frame index chia hết cho 3
        assert stats.frames >= 11
        assert stats.vos_runs == engine.processed
        assert stats.vos_runs < stats.frames, "VOS phải chạy ÍT hơn số frame phát"
        assert stats.vos_runs <= stats.frames // 2

    def test_frame_lk_van_co_o_bao_va_mask(self, textured_video, tmp_path):
        """Frame LK phải cho ra ô bao + mask DỊCH theo (không phải mask cũ đứng yên)."""
        engine = FakeEngine()
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(engine, LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=4, loop_files=True))
        stats = session.run(stop_event=_StopAfter(24))

        assert stats.bbox[0] > 0            # ô bao vẫn tiến theo thời gian nhờ LK
        assert stats.lk_ms > 0             # có frame LK thật
        assert stats.vos_ms > 0            # và có frame VOS thật
        assert stats.lost_streak == 0

    def test_vos_every_1_thi_tat_lk(self, textured_video, tmp_path):
        engine = FakeEngine()
        out = tmp_path / "live"
        _pre_select(out)
        stats = LiveTrackingSession(engine, LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=1,
            loop_files=True)).run(stop_event=_StopAfter(8))

        assert stats.vos_runs == stats.frames      # VOS mỗi frame, không có frame LK
        assert stats.lk_ms == 0.0

    def test_hud_va_status_co_so_lieu_hai_nhip(self, textured_video, tmp_path):
        engine = FakeEngine()
        out = tmp_path / "live"
        _pre_select(out)
        LiveTrackingSession(engine, LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=3,
            loop_files=True)).run(stop_event=_StopAfter(20))

        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert status["vos_runs"] > 0
        assert status["frames"] > status["vos_runs"]
        assert status["vos_ms"] > 0
        # HUD phải tách nhịp VOS khỏi nhịp phát — không được gộp thành một con số FPS
        assert set(status) >= {"vos_fps", "vos_ms", "lk_ms"}

    def test_engine_dat_thi_display_fps_cao_hon_vos_fps(self, textured_video, tmp_path):
        """Bằng chứng cho mục tiêu Phase 4c: model tốn 50 ms nhưng vòng phát vẫn nhanh hơn."""
        engine = _SlowFakeEngine(cost_s=0.05)
        out = tmp_path / "live"
        _pre_select(out)
        stats = LiveTrackingSession(engine, LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=4,
            loop_files=True)).run(stop_event=_StopAfter(24))

        assert stats.measured_fps > stats.vos_fps, (
            f"hybrid không có tác dụng: display {stats.measured_fps} vs VOS {stats.vos_fps}")


class _BlinkingEngine(FakeEngine):
    """Engine giả NHẤP NHÁY: cứ mỗi lần gọi lại trả mask rỗng (mô phỏng model "chớp" mất vật)."""

    def __init__(self):
        super().__init__()
        self._blink = False

    def process(self, frame):
        result = super().process(frame)
        self._blink = not self._blink
        if self._blink:
            result.mask = np.zeros(frame.shape[:2], dtype=bool)
        return result


class TestMaskStability:
    """Phase 4d: làm mượt mask + đo độ ổn định (IoU giữa hai mask VOS liên tiếp)."""

    def _run(self, tmp_path, engine, smoothing):
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(engine, LiveTrackConfig(
            source=str(tmp_path / "x.mp4"), out_dir=out, display_fps=100, vos_every=1,
            loop_files=True, mask_smoothing=smoothing))
        drawn = []
        session._annotate = lambda frame, result, _d=drawn: (
            _d.append(getattr(result, "mask", None)), frame.copy())[1]
        stats = session.run(stop_event=_StopAfter(10))
        return stats, drawn

    def test_lam_muot_khong_de_mask_chop_tat(self, textured_video, tmp_path, monkeypatch):
        monkeypatch.setattr(LiveTrackConfig, "source", str(textured_video), raising=False)
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(_BlinkingEngine(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=1,
            loop_files=True, mask_smoothing=0.5))
        drawn = []
        session._annotate = lambda frame, result, _d=drawn: (
            _d.append(getattr(result, "mask", None)), frame.copy())[1]
        session.run(stop_event=_StopAfter(12))

        assert drawn, "phải có frame được vẽ"
        # bỏ frame đầu (chưa có mẫu để trộn) — các frame sau không được TẮT hẳn
        assert all(m is not None and m.any() for m in drawn[1:]), \
            "mask chớp tắt lọt ra màn hình dù đã bật làm mượt"

    def test_tat_lam_muot_thi_mask_chop_van_lo_ra(self, textured_video, tmp_path):
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(_BlinkingEngine(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=1,
            loop_files=True, mask_smoothing=1.0))
        drawn = []
        session._annotate = lambda frame, result, _d=drawn: (
            _d.append(getattr(result, "mask", None)), frame.copy())[1]
        stats = session.run(stop_event=_StopAfter(12))

        assert any(m is not None and not m.any() for m in drawn), \
            "tắt làm mượt thì phải thấy đúng hiện tượng nhấp nháy (test đối chứng)"
        assert stats.stability is None or stats.stability < 1.0, \
        "mask nhấp nháy ⇒ stability < 1 (None = chưa có mẫu, cũng không phải 1,0)"

    def test_status_co_do_on_dinh(self, textured_video, tmp_path):
        """`stability` phải NẰM TRONG khoảng và > 0 ở ca bình thường (metric bị gut = 0.0 phải đỏ)."""
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=2,
            loop_files=True))
        session.run(stop_event=_StopAfter(12))

        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert 0.0 <= status["stability"] <= 1.0
        assert status["stability"] > 0.5, (
            "FakeEngine dịch mask 1 px/lần ⇒ IoU phải cao; = 0 nghĩa là metric không được tính")
        assert status["empty_runs"] == 0


class _LostObjectEngine(FakeEngine):
    """Engine giả mô phỏng ĐÚNG hợp đồng thật: mất vật ⇒ mask rỗng + bbox (0,0,0,0).

    Đây là ca làm lộ lỗi P1 (review độc lập 08-11): bộ lọc mask dịch bộ tích luỹ theo bbox
    (0,0,0,0) nên "teleport" và hold không bao giờ chạy.
    """

    def __init__(self, *, lost_at=(2, 3, 6), cost_s=0.0):
        super().__init__()
        self._lost_at = set(lost_at)
        self._cost_s = cost_s

    def process(self, frame):
        import time

        if self._cost_s:
            time.sleep(self._cost_s)
        result = super().process(frame)
        if self.processed in self._lost_at:
            result.mask = np.zeros(frame.shape[:2], dtype=bool)
            result.bbox = (0, 0, 0, 0)      # hợp đồng thật của src/tracker_engine.py
        return result


class TestLoiReviewDocLap:
    """Test hồi quy cho các lỗi do review độc lập tìm ra (P1 + nhóm P2)."""

    def test_p1_mask_rong_kem_bbox_0_khong_teleport_bo_loc(self, textured_video, tmp_path):
        """P1: VOS trả mask rỗng + bbox (0,0,0,0) ⇒ hold phải GIỮ mask ở ĐÚNG vị trí cũ."""
        engine = _LostObjectEngine(lost_at=(2,))
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(engine, LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=1,
            loop_files=True, mask_smoothing=0.5))
        drawn = []
        session._annotate = lambda frame, result, _d=drawn: (
            _d.append(getattr(result, "mask", None)), frame.copy())[1]
        stats = session.run(stop_event=_StopAfter(10))

        assert stats.mask_holds >= 1, "lần mask rỗng đầu tiên phải được GIỮ, không được tắt ngay"
        assert stats.mask_drops == 0, "một lần chớp không được tính là mất dấu"
        # KHÔNG được teleport: MỌI mask đã vẽ phải nằm quanh vị trí cũ, không nhảy về góc (0,0).
        # (Quét toàn bộ thay vì `drawn[2]`: index phụ thuộc frame start() nên test cũ xanh cả khi
        # revert fix — review lần 2 chỉ ra.)
        for index, mask in enumerate(drawn):
            assert mask is not None and mask.any(), f"frame {index}: mask bị tắt dù chưa quá max_hold"
            ys, xs = np.nonzero(mask)
            assert xs.min() > 5 and ys.min() > 5, (
                f"frame {index}: mask nhảy về góc khung (x={xs.min()}, y={ys.min()}) — bộ lọc bị teleport")

    def test_p1_mat_dau_lien_tuc_thi_van_tat_sau_max_hold(self, textured_video, tmp_path):
        engine = _LostObjectEngine(lost_at=(2, 3, 4, 5, 6, 7))
        out = tmp_path / "live"
        _pre_select(out)
        stats = LiveTrackingSession(engine, LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=1,
            loop_files=True, mask_smoothing=0.5)).run(stop_event=_StopAfter(9))

        assert stats.mask_drops >= 1, "mất dấu thật (nhiều lần liên tiếp) phải tắt mask"

    def test_p2_duong_hybrid_that_su_co_lam_muot(self, textured_video, tmp_path):
        """P2: bug cũ là `_store_vos` không gọi `_smooth` ⇒ hybrid KHÔNG hề làm mượt mà CI vẫn xanh."""
        engine = _LostObjectEngine(lost_at=tuple(range(2, 9)), cost_s=0.01)
        out = tmp_path / "live"
        _pre_select(out)
        stats = LiveTrackingSession(engine, LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=2,
            loop_files=True, mask_smoothing=0.5)).run(stop_event=_StopAfter(20))

        assert stats.vos_runs > 1 and stats.frames > stats.vos_runs
        assert stats.mask_holds >= 1, "đường hybrid phải áp dụng bộ lọc (nếu không là tái phát bug P2)"
        assert stats.mask_drops >= 1

    def test_p2_stability_khong_bao_100_phan_tram_khi_mat_dau(self, textured_video, tmp_path):
        """P2: hai mask RỖNG liên tiếp có IoU = 1,0 ⇒ UI báo 'ổn định 100 %' khi mất dấu hoàn toàn."""
        engine = _LostObjectEngine(lost_at=tuple(range(2, 30)))
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(engine, LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=1, loop_files=True))
        stats = session.run(stop_event=_StopAfter(12))

        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert status["empty_runs"] >= 2, "phải đếm số lần VOS trả mask rỗng"
        # `stability` có thể là `None` (chưa có mẫu nào) — cả hai đều KHÔNG được là "ổn định 100 %".
        assert status["stability"] is None or status["stability"] < 0.999, \
            "mất dấu mà báo stability = 1,0 là số liệu sai"
        assert stats.empty_runs >= 2

    def test_p2_loi_trong_luong_vos_phai_thanh_state_error(self, textured_video, tmp_path):
        class _BrokenEngine(FakeEngine):
            def process(self, frame):
                if self.processed >= 2:
                    raise RuntimeError("hết RAM (giả lập)")
                return super().process(frame)

        out = tmp_path / "live"
        _pre_select(out)
        stats = LiveTrackingSession(_BrokenEngine(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=2,
            loop_files=True)).run(stop_event=_StopAfter(50))

        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert status["state"] == STATE_ERROR, "luồng VOS chết mà báo 'tracking' là phát mask chết"
        assert "model lỗi" in status["message"]
        assert stats.state == STATE_ERROR

    def test_p2_loi_trong_callback_luong_vos_cung_phai_bao_error(self, textured_video, tmp_path):
        """Lỗi ở `_store_vos`/`_smooth` (dữ liệu model bất thường) — không chỉ `process` — cũng phải
        thành `state=error`; trước đây `_on_result` nằm NGOÀI try/except nên thread chết im lặng."""
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(_LostObjectEngine(lost_at=(1, 2, 3), cost_s=0.01),
                                       LiveTrackConfig(source=textured_video, out_dir=out,
                                                       display_fps=100, vos_every=2,
                                                       loop_files=True))
        calls = {"n": 0}
        original = session._smooth

        def exploding(result):
            calls["n"] += 1
            if calls["n"] >= 2:
                raise RuntimeError("dữ liệu model bất thường (giả lập)")
            return original(result)

        session._smooth = exploding
        stats = session.run(stop_event=_StopAfter(40))

        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert status["state"] == STATE_ERROR
        assert "model lỗi" in status["message"]
        assert stats.state == STATE_ERROR

    def test_p2_stability_shown_khong_bao_100_phan_tram_khi_trong(self, textured_video, tmp_path):
        """`stability_shown` là metric anh em của `stability` — phải cùng guard (review lần 2)."""
        engine = _LostObjectEngine(lost_at=tuple(range(2, 30)))
        out = tmp_path / "live"
        _pre_select(out)
        LiveTrackingSession(engine, LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=1,
            loop_files=True, mask_smoothing=0.5)).run(stop_event=_StopAfter(14))

        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert status["empty_runs"] >= 2
        assert status["stability_shown"] is not None and status["stability_shown"] < 0.999, \
            "màn hình trống mà báo IoU 1,0 là số liệu sai (None = chưa đo cũng không đạt)"

    def test_p3_o_bao_mong_1px_van_duoc_coi_la_hop_le(self):
        from src.live_tracking import _bbox_hop_le

        assert _bbox_hop_le((10, 10, 10, 40))     # mask 1 cột
        assert _bbox_hop_le((10, 10, 40, 10))     # mask 1 hàng
        assert not _bbox_hop_le((0, 0, 0, 0))     # mask rỗng
        assert not _bbox_hop_le((5, 5, 3, 9))     # toạ độ đảo
        assert not _bbox_hop_le(None)

    def test_p2_mask_smoothing_0_bi_tu_choi_ro_rang(self, textured_video, tmp_path):
        with pytest.raises(ValueError, match="mask_smoothing"):
            LiveTrackConfig(source=textured_video, out_dir=tmp_path / "x", mask_smoothing=0.0)

    def test_p2_vos_every_0_bi_tu_choi(self, textured_video, tmp_path):
        with pytest.raises(ValueError, match="vos_every"):
            LiveTrackConfig(source=textured_video, out_dir=tmp_path / "x", vos_every=0)

    def test_p3_trang_thai_loading_cung_bo_khoa_voi_phien_chay(self, textured_video, tmp_path):
        """P3: hai tác giả của status.json ⇒ người đọc trong lúc nạp model thấy schema khác."""
        from src.live_tracking import LiveTrackStats, status_payload
        from tools.live_worker import _write_loading

        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        _write_loading(out, "Đang nạp model...")
        loading = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))

        assert set(loading) == set(status_payload(LiveTrackStats()))
        assert loading["state"] == "loading"

    def test_p3_loading_cung_ghi_thiet_bj(self, textured_video, tmp_path):
        """Ticket 21: giai đoạn nạp model (20–240 s) cũng phải nói đang nạp cho CPU hay GPU."""
        from tools.live_worker import _write_loading

        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        _write_loading(out, "Đang nạp model...", device="cuda")
        loading = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert loading["state"] == "loading"
        assert loading["device"] == "cuda"

    def test_p3_loading_khong_truyen_device_thi_la_chua_biet(self, tmp_path):
        """Quên truyền `device` ⇒ file nói **chưa biết** (`""`), không được đoán "cpu" (P3 12-11)."""
        from tools.live_worker import _write_loading

        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        _write_loading(out)
        loading = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert loading["device"] == ""

    def test_p3_lk_mat_dau_thi_tra_ve_o_bao_cu_khong_bia(self, textured_video, tmp_path):
        """LK fail (nền phẳng) không được crash và không được bịa vị trí mới."""
        from src.light_tracker import LkBoxTracker

        class _FlatEngine(_LostObjectEngine):
            def __init__(self):
                super().__init__(lost_at=())

        class _BlindLk(LkBoxTracker):
            def update(self, gray):
                return None, False

        out = tmp_path / "live"
        _pre_select(out)
        stats = LiveTrackingSession(_FlatEngine(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=3,
            loop_files=True), lk_tracker=_BlindLk()).run(stop_event=_StopAfter(12))

        assert stats.frames > 0
        assert stats.bbox[2] > stats.bbox[0]        # ô bao vẫn hợp lệ (lấy từ lần VOS)


class TestCoLenhWorker:
    """`build_live_worker_command` phải chuyển đúng tham số hybrid xuống CLI (P2 review 08-11)."""

    def test_truyen_vos_every_va_mask_smoothing(self, tmp_path):
        from src.worker import build_live_worker_command

        argv = build_live_worker_command("0", tmp_path, vos_every=3, mask_smoothing=0.5,
                                         repo_root=tmp_path)
        joined = " ".join(argv)
        assert "--vos-every 3" in joined
        assert "--mask-smoothing 0.5" in joined

    def test_khong_truyen_thi_de_mac_dinh_cua_cli(self, tmp_path):
        """None = để CLI quyết định (vos_every 3, mask_smoothing 1.0 = tắt) — không ghi đè."""
        from src.worker import build_live_worker_command

        joined = " ".join(build_live_worker_command("0", tmp_path, repo_root=tmp_path))
        assert "--vos-every" not in joined
        assert "--mask-smoothing" not in joined


class TestVeSinhWorkerCu:
    """Worker mồ côi (uvicorn --reload) phải bị dọn trước khi mở phiên mới (review 08-11 vòng đời)."""

    def _spawn_fake_worker(self, tmp_path):
        """Tiến trình giả có 'live_worker' trong cmdline (đúng điều kiện nhận diện)."""
        import subprocess
        import sys

        # argv giống worker thật: có phần tử tên `live_worker.py` + cờ `--out-dir <dir>`
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)", "live_worker.py",
             "--out-dir", str(tmp_path)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
        )
        return proc

    def test_reap_worker_cu_con_song(self, tmp_path):
        from src.api.adapters.worker_source import PID_NAME, WorkerFrameSource

        proc = self._spawn_fake_worker(tmp_path)
        try:
            (tmp_path / PID_NAME).write_text(str(proc.pid), encoding="utf-8")
            WorkerFrameSource("0", out_dir=tmp_path)._prepare_dir()

            # `SIGTERM` là bất đồng bộ: đọc `poll()` NGAY sau khi gửi thì dưới tải của full suite
            # (1917 test) tiến trình chưa kịp chết ⇒ test flaky (gặp 24-11 khi chạy cả bộ, chạy
            # riêng thì luôn xanh). Chờ CÓ HẠN 5 s — vẫn là khẳng định "phải bị dọn", chỉ không đòi
            # nó xảy ra trong cùng một micro giây.
            for _ in range(100):
                if proc.poll() is not None:
                    break
                time.sleep(0.05)
            assert proc.poll() is not None, "worker cũ còn sống phải bị dọn"
            assert not (tmp_path / PID_NAME).exists()
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)

    def test_khong_giet_pid_bi_tai_su_dung(self, tmp_path):
        """pidfile trỏ vào tiến trình KHÔNG phải live_worker (pid reuse) ⇒ không được kill."""
        import subprocess
        import sys

        from src.api.adapters.worker_source import PID_NAME, WorkerFrameSource

        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        try:
            (tmp_path / PID_NAME).write_text(str(proc.pid), encoding="utf-8")
            WorkerFrameSource("0", out_dir=tmp_path)._prepare_dir()
            assert proc.poll() is None, "không được giết tiến trình lạ trùng pid"
        finally:
            proc.kill()
            proc.wait(timeout=5)

    def test_khong_giet_tien_trinh_chi_khop_chuoi_live_worker(self, tmp_path):
        """`grep live_worker` / `vim tools/live_worker.py` cũng khớp substring ⇒ phải bị chặn."""
        import subprocess
        import sys

        from src.api.adapters.worker_source import PID_NAME, WorkerFrameSource

        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)",
                                  "grep", "live_worker", "--out-dir", str(tmp_path)],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
        try:
            (tmp_path / PID_NAME).write_text(str(proc.pid), encoding="utf-8")
            WorkerFrameSource("0", out_dir=tmp_path)._prepare_dir()
            assert proc.poll() is None, "chỉ khớp CHUỖI 'live_worker' thì không được coi là worker"
        finally:
            proc.kill()
            proc.wait(timeout=5)

    def test_khong_giet_worker_cua_thu_muc_khac(self, tmp_path):
        """Hai instance API dùng chung /dev/shm: không được giết worker của instance kia."""
        import subprocess
        import sys

        from src.api.adapters.worker_source import PID_NAME, WorkerFrameSource

        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)",
                                 "live_worker.py", "--out-dir", str(tmp_path / "khac")],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        try:
            (tmp_path / PID_NAME).write_text(str(proc.pid), encoding="utf-8")
            WorkerFrameSource("0", out_dir=tmp_path)._prepare_dir()
            assert proc.poll() is None, "worker của thư mục KHÁC phải được để yên"
        finally:
            proc.kill()
            proc.wait(timeout=5)

    def test_reap_khong_cho_zombie_5_giay(self, tmp_path, monkeypatch):
        """Vòng chờ cũ coi zombie là 'còn sống' ⇒ luôn đợi đủ 5 s (review 08-11).

        Ticket #34: ngưỡng thời gian **không được** là "ngân sách của reaper" (TERM+KILL = 3 s) — hồi
        quy "zombie tính là sống" chỉ tốn đúng 2 + 1 = 3 s, tức lọt qua trần 4 s (P1 review 17-11).
        Nay bám **hành vi**, hai lớp:
        1. spy `_wait_pid_gone`: lần chờ ĐẦU phải trả `True` (worker giả chết ngay ở SIGTERM) ⇒ không
           được leo thang SIGKILL;
        2. `elapsed < TERM_WAIT_S`: không có đường hợp lệ nào tiêu hết 2 s (đo thật 0,22 s).

        `proc.poll() is not None` chỉ nói "đã bị giết rồi (poll thấy thoát)" — chính `poll()` mới là
        thứ reap, nên nó KHÔNG chứng minh reaper đã chờ tới khi chết; phần đó do 2 lớp trên lo.
        """
        import time

        from src.api.adapters import worker_source
        from src.api.adapters.worker_source import PID_NAME, TERM_WAIT_S, WorkerFrameSource

        goi: list = []
        goc_wait = worker_source._wait_pid_gone        # patch trên MODULE: `_terminate_process` đọc global
        monkeypatch.setattr(worker_source, "_wait_pid_gone",
                            lambda pid, timeout: (goi.append(timeout), goc_wait(pid, timeout))[1])

        proc = self._spawn_fake_worker(tmp_path)
        try:
            (tmp_path / PID_NAME).write_text(str(proc.pid), encoding="utf-8")
            began = time.perf_counter()
            WorkerFrameSource("0", out_dir=tmp_path)._prepare_dir()
            elapsed = time.perf_counter() - began

            assert proc.poll() is not None, "tiến trình phải bị giết (poll() thấy đã thoát)"
            assert goi[:1] == [TERM_WAIT_S], f"lần chờ đầu phải là TERM_WAIT_S; nhận {goi}"
            assert len(goi) == 1, (
                f"reaper phải thấy tiến trình chết ngay ở SIGTERM; đây đã leo thang thêm {len(goi) - 1} "
                "lần (SIGKILL) — dấu hiệu `_pid_alive` tính zombie là còn sống")
            assert elapsed < TERM_WAIT_S, (
                f"reap mất {elapsed:.2f} s (>= TERM_WAIT_S = {TERM_WAIT_S} s ⇒ đã chờ hết hạn mức, "
                "dấu hiệu chờ zombie)")
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)

    def test_pid_alive_tinh_zombie_la_da_chet(self):
        """`_pid_alive` là hàm mà hồi quy của nó biến mọi lần reap thành "chờ 3 s" (ticket #34).

        Tiền đề của test: tiến trình con đã thoát nhưng CHƯA được `wait()` ⇒ `/proc/<pid>` vẫn tồn tại
        ở trạng thái `Z`. Nếu `_pid_alive` chỉ kiểm `/proc` (không kiểm state) thì nó nói "còn sống".
        """
        import subprocess
        from pathlib import Path

        from src.api.adapters.worker_source import _pid_alive

        proc = subprocess.Popen(["true"])
        try:
            assert Path(f"/proc/{proc.pid}/stat").exists(), "tiền đề: /proc còn tồn tại sau khi thoát"
            # Chờ tới khi hạt nhân đánh dấu `Z` (thoát nhưng chưa reap).
            for _ in range(100):
                state = Path(f"/proc/{proc.pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
                if state == "Z":
                    break
                time.sleep(0.01)
            assert state == "Z", f"chưa thành zombie (state={state})"
            assert _pid_alive(proc.pid) is False, "zombie phải tính là ĐÃ CHẾT"
        finally:
            proc.wait(timeout=5)

    def test_pidfile_hong_thi_bo_qua(self, tmp_path):
        from src.api.adapters.worker_source import PID_NAME, WorkerFrameSource

        (tmp_path / PID_NAME).write_text("không phải số", encoding="utf-8")
        WorkerFrameSource("0", out_dir=tmp_path)._prepare_dir()      # không được ném


class TestMaskLechKichThuoc:
    """Nguồn đổi độ phân giải giữa phiên (relay snapshot, điện thoại xoay) ⇒ không IndexError."""

    def test_annotate_bo_mask_sai_kich_thuoc(self):
        from src.live_tracking import _FrameResult, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        cfg = LiveTrackConfig(source="x", out_dir="/tmp/khong-dung", vos_every=1)
        session = LiveTrackingSession(_Noop(), cfg)
        frame = np.zeros((48, 64, 3), np.uint8)
        wrong = np.zeros((100, 100), bool)          # mask của độ phân giải khác
        wrong[10:20, 10:20] = True

        image = session._annotate(frame, _FrameResult(1, (10, 10, 20, 20), wrong, 1.0))
        assert image.shape == frame.shape           # không ném, không vẽ mask sai


class TestDriftVaTuoiMask:
    """`drift_iou` (nội suy LK lệch bao nhiêu) + `mask_age` — câu hỏi nền của kiến trúc hybrid.

    Các test dưới đây cố tình khoá bằng **số literal / số đếm mẫu**, không so hai lần chạy với
    nhau: bản trước so `vos_every=1` với `vos_every=6` nên vẫn XANH khi xoá sạch tính năng (cả hai
    vế đều 0,0) — review 08-11 bắt đúng lỗi đó.
    """

    def test_iou_bbox_toa_do_bao_gom(self):
        from src.live_tracking import _bbox_iou

        assert _bbox_iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
        assert _bbox_iou((0, 0, 10, 10), (11, 11, 21, 21)) == 0.0
        # (0,0)-(10,10) ∩ (5,0)-(15,10): 6 cột × 11 hàng = 66; mỗi hộp 121 ⇒ 66/176
        assert _bbox_iou((0, 0, 10, 10), (5, 0, 15, 10)) == pytest.approx(66 / 176)

    def test_o_bao_suy_bien_tra_none_khong_tra_0(self):
        """Toạ độ bao gồm ⇒ hộp 1 px rộng vẫn CÓ diện tích (IoU 1,0 khi trùng nhau).

        Còn hộp đảo (`x2 < x1`) thì không đủ tin để chấm ⇒ trả `None` cho bên gọi BỎ mẫu, thay vì
        trả 0,0 (0,0 sẽ bị tính là "nội suy lệch hoàn toàn").
        """
        from src.live_tracking import _bbox_iou

        assert _bbox_iou((10, 10, 10, 40), (10, 10, 10, 40)) == 1.0
        assert _bbox_iou((10, 10, 5, 5), (10, 10, 5, 5)) is None

    def test_measure_drift_bang_iou_tinh_tay(self, tmp_path):
        """Đo drift = IoU(ô bao ĐÃ PHÁT ở frame đó, ô bao VOS sửa lại) — sai 1 đơn vị là đỏ."""
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3))
        session._shown_by_frame.append((7, (0, 0, 10, 10)))
        session._measure_drift(7, _Result(0, (5, 0, 15, 10), None))

        assert session._stats.drift_n == 1
        assert session._stats.drift_iou == pytest.approx(66 / 176, abs=1e-3)

    def test_drift_bo_qua_khi_frame_khong_co_trong_lich_su(self, tmp_path):
        """Không có ô bao đã phát ở frame đó ⇒ KHÔNG có mẫu (không suy ra từ frame khác)."""
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3))
        session._shown_by_frame.append((7, (0, 0, 10, 10)))
        session._measure_drift(8, _Result(0, (5, 0, 15, 10), None))

        assert session._stats.drift_n == 0
        assert session._stats.drift_iou is None

    def test_mask_rong_khong_vao_mau_drift(self, tmp_path):
        """Mask rỗng ⇒ bbox (0,0,0,0): bỏ mẫu drift, KHÔNG ghi điểm 0 — nhưng VẪN có dòng CSV.

        Dòng đó (`empty=1`, `drift_iou` trống) là bằng chứng "VOS mất dấu" — thiếu nó thì cột
        `empty` luôn 0 và `% cửa sổ báo oan` không tách được "model mất vật" khỏi "LK trôi".
        """
        from src.drift_samples import read_samples

        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3))
        session._shown_by_frame.append((1, None))
        session._measure_drift(1, _Result(0, (0, 0, 0, 0), None))
        session._shown_by_frame.append((2, (5, 5, 15, 15)))
        session._measure_drift(2, _Result(0, (0, 0, 0, 0), None))

        assert session._stats.drift_n == 0
        rows = read_samples(out / "drift_samples.csv")
        assert len(rows) == 2
        assert [row["empty"] for row in rows] == [None, None]   # `mask=None` ⇒ chưa đo, không phải 0
        assert all(row["drift_iou"] is None for row in rows)

    def test_mask_rong_co_that_thi_dong_csv_ghi_empty_1(self, tmp_path):
        """`mask` là mảng RỖNG (engine trả mask) ⇒ dòng CSV phải ghi `empty=1`.

        Đây là lỗi gặp thật khi đo 13-11: binh2 có 81 lần VOS trả mask rỗng trong `status.json`,
        nhưng CSV (chỉ ghi mẫu CÓ drift) báo `empty_frac = 0,0` ⇒ đọc thành "model không mất dấu
        lần nào", ngược hẳn sự thật.
        """
        from src.drift_samples import read_samples

        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3))
        rong = np.zeros((32, 32), bool)
        session._shown_by_frame.append((3, None))
        session._measure_drift(3, _Result(0, (0, 0, 0, 0), rong), seq=7)

        rows = read_samples(out / "drift_samples.csv")
        assert len(rows) == 1
        assert rows[0]["empty"] is True and rows[0]["seq"] == 7
        assert rows[0]["drift_iou"] is None           # không chấm drift khi không có vật

    def test_tat_lk_thi_khong_do_drift(self, tmp_path):
        """`vos_every=1`: không có nội suy ⇒ không được gọi đó là drift (nếu không "tắt LK" trông tốt hơn)."""
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=1))
        session._shown_by_frame.append((3, (0, 0, 10, 10)))
        session._measure_drift(3, _Result(0, (5, 0, 15, 10), None))

        assert session._stats.drift_n == 0
        assert session._stats.drift_iou is None

    def test_tuoi_mask_literal_va_gom_ca_vos_ms(self, tmp_path):
        """Mẫu 100 ms, `vos_ms=100` ⇒ age 100,0 ms, total 200,0 ms, p95 = 200,0 ms.

        Số mẫu phải >= `_STAT_MIN_SAMPLES` (30): với n = 10, `np.percentile(v, 95)` lấy chỉ số 8,55
        ⇒ gần như **max** của 10 mẫu, công bố nó thành "p95" là lỗi trung thực (review 09-11).
        """
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3))
        for _ in range(10):
            session._note_mask_age(0.100, vos_ms=100.0)

        assert session._stats.age_n == 10
        assert session._stats.mask_age_ms == pytest.approx(100.0)
        assert session._stats.mask_age_total_ms == pytest.approx(200.0)
        assert session._stats.mask_age_p95 is None       # 10 < 30 mẫu ⇒ chưa công bố phân vị

        for _ in range(20):
            session._note_mask_age(0.100, vos_ms=100.0)
        assert session._stats.age_n == 30
        assert session._stats.mask_age_p95 == pytest.approx(200.0)

    def test_tuoi_mask_chua_du_mau_thi_p95_la_none(self, tmp_path):
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3))
        session._note_mask_age(0.050, vos_ms=10.0)

        assert session._stats.age_n == 1
        assert session._stats.mask_age_p95 is None       # 1 mẫu chưa đủ để nói p95

    @pytest.mark.parametrize("every", [1, 6])
    def test_age_n_phan_biet_chua_do_voi_do_duoc(self, textured_video, tmp_path, every):
        """`age_n = 0` ⇒ CHƯA ĐO. Xoá tính năng thì `vos_every=6` cũng ra 0 ⇒ test này đỏ.

        `vos_every=1` nay CŨNG phải đo tuổi mask (ticket #24 — trước đây nhánh inline không ghi gì,
        nên HUD im lặng ở đúng cấu hình đã dùng để đo mIoU fixture). Tuổi ở đường đơn luồng là 0 vì
        frame vừa VOS chính là frame đang phát.
        """
        out = tmp_path / f"live{every}"
        _pre_select(out)
        LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=every,
            loop_files=True)).run(stop_event=_StopAfter(25))

        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert status["age_n"] > 0, f"vos_every={every} phải đo được tuổi mask (ticket #24)"
        # BẤT BIẾN: mỗi frame PHÁT ghi ĐÚNG MỘT mẫu tuổi mask (kể cả frame `engine.start()`), ở cả
        # hai đường — thêm một `_note_mask_age` thứ hai thì `age_n` vượt `frames` và `mask_age_p95`
        # lặng lẽ chứa mẫu trùng (P3 audit sau merge 17-11). Đây cũng là test chặn hồi quy cho
        # thay đổi `age_n` 59→60 của đường LK (AGENTS §6).
        # `age_n` là độ dài cửa sổ `deque(maxlen=_STAT_WINDOW)` ⇒ bất biến đúng là
        # `min(frames, _STAT_WINDOW)`, KHÔNG phải `frames` (phiên > 200 frame thì `age_n < frames` một
        # cách hợp lệ — P3 review 17-11).
        from src.live_tracking import _STAT_WINDOW

        assert status["age_n"] == min(status["frames"], _STAT_WINDOW), (
            f"age_n={status['age_n']} phải bằng min(frames={status['frames']}, {_STAT_WINDOW})")
        if every == 1:
            # Đơn luồng: tuổi = 0 (frame vừa VOS chính là frame đang phát) và KHÔNG có drift
            # (không nội suy LK ⇒ không có cặp VOS ↔ nội suy; bịa mẫu drift ở đây là làm sai số).
            assert status["mask_age_ms"] == 0
            assert status["drift_n"] == 0 and status["drift_iou"] is None
        else:
            assert status["mask_age_ms"] > 0
            assert 0 <= status["drift_iou"] <= 1


class TestDonWorkerCuPhaiChoChetThat:
    """`_terminate_process` phải trả về khi tiến trình ĐÃ chết, không phải ngay sau `kill`.

    Vì sao: lần chạy full suite 08-11 có test `test_reap_worker_cu_con_song` chập chờn — bản cũ
    gửi SIGKILL rồi `return` ngay, dưới tải tiến trình còn sống thêm vài chục ms ⇒ test (và
    `_reap_stale_worker`) thấy "vẫn sống" dù lệnh giết đã gửi. Test này khoá lại thứ tự đó bằng
    một tiến trình **bỏ qua SIGTERM** (buộc phải đi nhánh SIGKILL).
    """

    def test_tien_trinh_bo_qua_sigterm_van_bi_don_xong_truoc_khi_tra_ve(
            self, tmp_path, monkeypatch):
        import subprocess
        import sys

        from src.api.adapters import worker_source

        monkeypatch.setattr(worker_source, "TERM_WAIT_S", 0.2)   # giữ test nhanh
        proc = subprocess.Popen(
            [sys.executable, "-c",
             "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
        )
        try:
            import time as _time

            _time.sleep(0.3)                     # để tiến trình kịp đăng ký handler SIG_IGN
            worker_source.WorkerFrameSource._terminate_process(proc.pid)

            assert proc.poll() is not None, "trả về khi tiến trình còn sống — caller sẽ đọc dở"
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)


class TestCongBoStoppedTruocKhiJoinWorker:
    """P2 review 09-11: `stopped` phải được ghi TRƯỚC khi join luồng VOS.

    Cửa sổ nguy hiểm: `_stop_worker()` join tới 5 s (inference đang chạy). Trong lúc đó worker còn
    sống, `status.json` vẫn `tracking`, `frame.jpg` đứng ⇒ watchdog đọc ra "treo?" thay vì
    "phiên kết thúc" (báo lỗi sai cho một phiên kết thúc hoàn toàn bình thường).
    """

    def test_status_da_la_stopped_trong_luc_dang_join_worker(self, video_source, tmp_path,
                                                             monkeypatch):
        import threading

        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 5, "y": 5, "w": 20, "h": 16}),
                                     encoding="utf-8")
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path,
                                                            stop_after_frames=2))
        dang_join = threading.Event()
        cho_doc = threading.Event()
        trang_thai_luc_join = {}

        that = session._stop_worker

        def _stop_worker_cham():
            that()
            trang_thai_luc_join["state"] = json.loads(
                (out / STATUS_NAME).read_text(encoding="utf-8"))["state"]
            dang_join.set()
            cho_doc.wait(timeout=5)             # giữ "cửa sổ join" cho test đọc kịp

        monkeypatch.setattr(session, "_stop_worker", _stop_worker_cham)

        def _run():
            session.run()

        thread = threading.Thread(target=_run)
        thread.start()
        assert dang_join.wait(timeout=10), "không tới được nhánh finally"
        cho_doc.set()
        thread.join(timeout=10)

        assert trang_thai_luc_join["state"] == STATE_STOPPED, (
            "status.json vẫn chưa `stopped` khi đang join worker ⇒ watchdog sẽ báo 'treo?'")


class TestDemMatDauTheoCuaSo:
    """`empty_frac_window` — tỉ lệ lần VOS trả mask RỖNG trong 200 lần chạy GẦN NHẤT.

    Vì sao có: `empty_runs` là bộ đếm **trọn đời, không bao giờ giảm** ⇒ UI từng in "mất dấu: 26 lần"
    cho một sự việc đã qua (review 09-11, góc "chất lượng & số đo trung thực"). Tỉ lệ theo cửa sổ
    trở về 0 khi model bám lại được — đó mới là con số nói "hiện tại".
    """

    @staticmethod
    def _stats():
        from src.live_tracking import LiveTrackStats

        return LiveTrackStats()

    def _feed(self, session, empties, with_object):
        """Đẩy `empties` mẫu rỗng rồi `with_object` mẫu CÓ vật qua `_measure_stability`."""
        import numpy as np

        class _KetQua:
            def __init__(self, mask):
                self.mask = mask

        empty_mask = np.zeros((16, 16), bool)
        full_mask = np.ones((16, 16), bool)
        for _ in range(empties):
            session._measure_stability(_KetQua(empty_mask))
        for _ in range(with_object):
            session._measure_stability(_KetQua(full_mask))

    def _session(self, tmp_path):
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        out = tmp_path / "live"
        _pre_select(out)
        return LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3))

    def test_ti_le_cua_so_tro_ve_0_con_bo_dem_tron_doi_dung_yen(self, tmp_path):
        session = self._session(tmp_path)
        self._feed(session, empties=5, with_object=0)
        stats = session._stats
        assert stats.empty_runs == 5
        assert stats.empty_frac_window == 1.0            # 5/5
        assert stats.empty_window_n == 5

        # Model bám lại: 5 lần VOS CÓ vật ⇒ tỉ lệ GIẢM (5/10) trong khi bộ đếm trọn đời vẫn 5.
        self._feed(session, empties=0, with_object=5)
        stats = session._stats
        assert stats.empty_runs == 5                     # trọn đời: không giảm
        assert stats.empty_frac_window == 0.5            # cửa sổ: 5 rỗng / 10 lần gần nhất
        assert stats.empty_window_n == 10

    def test_ti_le_phan_anh_200_lan_gan_nhat(self, tmp_path):
        """Cửa sổ là `_STAT_WINDOW` = 200: mẫu cũ bị đẩy ra nên 200 lần có vật ⇒ về 0 tuyệt đối."""
        session = self._session(tmp_path)
        self._feed(session, empties=3, with_object=0)
        self._feed(session, empties=0, with_object=200)
        stats = session._stats
        assert stats.empty_runs == 3
        assert stats.empty_window_n == 200
        assert stats.empty_frac_window == 0.0

    def test_chua_du_5_mau_thi_none_chu_khong_phai_0(self, tmp_path):
        session = self._session(tmp_path)
        self._feed(session, empties=2, with_object=0)
        stats = session._stats
        assert stats.empty_window_n == 2
        assert stats.empty_frac_window is None           # "chưa đủ mẫu" ≠ "0 %"

    def test_payload_co_hai_truong_moi(self, tmp_path):
        from src.live_tracking import status_payload

        session = self._session(tmp_path)
        self._feed(session, empties=5, with_object=0)
        payload = status_payload(session._stats)
        assert payload["empty_frac_window"] == 1.0
        assert payload["empty_window_n"] == 5


class TestPhanViCanDuMau:
    """`_STAT_MIN_SAMPLES` = 30: với n = 5, "p05" là **min của 5 mẫu**, không phải phân vị."""

    def test_nguong_mau_cho_phan_vi_phai_la_30(self):
        """n = 5 thì `percentile(v, 5)` lấy chỉ số 0,2 ⇒ chính là MIN của 5 mẫu, không phải p05."""
        import numpy as np

        from src.live_tracking import _STAT_MIN_SAMPLES

        assert _STAT_MIN_SAMPLES >= 30
        # Chứng minh bằng số: p05 của 5 mẫu nằm GIỮA min và phần tử nhỏ thứ 2 (chỉ số 0,2) ⇒ nó chỉ
        # là "một mẫu xui", không phải phân vị. Với n = 200, p05 ≈ phần tử nhỏ thứ 10.
        values = [0.0, 0.5, 0.8, 0.9, 0.95]
        assert np.percentile(values, 5) < values[1]
        assert 9 <= np.percentile(list(range(200)), 5) <= 11

    def test_drift_p05_none_khi_it_mau_va_co_so_khi_du_mau(self, tmp_path):
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3))
        for value in (0.9, 0.9, 0.9, 0.9, 0.9):
            session._record_drift(value)
        assert session._stats.drift_n == 5
        assert session._stats.drift_iou_p05 is None      # 5 mẫu: "p05" sẽ là min ⇒ không công bố

        for value in [0.9] * 30:
            session._record_drift(value)
        assert session._stats.drift_n == 35
        assert session._stats.drift_iou_p05 == 0.9


class TestMotMauMoiLanVos:
    """`empty_window_n` phải = **số lần VOS đã chạy** (trần 200) — kiểm qua ĐƯỜNG THẬT, không
    gọi thẳng `_measure_stability` (bản trước chỉ test hàm phụ, nên double-push vẫn xanh — review
    09-11 vòng 2, P3)."""

    @pytest.mark.parametrize("vos_every", [1, 3])
    def test_so_mau_bang_so_lan_vos(self, video_source, tmp_path, vos_every):
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 5, "y": 5, "w": 20, "h": 16}),
                                     encoding="utf-8")
        # 30 frame (11 lần VOS ở vos_every=3) — KHÔNG dùng 12: `_VosWorker.submit` là
        # last-writer-wins nên 1 lần bị gộp là rơi xuống dưới ngưỡng 5 mẫu ⇒ test flaky (review
        # 09-11 vòng 3, P3).
        frames = 30
        # `_config` đã đặt vos_every=1; tự dựng config để tham số hoá được
        from src.live_tracking import LiveTrackConfig

        config = LiveTrackConfig(source=video_source, out_dir=out, display_fps=100,
                                 vos_every=vos_every, stop_after_frames=frames)
        LiveTrackingSession(FakeEngine(), config).run()
        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))

        assert status["vos_runs"] > 0
        assert status["empty_window_n"] == min(200, status["vos_runs"]), (
            f"empty_window_n={status['empty_window_n']} khác vos_runs={status['vos_runs']} "
            "⇒ có lần VOS không được đếm hoặc bị đếm hai lần")
        # Engine giả luôn trả mask có vật ⇒ không có mẫu rỗng nào trong cửa sổ.
        assert status["empty_frac_window"] == 0.0
        assert status["empty_runs"] == 0


class TestCuaSoThongKeChiMotNguonGhiTrongLock:
    """Ticket 17 + 20: MỌI cửa sổ thống kê chỉ được ghi khi đang giữ `_stats_lock`.

    `_drift_window` từng có nguồn ghi **ngoài** lock trong khi `_apply_drift_locked` duyệt deque
    bằng `np.fromiter` **trong** lock ⇒ `RuntimeError: deque mutated during iteration` ⇒ luồng VOS
    chết giữa lúc chạy (ticket 17). Ticket 20 chỉ ra `_shown_iou_window` và `_age_window` còn đúng
    mẫu code đó (hôm nay mỗi cửa sổ chỉ có một luồng ghi nên chưa nổ, nhưng mẫu sai sẽ bị copy).

    Test phải **thấy lỗi trước khi sửa** (đã kiểm: đỏ khi trả `append` ra ngoài lock), không chỉ xanh.
    """

    @staticmethod
    def _lenh_ghi(ten, session):
        """Hàm ghi ĐÚNG MỘT mẫu vào cửa sổ `ten`, đi qua đường sản phẩm (không `append` tay)."""
        co_vat = np.zeros((32, 32), bool)
        co_vat[4:12, 4:12] = True
        if ten == "_drift_window":
            return lambda: session._record_drift(0.5)
        if ten == "_shown_iou_window":
            return lambda: session._smooth(_Result(0, (4, 4, 12, 12), co_vat))
        if ten == "_age_window":
            return lambda: session._note_mask_age(0.01, 5.0)
        raise AssertionError(f"cửa sổ chưa khai báo trong bài test: {ten}")

    @staticmethod
    def _so_mau(session, ten):
        """Số mẫu mà CHÍNH sản phẩm báo ra cho cửa sổ đó (không đọc thẳng `len(deque)`)."""
        stats = session._stats
        return {
            "_drift_window": stats.drift_n,
            "_shown_iou_window": stats.stability_shown_n,
            "_age_window": stats.age_n,
        }[ten]

    @pytest.mark.parametrize("ten", ["_drift_window", "_shown_iou_window", "_age_window"])
    def test_hai_thread_ghi_va_doc_khong_no(self, ten, video_source, tmp_path):
        """Bất biến "chỉ ghi cửa sổ khi giữ `_stats_lock`" + stress thật.

        Vì sao cần kiểm bất biến bằng deque tự theo dõi: CPython chỉ chuyển GIL mỗi 5 ms nên vòng
        duyệt 200 phần tử (vài µs) **không** bị chen ngang ⇒ test stress thuần sẽ xanh cả khi còn
        lỗi. Hạ `switchinterval` xuống 1 µs để việc chen ngang xảy ra thật, VÀ kiểm trực tiếp
        "lúc `append` có đang giữ lock không" — đó mới là thứ phải đúng.
        """
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path))
        errors = []
        lock = session._stats_lock
        ghi = self._lenh_ghi(ten, session)

        class _DequeTheoDoi(deque):
            """`deque` ghi lại nếu có lần `append` nào xảy ra khi KHÔNG giữ `_stats_lock`.

            `lock.locked()` = "MỘT thread nào đó đang giữ" (không phải "thread này giữ"): với 2
            writer × 3000 lần + `setswitchinterval(1e-6)` thì lần `append` ngoài lock gần như chắc
            chắn rơi vào lúc không ai giữ ⇒ đỏ (đã kiểm thật, không phải lý thuyết).
            """

            def append(self, value):
                if not lock.locked():
                    errors.append(f"{ten}: append() gọi khi KHÔNG giữ _stats_lock")
                super().append(value)

        setattr(session, ten, _DequeTheoDoi(maxlen=getattr(session, ten).maxlen))

        def writer():
            try:
                for _ in range(3000):
                    ghi()
            except Exception as exc:                  # noqa: BLE001 — đây là thứ cần bắt
                errors.append(f"writer: {type(exc).__name__}: {exc}")

        def reader():
            try:
                for _ in range(2000):
                    # Duyệt deque kiểu PYTHON trong lúc giữ lock — đúng dạng iterator của `deque`
                    # ném `RuntimeError: deque mutated during iteration` nếu có nguồn ghi ngoài lock.
                    with lock:
                        total = 0.0
                        for value in getattr(session, ten):
                            # `_age_window` lưu TỪNG MẪU dạng `(total, cu)` (14-11) — vẫn phải
                            # duyệt bằng Python trong lock như mọi cửa sổ khác.
                            total += value[0] if isinstance(value, tuple) else value
                        # Hàm tổng hợp PHẢI gọi trong lock (hậu tố `_locked` tự mô tả điều đó):
                        # gọi ngoài lock thì chính test vi phạm bất biến nó đang kiểm, và có thể
                        # đỏ oan khi numpy duyệt deque trong lúc writer append (review 10-11, P2).
                        if ten == "_drift_window":
                            session._apply_drift_locked()
                    assert total >= 0.0
            except Exception as exc:                  # noqa: BLE001
                errors.append(f"reader: {type(exc).__name__}: {exc}")

        cu = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)                   # buộc chuyển luồng giữa lúc duyệt
        try:
            threads = [threading.Thread(target=writer), threading.Thread(target=writer),
                       threading.Thread(target=reader)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=120)
        finally:
            sys.setswitchinterval(cu)

        assert errors == [], f"vi phạm bất biến lock của `{ten}`: " + "; ".join(errors[:5])
        assert self._so_mau(session, ten) > 0, f"`{ten}` không nhận mẫu nào ⇒ bài test vô nghĩa"


class TestShownByFrameDocTrongLock:
    """Review 10-11 (P1): `_shown_by_frame` là cấu trúc **thật sự hai luồng** — luồng chính
    `append` (trong lock), luồng VOS duyệt bằng `reversed()` trong `_measure_drift`. TRƯỚC KHI SỬA
    vế thứ hai **ngoài** lock ⇒ cùng lớp lỗi `RuntimeError: deque mutated during iteration` đã giết
    luồng VOS ở ticket 17. Nay cả hai vế đều dưới lock.

    Test không cần stress: chỉ cần biết lúc `reversed()` chạy có đang giữ lock hay không — trước khi
    sửa là `False`, sau khi sửa là `True` (đã kiểm cả hai chiều).
    """

    def test_shown_at_doc_deque_trong_lock(self, video_source, tmp_path):
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path))
        lock = session._stats_lock
        da_giu_lock = []

        class _DequeTheoDoi(deque):
            def __reversed__(self):
                da_giu_lock.append(lock.locked())
                return super().__reversed__()

        maxlen = session._shown_by_frame.maxlen      # dùng đúng hằng số production (_SHOWN_HISTORY)
        session._shown_by_frame = _DequeTheoDoi([(3, (1, 1, 10, 10))], maxlen=maxlen)
        assert session._shown_at(3) == (1, 1, 10, 10)
        assert session._shown_at(99) is None
        assert da_giu_lock == [True, True], \
            "duyệt `_shown_by_frame` phải trong `_stats_lock` (luồng chính append cùng lúc)"

    def test_pending_drift_ghi_duoi_lock(self, video_source, tmp_path):
        """`_pending_drift` do luồng VOS GHI và luồng chính ĐỌC/XOÁ cùng lúc ⇒ ghi cũng phải dưới
        lock (nếu không thì có thể mất một mẫu drift — review 10-11, P3).

        Dùng lớp con để theo dõi lần GÁN (không `setattr` vào lớp thật ⇒ không rò sang test khác).
        """
        da_giu_lock = []

        class _SessionTheoDoi(LiveTrackingSession):
            @property
            def _pending_drift(self):
                return self.__dict__.get("_pending")

            @_pending_drift.setter
            def _pending_drift(self, value):
                # Trong `__init__` lock chưa tồn tại ⇒ ghi `None` để không tính là "vi phạm".
                lock = getattr(self, "_stats_lock", None)
                da_giu_lock.append(None if lock is None else lock.locked())
                self.__dict__["_pending"] = value

        # `vos_every > 1` mới bật LK ⇒ mới có drift để đo (`_config` ghim `vos_every=1`).
        session = _SessionTheoDoi(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3))
        # Frame 0 CHƯA được phát ⇒ `_shown_at` trả None ⇒ đi nhánh hẹn `_pending_drift`.
        session._measure_drift(0, _Result(0, (4, 4, 12, 12), None))
        assert da_giu_lock[0] is None, "lần gán trong `__init__`: chưa có lock (không phải lỗi)"
        assert da_giu_lock[-1] is True, "ghi `_pending_drift` ngoài `__init__` phải trong lock"
        # Tuple hẹn mang dữ liệu để ghi dòng CSV khi tới hạn: 5 phần tử cũ (frame, bbox VOS, seq,
        # vos_ms, empty) + **4 giá trị danh tính của CÙNG frame** (bbox_w, bbox_h, mask_area,
        # track_cos) — P1 review vòng 2: đọc 4 cột này từ `self._stats` làm dòng CSV trộn hai thế hệ
        # VOS (18/364 dòng mâu thuẫn `empty=1` + `mask_area=59333`).
        # KHÔNG có `lk_ok`: frame chưa phát nên chưa biết LK, và giá trị đó được TRA LẠI trong lock lúc
        # drain (nhồi `None` vào tuple từng làm mất mẫu khỏi mẫu số — P2 review #51). `seq=None` vì test
        # gọi thẳng `_measure_drift` (không qua `_store_vos`).
        assert session._pending_drift == (0, (4, 4, 12, 12), None, 12.5, None,
                                          None, None, None, None)


class TestStabilityCoEncodingChuaDo:
    """Ticket 18: `stability = 0` từng mang **ba** nghĩa (chưa đo / vừa mất dấu / đo được 0). Nay
    `stability is None` + `stability_n == 0` = chưa đo; `stability == 0.0` + `stability_n > 0` = số
    đo được."""

    def test_phien_chua_chay_vos_thi_stability_la_none(self, video_source, tmp_path):
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 5, "y": 5, "w": 20, "h": 16}),
                                     encoding="utf-8")
        LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path, stop_after_frames=1))
        stats = LiveTrackStats()
        assert stats.stability is None and stats.stability_n == 0

    def test_mat_dau_khi_chua_co_mau_nao_thi_none(self, video_source, tmp_path):
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path))
        rong = np.zeros((32, 32), bool)
        session._measure_stability(_Result(0, (0, 0, 1, 1), rong))
        assert session._stats.stability_n == 0
        assert session._stats.stability is None, "chưa có mẫu nào ⇒ phải là None, không phải 0,0"

    def test_co_mau_roi_mat_dau_thi_0_0_va_n_duong(self, video_source, tmp_path):
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path))
        co_vat = np.zeros((32, 32), bool)
        co_vat[4:12, 4:12] = True
        session._measure_stability(_Result(0, (4, 4, 12, 12), co_vat))     # mẫu 1: chưa có cặp
        session._measure_stability(_Result(1, (4, 4, 12, 12), co_vat))     # mẫu 2: IoU = 1,0
        assert session._stats.stability_n == 1 and session._stats.stability == 1.0
        session._measure_stability(_Result(2, (0, 0, 1, 1), np.zeros((32, 32), bool)))
        assert session._stats.stability == 0.0
        assert session._stats.stability_n == 1, "cửa sổ giữ mẫu cũ; `stability = 0` là số ĐO ĐƯỢC"


class TestStabilityShownCoEncodingChuaDo:
    """Ticket 19: `stability_shown` là bản sao đúng lỗi mà ticket 18 vừa sửa cho `stability` —
    `0,0` vừa là giá trị mặc định ("chưa đo") vừa là số đo được ("màn hình đang trống"). Không lộ
    ra API/UI, nhưng artifact `data/*_metrics.json` đã công bố nên người đọc báo cáo sẽ trích
    "ổn định 0 %" cho một phiên chưa đo gì (AGENTS §6: `0/None ≠ đã đo`)."""

    def test_cua_so_rong_thi_none_va_n_bang_0(self, video_source, tmp_path):
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path))
        rong = np.zeros((32, 32), bool)
        session._smooth(_Result(0, (0, 0, 1, 1), rong))   # màn hình trống, chưa có mẫu nào
        assert session._stats.stability_shown_n == 0
        assert session._stats.stability_shown is None, "chưa có mẫu ⇒ None, không phải 0,0"

    def test_co_mau_roi_mat_dau_thi_0_0_va_n_duong(self, video_source, tmp_path):
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path))
        co_vat = np.zeros((32, 32), bool)
        co_vat[4:12, 4:12] = True
        session._smooth(_Result(0, (4, 4, 12, 12), co_vat))    # mẫu 1: chưa có cặp
        session._smooth(_Result(1, (4, 4, 12, 12), co_vat))    # mẫu 2: IoU = 1,0
        assert session._stats.stability_shown_n == 1
        assert session._stats.stability_shown == 1.0
        session._smooth(_Result(2, (0, 0, 1, 1), np.zeros((32, 32), bool)))   # màn hình trống
        assert session._stats.stability_shown == 0.0
        assert session._stats.stability_shown_n == 1, "cửa sổ giữ mẫu cũ; `0,0` là số ĐO ĐƯỢC"

    def test_status_json_co_stability_shown_n(self, video_source, tmp_path):
        """Khoá mới phải đi qua `status_payload` (nếu chỉ thêm vào dataclass, file vẫn thiếu)."""
        from src.live_tracking import LiveTrackStats, status_payload

        payload = status_payload(LiveTrackStats())
        assert payload["stability_shown"] is None
        assert payload["stability_shown_n"] == 0

    def test_status_json_co_device_cua_phien(self, video_source, tmp_path):
        """Ticket 21: `device` phải đi từ config → `status.json` (không chỉ nằm trong worker.log)."""
        import json

        from src.live_tracking import STATUS_NAME

        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        (out / "bbox.json").write_text(json.dumps({"x": 5, "y": 5, "w": 20, "h": 16}),
                                       encoding="utf-8")
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path,
                                                             stop_after_frames=1, device="CUDA "))
        # `device` được chuẩn hoá ở CỬA VÀO (cùng hàm với CLI/API) — "CUDA " → "cuda".
        assert session._cfg.device == "cuda"
        session.run()
        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert status["device"] == "cuda", "thiết bị phải nằm trong status.json cho API/HUD/artifact"

    def test_device_la_bi_tu_choi_o_cua_vao(self, video_source, tmp_path):
        """Tên thiết bị rác không được lọt vào status.json như một khẳng định đúng."""
        with pytest.raises(ValueError, match="device"):
            LiveTrackConfig(source=video_source, out_dir=tmp_path / "x", device="gpu")


class TestDriftSamplesCsv:
    """Ticket 15: từng mẫu drift ra `drift_samples.csv` để đo được độ trễ phát hiện + tỉ lệ báo oan.

    Vì sao cần: `status.json` chỉ có mean/p05 của cửa sổ 200 mẫu ⇒ không trả lời được "phát hiện sau
    bao nhiêu mẫu" và "% cửa sổ báo oan". Dãy mẫu phải TÁI LẬP ĐÚNG con số đã công bố, nếu không
    nó chỉ là một phép tính khác mang cùng tên.
    """

    def test_csv_khop_cua_so_trong_status(self, textured_video, tmp_path):
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=3, loop_files=True))
        stats = session.run(stop_event=_StopAfter(40))

        from src.drift_samples import read_samples

        rows = read_samples(out / "drift_samples.csv")
        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert status["drift_n"] > 0, "phiên có LK + đủ frame phải đo được mẫu drift"
        # CSV giữ TẤT CẢ mẫu; `status.json` chỉ giữ cửa sổ 200 mẫu ⇒ CSV >= drift_n.
        assert len(rows) >= status["drift_n"]
        assert stats.drift_n == status["drift_n"]
        # Mỗi dòng phải truy được về một lần VOS + một frame cụ thể (đó là toàn bộ mục đích của file).
        assert all(row["frame_idx"] is not None for row in rows)
        assert all(row["seq"] is not None for row in rows)
        # Bất biến "không mất mẫu": mỗi kết quả VOS của luồng worker ⇒ đúng 1 dòng. `vos_runs` lớn
        # hơn CSV đúng 1 vì `engine.start()` cũng chạy model nhưng KHÔNG đi qua `_store_vos` (nó là
        # mẫu khởi tạo, không có nội suy để so). P1 review 13-11 từng làm lệch 10–20 dòng.
        assert len(rows) == stats.vos_runs - 1
        # 200 mẫu drift cuối phải cho đúng `drift_iou` đã công bố trong status.json (bỏ dòng không
        # đo được — dòng đó vẫn có trong CSV để đếm `empty`).
        values = [row["drift_iou"] for row in rows if row["drift_iou"] is not None][-200:]
        assert round(sum(values) / len(values), 3) == pytest.approx(status["drift_iou"], abs=1e-3)

    def test_tat_lk_thi_khong_sinh_file_mau(self, textured_video, tmp_path):
        """`vos_every=1` (tắt LK): không có nội suy ⇒ KHÔNG có CSV. File rỗng dễ bị đọc là "đã đo"."""
        out = tmp_path / "live"
        _pre_select(out)
        LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=1,
            loop_files=True)).run(stop_event=_StopAfter(8))

        assert not (out / "drift_samples.csv").exists()

    def test_nhanh_pending_cung_ghi_mot_dong(self, tmp_path):
        """Ca VOS trả về TRƯỚC khi frame được phát: mẫu được chấm lúc phát frame ⇒ CSV phải có dòng.

        Bỏ sót nhánh này thì dãy mẫu thiếu đúng những lúc engine nhanh — tức đúng những đoạn
        `_pending_drift` chiếm phần lớn (máy GPU).
        """
        from src.drift_samples import read_samples

        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3))
        co_vat = np.zeros((32, 32), bool)
        co_vat[4:12, 4:12] = True
        session._measure_drift(0, _Result(0, (4, 4, 12, 12), co_vat))
        assert session._pending_drift is not None

        session._frame_index = 0
        session._update_stats(_Result(0, (4, 4, 12, 12), co_vat))

        rows = read_samples(out / "drift_samples.csv")
        assert len(rows) == 1
        assert rows[0]["frame_idx"] == 0
        assert rows[0]["drift_iou"] == 1.0          # ô bao đã phát TRÙNG ô bao VOS
        assert rows[0]["empty"] is False
        assert session._stats.drift_n == 1


class TestKhongMatMauDriftCsv:
    """P1 của review độc lập 13-11: CSV phải có dòng cho MỌI lần VOS.

    Đo thật: binh1 có 379 lần VOS nhưng CSV chỉ 368 dòng; binh2 359 vs 339. Nguyên nhân: frame đã
    phát mà KHÔNG có ô bao hiển thị (`_shown_by_frame` lưu `None`) bị coi là "chưa phát" ⇒ mẫu bị
    hẹn `_pending_drift` cho một frame đã trôi qua ⇒ bỏ im lặng. Mẫu bị mất đúng vào ca "VOS thấy
    vật / màn hình không có hộp" — chính là ca cần đếm để tách khỏi "LK trôi".
    """

    def _session(self, tmp_path, source="x.mp4"):
        out = tmp_path / "live"
        _pre_select(out)
        return LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=source, out_dir=out, display_fps=100, vos_every=3)), out

    def test_frame_da_phat_khong_co_o_bao_van_ghi_dong(self, tmp_path):
        from src.drift_samples import read_samples

        session, out = self._session(tmp_path)
        session._shown_by_frame.append((5, None))        # frame 5 ĐÃ phát nhưng không có hộp
        session._measure_drift(5, _Result(0, (4, 4, 12, 12), None), seq=4)

        # Không chấm drift (không có gì để so) nhưng KHÔNG được bỏ mẫu.
        assert session._stats.drift_n == 0
        assert session._pending_drift is None, "frame đã phát thì không được hẹn pending"
        rows = read_samples(out / "drift_samples.csv")
        assert len(rows) == 1
        assert rows[0]["frame_idx"] == 5 and rows[0]["drift_iou"] is None

    def test_pending_treo_qua_frame_khac_van_ghi_dong(self, tmp_path):
        """Frame hẹn pending không bao giờ tới lượt phát ⇒ lần publish sau ghi dòng (drift trống)."""
        from src.drift_samples import read_samples

        session, out = self._session(tmp_path)
        session._measure_drift(3, _Result(0, (4, 4, 12, 12), None), seq=2)
        assert session._pending_drift is not None

        session._frame_index = 6                        # frame 3 đã trôi qua, không được phát
        session._update_stats(_Result(0, (4, 4, 12, 12), None))

        assert session._stats.drift_n == 0
        rows = read_samples(out / "drift_samples.csv")
        assert len(rows) == 1
        assert rows[0]["frame_idx"] == 3 and rows[0]["drift_iou"] is None

    def test_con_treo_khi_dung_phien_thi_flush_ra_dong(self, tmp_path):
        """Kết quả VOS cuối về sau frame cuối: `run()` phải flush, không để mất mẫu cuối."""
        from src.drift_samples import read_samples

        session, out = self._session(tmp_path)
        session._measure_drift(99, _Result(0, (4, 4, 12, 12), None), seq=9)
        session._flush_pending_csv()
        session._drift_log.close()

        rows = read_samples(out / "drift_samples.csv")
        assert len(rows) == 1 and rows[0]["frame_idx"] == 99

    def test_ghi_csv_ngoai_stats_lock(self, tmp_path):
        """`_log_drift_sample` KHÔNG được gọi khi đang giữ `_stats_lock` (I/O trong lock ⇒ chặn VOS).

        Bọc `write()` của logger để đọc `stats_lock.locked()` ngay lúc ghi — đúng mẫu kiểm mà ticket
        17/20 đã dùng cho các cửa sổ thống kê.
        """
        session, _out = self._session(tmp_path)
        lock = session._stats_lock
        violations = []
        that = session._drift_log

        class _LogBoc:
            def __init__(self):
                ...

            def __getattr__(self, name):
                return getattr(that, name)

            def write(self, **fields):
                if lock.locked():
                    violations.append("write() khi ĐANG giữ _stats_lock")
                that.write(**fields)

        session._drift_log = _LogBoc()
        # Nhánh 1: đo ngay trong luồng VOS (frame đã phát, có ô bao)
        session._shown_by_frame.append((2, (4, 4, 12, 12)))
        session._measure_drift(2, _Result(0, (4, 4, 12, 12), None), seq=2)
        # Nhánh 2: pending tới hạn, chấm trong `_update_stats_locked` (ĐANG giữ lock)
        session._measure_drift(7, _Result(0, (4, 4, 12, 12), None), seq=3)
        session._frame_index = 7
        session._update_stats(_Result(0, (4, 4, 12, 12), None))

        assert violations == []
        assert session._drift_log.n_rows == 2


class TestHaiMauChoMotSlotPending:
    """P3 review vòng 2: `_pending_drift` là MỘT slot ⇒ kết quả VOS thứ hai về trước khi frame đầu
    được phát sẽ ghi đè mẫu đang treo (mất dòng). Nay mẫu cũ được ghi thành dòng (drift trống) trước.
    """

    def test_ket_qua_thu_hai_khong_de_mat_mau_dang_treo(self, tmp_path):
        from src.drift_samples import read_samples

        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3))
        # Cả hai frame đều CHƯA được phát ⇒ cả hai đi nhánh hẹn pending.
        session._measure_drift(4, _Result(0, (4, 4, 12, 12), None), seq=1)
        session._measure_drift(7, _Result(0, (4, 4, 12, 12), None), seq=2)

        rows = read_samples(out / "drift_samples.csv")
        assert [row["frame_idx"] for row in rows] == [4]     # mẫu đầu được ghi, không bị ghi đè
        assert rows[0]["seq"] == 1 and rows[0]["drift_iou"] is None
        assert session._pending_drift[0] == 7                # mẫu sau vẫn đang chờ frame 7


class TestFlushPendingNamTrongRun:
    """P3 review vòng 2: test cũ gọi thẳng `_flush_pending_csv()` ⇒ xoá nó khỏi `finally` vẫn xanh."""

    def test_run_luon_goi_flush_pending(self, video_source, tmp_path):
        out = tmp_path / "live"
        _pre_select(out)
        goi = []

        class _SessionTheoDoi(LiveTrackingSession):
            def _flush_pending_csv(self):
                goi.append(1)
                super()._flush_pending_csv()

        _SessionTheoDoi(FakeEngine(), _config(video_source, tmp_path, stop_after_frames=5)).run()
        assert goi == [1], "flush phải được gọi đúng một lần, trong `finally` của run()"

    def test_luoi_khong_loop_van_giu_bat_bien_so_dong(self, video_source, tmp_path):
        """Nguồn hết frame (không lặp) cũng phải có `n_dong == vos_runs - 1` — ca khác với stop_event."""
        from src.drift_samples import read_samples

        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=out, display_fps=100, vos_every=3, loop_files=False))
        stats = session.run()

        csv = out / "drift_samples.csv"
        if stats.vos_runs <= 1:                    # clip quá ngắn: chưa có mẫu nào để ghi
            assert not csv.exists()
            return
        assert len(read_samples(csv)) == stats.vos_runs - 1


class TestTachPhaChuKyVos:
    """`_tach_pha` — tách chu kỳ VOS thành queue/cycle/idle (hàm thuần, số literal tính tay).

    Vì sao: chu kỳ 156 ms đo 14-11 lớn hơn `vos_ms` 124 ms đúng 32 ms mà chưa ai biết nằm ở đâu;
    không tách thì mọi đề xuất "đổi cadence cho nhanh" đều là đoán.
    """

    def test_bon_moc_cho_ba_so(self):
        from src.live_tracking import _tach_pha

        # submitted 1.000 · lần trước bắt đầu 0.900 · lần trước xong 0.980 · nay bắt đầu 1.050
        pha = _tach_pha(1.050, 1.000, 0.900, 0.980)
        assert pha == {"queue_ms": 50.0, "cycle_ms": 150.0, "idle_ms": 70.0}

    def test_lan_dau_tien_tra_none_khong_phai_0(self):
        from src.live_tracking import _tach_pha

        pha = _tach_pha(1.050, 1.040, None, None)
        assert pha["queue_ms"] == 10.0
        assert pha["cycle_ms"] is None and pha["idle_ms"] is None

    def test_khong_co_moc_submit_tra_none(self):
        from src.live_tracking import _tach_pha

        assert _tach_pha(1.0, None, 0.9, 0.95)["queue_ms"] is None


class TestTuoiMaskTachKhoan:
    """`mask_age_total_ms` = queue + pre + vos + post + age; `mask_age_cu_ms` = age + vos (định nghĩa cũ).

    Số literal tính tay: age 100 ms · vos 50 · pre 5 · queue 20 · post 2
      ⇒ cũ   = 150,0 ms
      ⇒ total = 177,0 ms  (chênh 27 ms — đúng phần trước 14-11 bị bỏ sót)
    """

    def test_cong_du_cac_khoan(self, video_source, tmp_path):
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path))
        session._note_mask_age(0.100, vos_ms=50.0, pre_ms=5.0, queue_ms=20.0, post_ms=2.0)
        assert session._stats.mask_age_cu_ms == pytest.approx(150.0)
        assert session._stats.mask_age_total_ms == pytest.approx(177.0)

    def test_p95_theo_tung_mau_khong_dung_vos_ms_hien_tai(self, video_source, tmp_path):
        """Mẫu cũ phải giữ phụ phí của CHÍNH nó: 40 mẫu 100 ms (không phụ phí) rồi 1 mẫu có phụ phí.

        Nếu cộng `vos_ms` hiện tại cho toàn cửa sổ (cách cũ) thì p95 của cả 40 mẫu cũ cũng nhảy theo.
        """
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path))
        for _ in range(40):
            session._note_mask_age(0.100, vos_ms=0.0)
        truoc = session._stats.mask_age_p95
        # Dùng `vos_ms=500` (KHÔNG phải queue_ms): cách cũ cộng `vos_ms` HIỆN TẠI cho mọi mẫu lịch
        # sử ⇒ p95 sẽ thành 600; cách đúng giữ phụ phí của từng mẫu ⇒ vẫn 100. Nếu ai revert cơ chế
        # "theo từng mẫu", test này ĐỎ (review vòng 3, P2: bản trước dùng `queue_ms` nên vô răng).
        session._note_mask_age(0.100, vos_ms=500.0)
        assert truoc == pytest.approx(100.0)
        # 1/41 mẫu lớn không làm p95 (mẫu thứ 39/40) nhảy lên 600 ms:
        assert session._stats.mask_age_p95 == pytest.approx(100.0)
        assert session._stats.age_n == 41


class TestTuoiMaskDuongDonLuong:
    """Ticket #24: `vos_every = 1` chạy inline (`_after_vos`) nên TRƯỚC ĐÂY không bao giờ ghi
    `mask_age_total_ms` ⇒ HUD không hiện tuổi mask ở đúng cấu hình đã dùng cho mIoU fixture.

    Tuổi ở đường đơn luồng phải là **0** (frame vừa VOS chính là frame đang phát) — cộng thêm phần
    `vos_ms`/`pre_ms`/`post_ms` thành tuổi, không bịa `age` theo một frame khác.
    """

    def test_chay_hai_frame_thi_co_tuoi_mask(self, video_source, tmp_path):
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 5, "y": 5, "w": 20, "h": 16}),
                                     encoding="utf-8")
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path,
                                                           stop_after_frames=2))
        stats = session.run()

        assert stats.age_n == 2                      # 1 frame start() + 1 frame process()
        assert stats.mask_age_total_ms is not None, "vos_every=1 phải ghi tuổi mask (ticket #24)"
        # age = 0 ⇒ total đúng bằng vos + pre + post của CHÍNH lần VOS đó. `pre_ms` là số CỐ ĐỊNH của
        # `_Result` (7,0) nên nếu ai truyền `pre_ms=0.0` thay vì `result.pre_ms` thì test này ĐỎ.
        assert stats.pre_ms == pytest.approx(7.0), "đường đơn luồng phải ghi `pre_ms` (review 17-11)"
        assert stats.mask_age_total_ms == pytest.approx(
            12.5 + 7.0 + (stats.post_ms or 0.0), abs=0.3)
        assert stats.mask_age_p95 is None            # 2 < 30 mẫu ⇒ chưa công bố phân vị
        assert stats.post_ms is not None             # pha xử lý kết quả cũng phải được ghi
        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert status["pre_ms"] == pytest.approx(7.0)

    def test_tuoi_khong_phai_thoi_gian_ca_vong_lap(self, video_source, tmp_path):
        """`age` phải là 0 chứ không phải thời gian cả vòng lặp: nếu ai sửa thành
        `time.perf_counter() - bat_dau_post` thì số thành "tuổi vài chục ms" dù frame vừa VOS."""
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path))
        session._frame_index = 1
        session._after_vos(np.full((48, 64, 3), 90, np.uint8),
                           _Result(0, (5, 5, 25, 21), np.zeros((48, 64), bool),
                                   elapsed_ms=400.0, pre_ms=10.0))
        assert session._stats.mask_age_ms == pytest.approx(0.0)
        # age PHẢI là 0 (không phải thời gian vòng lặp): total = pre + vos + post = 10 + 400 + post.
        # Nếu ai đổi `age` thành `time.perf_counter() - bat_dau_post` thì con số sẽ khác 400 vì
        # `elapsed_ms` là giá trị GIẢ CỐ ĐỊNH do test đặt — test ĐỎ (review 17-11, P3).
        assert session._stats.mask_age_total_ms == pytest.approx(
            410.0 + (session._stats.post_ms or 0.0), abs=2.0)


class TestDumpMaskKhongLamBanSoDo:
    """Ticket #26 (review hẹp 14-11, P3): `_dump_mask` chạy TRONG cửa sổ `post_ms` ⇒ dụng cụ đo làm
    bẩn đúng số nó định đo (`post_ms` → `mask_age_total_ms`/p95 và `cycle_ms`), và việc chọn lại ô
    giữa phiên chưa có gì canh nên mask hai lần chọn có thể trộn vào nhau mà không ai biết.
    """

    def test_dump_ms_duoc_tru_ra_khoi_post_ms(self, video_source, tmp_path, monkeypatch):
        """`_dump_mask` chậm 60 ms ⇒ `post_ms` KHÔNG được tăng 60 ms; `dump_ms` mới là chỗ chứa nó."""
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        cfg = LiveTrackConfig(source=video_source, out_dir=out, display_fps=100, vos_every=3,
                              dump_mask_frames=(1,), dump_mask_dir=str(tmp_path / "masks"))
        session = LiveTrackingSession(FakeEngine(), cfg)

        def ghi_cham(result, frame_video=None):
            # Giả lập ghi PNG chậm (1080p). Phải trả `True` = "ĐÃ ghi file": từ review 17-11, `dump_ms`
            # chỉ được khác `None` khi thật sự có file (nếu trả `False`/`None` thì đó là ca
            # "yêu cầu dump nhưng không ghi được", `dump_ms` phải `None` — xem test kế tiếp).
            time.sleep(0.060)
            return True

        monkeypatch.setattr(session, "_dump_mask", ghi_cham)
        session._frame_index = 1
        session._after_vos(np.full((48, 64, 3), 90, np.uint8),
                           _Result(0, (5, 5, 25, 21), np.zeros((48, 64), bool)))

        assert session._stats.dump_ms == pytest.approx(60.0, abs=15.0)
        # Nếu ai bỏ phép trừ `- dump_ms`, `post_ms` sẽ ≈ 60 ms và test này ĐỎ.
        assert session._stats.post_ms < 30.0, (
            f"post_ms = {session._stats.post_ms} ms — đang bao gồm thời gian ghi PNG (ticket #26)")

    def test_dump_fail_thi_dump_ms_None(self, video_source, tmp_path, monkeypatch):
        """P1 review 17-11: frame nằm trong `--dump-mask-frames` mà KHÔNG có file (mask None /
        `imwrite` False) thì `dump_ms` phải `None`. Bản đầu tiên khai `0,02` ⇒ đọc thành "đã dump,
        ghi cực nhanh", trái docstring của chính nó."""
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        cfg = LiveTrackConfig(source=video_source, out_dir=out, display_fps=100, vos_every=3,
                              dump_mask_frames=(1,), dump_mask_dir=str(tmp_path / "masks"))
        session = LiveTrackingSession(FakeEngine(), cfg)
        session._frame_index = 1

        # (a) engine không trả mask
        session2 = LiveTrackingSession(FakeEngine(), cfg)
        session2._frame_index = 1
        session2._after_vos(np.full((48, 64, 3), 90, np.uint8),
                            _Result(0, (5, 5, 25, 21), None))
        assert session2._stats.dump_ms is None, "không có mask ⇒ không có file ⇒ dump_ms = None"

        # (b) `cv2.imwrite` trả False (đĩa đầy/quyền)
        import src.live_tracking as lt

        monkeypatch.setattr(lt.cv2, "imwrite", lambda *a, **k: False)
        session._after_vos(np.full((48, 64, 3), 90, np.uint8),
                           _Result(0, (5, 5, 25, 21), np.zeros((48, 64), bool)))
        assert session._stats.dump_ms is None, "imwrite fail ⇒ không có file ⇒ dump_ms = None"
        assert session._so_file_ghi_de == 0

    def test_ghi_de_trong_CUNG_phien_phai_canh_bao(self, video_source, tmp_path, capsys):
        """P1 review 17-11: guard `int(frame_idx) not in self._dumped` bỏ cảnh báo đúng ca ticket #26
        nhắm tới ("chọn lại ô giữa phiên" ⇒ cùng frame được dump lần hai TRONG cùng phiên)."""
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        cfg = LiveTrackConfig(source=video_source, out_dir=out, display_fps=100, vos_every=3,
                              dump_mask_frames=(5,), dump_mask_dir=str(tmp_path / "masks"))
        session = LiveTrackingSession(FakeEngine(), cfg)
        mask = np.zeros((48, 64), bool)
        session._dump_mask(_Result(0, (10, 10, 20, 20), mask), 5)
        assert session._so_file_ghi_de == 0

        # LẦN HAI trong CÙNG phiên, KHÔNG xoá `_dumped` gì cả (đúng đường thật: chọn lại ô ⇒ cùng frame).
        session._dump_mask(_Result(0, (30, 30, 40, 40), mask), 5)
        assert "GHI ĐÈ" in capsys.readouterr().out
        assert session._so_file_ghi_de == 1
        # Khoá này là thứ `scripts/score_miou.py` ĐỌC ở chỗ chấm (`kiem_khop_manifest`) — phải canh phía
        # PRODUCER, không chỉ dict dựng tay trong `tests/test_score_miou.py` (P2 review 17-11).
        man = json.loads((tmp_path / "masks" / "manifest.json").read_text(encoding="utf-8"))
        assert man["so_file_ghi_de"] == 1

    def test_frame_start_khong_bi_dump_hai_lan(self, video_source, tmp_path, monkeypatch):
        """Frame `engine.start()` ở đường CÓ luồng: `_after_vos` không dump, worker `_store_vos` dump
        ⇒ mỗi frame đúng MỘT lần ghi (P1 review 17-11)."""
        import cv2 as _cv2

        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 5, "y": 5, "w": 20, "h": 16}), encoding="utf-8")
        cfg = LiveTrackConfig(source=video_source, out_dir=out, display_fps=100, vos_every=3,
                              dump_mask_frames=(0,), dump_mask_dir=str(tmp_path / "masks"),
                              stop_after_frames=4)
        so_lan_ghi = []
        that = _cv2.imwrite

        def dem(path, arr):
            if str(path).endswith("mask_000000.png"):
                so_lan_ghi.append(path)
            return that(path, arr)

        monkeypatch.setattr("src.live_tracking.cv2.imwrite", dem)
        LiveTrackingSession(FakeEngine(), cfg).run()
        assert len(so_lan_ghi) == 1, f"mask_000000.png bị ghi {len(so_lan_ghi)} lần (phải là 1)"

    def test_khong_dump_thi_dump_ms_la_None_khong_phai_0(self, video_source, tmp_path):
        """`None` = không dump frame này; `0,0` = đã dump nhưng nhanh. Hai nghĩa khác nhau."""
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        session = LiveTrackingSession(FakeEngine(), _config(video_source, tmp_path))
        session._frame_index = 1
        session._after_vos(np.full((48, 64, 3), 90, np.uint8),
                           _Result(0, (5, 5, 25, 21), np.zeros((48, 64), bool)))
        assert session._stats.dump_ms is None

class TestPhaDuocGhiRaStatus:
    """Phiên THẬT (vos_every=3) phải ghi được 5 pha vào `status.json`.

    Review vòng 3 (P3): trước đó chỉ có test cho hàm thuần `_tach_pha` + allowlist khoá ⇒ nếu
    `_store_vos` quên set pha thì `status.json` toàn `null` mà **mọi test vẫn xanh**.
    """

    def test_pha_khong_null_sau_phien(self, video_source, tmp_path):
        out = tmp_path / "live"
        _pre_select(out, (5, 5, 20, 16))
        LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=out, display_fps=100, vos_every=3,
            loop_files=True)).run(stop_event=_StopAfter(12))

        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert status["post_ms"] is not None and status["post_ms"] >= 0.0
        assert status["cycle_ms"] is not None and status["cycle_ms"] > 0.0
        assert status["queue_ms"] is not None and status["queue_ms"] >= 0.0
        # `idle_ms` chỉ có khi đã có lần xong TRƯỚC đó ⇒ sau 12 frame phải có.
        assert status["idle_ms"] is not None


class TestPreMsEngineKhongCo:
    """Engine không cung cấp `pre_ms` ⇒ `status.json` phải ghi `null` (chưa đo), KHÔNG phải 0,0."""

    def test_engine_khong_co_pre_ms_ra_null(self, video_source, tmp_path):
        class _KhongPre:
            def __init__(self):
                self._n = 0

            def start(self, frame, bbox):
                self._n = 1
                from src.tracker_engine import TrackingResult
                h, w = frame.shape[:2]
                mask = np.zeros((h, w), bool)
                mask[4:12, 4:12] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(4, 4, 12, 12),
                                      score=1.0, elapsed_ms=1.0)

            def process(self, frame):
                self._n += 1
                h, w = frame.shape[:2]
                from src.tracker_engine import TrackingResult
                mask = np.zeros((h, w), bool)
                mask[4:12, 4:12] = True
                return TrackingResult(frame_idx=self._n, mask=mask, bbox=(4, 4, 12, 12),
                                      score=1.0, elapsed_ms=1.0)   # KHÔNG có `pre_ms`

        out = tmp_path / "live"
        _pre_select(out, (4, 4, 8, 8))
        LiveTrackingSession(_KhongPre(), LiveTrackConfig(
            source=video_source, out_dir=out, display_fps=100, vos_every=3,
            loop_files=True)).run(stop_event=_StopAfter(12))

        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))
        assert status["pre_ms"] is None, "thiếu `pre_ms` phải là null, không được thành 0,0"


class TestMotKetQuaChiDoMotLan:
    """Ticket #35: frame `engine.start()` được worker `process()` LẠI ⇒ có HAI kết quả VOS cho CÙNG
    một frame video. Cặp đó không phải "hai mask liên tiếp": `mask_iou` của chúng ≈ 1,0 ⇒ `stability`
    bị thổi lên ở đầu phiên.

    Cách sửa KHÔNG phải "bỏ đo frame start()": mỗi lần VOS vẫn phải được ĐẾM vào cửa sổ mất dấu
    (`empty_window_n == vos_runs`), chỉ **không đẩy mẫu cặp** khi `frame_video` trùng lần trước.

    Test đầu kiểm **cơ chế** (gọi thẳng `_measure_stability`, không phụ thuộc mask rỗng do FakeEngine
    trôi ra ngoài khung); test sau kiểm **bất biến của phiên** (không bỏ sót, không nhân đôi lần đo).
    """

    @staticmethod
    def _session(tmp_path):
        out = tmp_path / "live"
        out.mkdir(parents=True, exist_ok=True)
        return LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3)), out

    @staticmethod
    def _result():
        mask = np.zeros((48, 64), bool)
        mask[10:20, 10:20] = True
        return _Result(0, (10, 10, 20, 20), mask)

    def test_cung_frame_video_khong_day_mau_cap(self, tmp_path):
        session, _out = self._session(tmp_path)
        # Frame video 0 được đưa vào HAI lần (một từ `_after_vos`, một từ worker sau khi `process()`
        # lại chính frame đó): mask y hệt nhau ⇒ nếu đẩy mẫu sẽ được IoU = 1,0 "miễn phí".
        session._measure_stability(self._result(), frame_video=0)
        session._measure_stability(self._result(), frame_video=0)

        assert session._stats.stability_n == 0, "cùng frame ⇒ không có cặp nào để so"
        assert session._stats.empty_window_n == 2, "nhưng vẫn phải ĐẾM đủ 2 lần VOS"

        # Frame video khác ⇒ mới là cặp thật.
        session._measure_stability(self._result(), frame_video=3)
        assert session._stats.stability_n == 1
        assert session._stats.stability == pytest.approx(1.0)
        assert session._stats.empty_window_n == 3

    def test_duong_co_luong_van_do_du_moi_lan_va_dem_du(self, textured_video, tmp_path,
                                                        monkeypatch):
        from src import live_tracking as lt

        goi: list = []
        goc = lt.LiveTrackingSession._measure_stability

        def _dem(self, result, frame_video=None):
            goi.append(frame_video)
            return goc(self, result, frame_video=frame_video)

        monkeypatch.setattr(lt.LiveTrackingSession, "_measure_stability", _dem)
        out = tmp_path / "live_lk"
        _pre_select(out)
        session = lt.LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=3, loop_files=True))
        # Cửa sổ mặc định chỉ 10 mẫu ⇒ `stability_n` bị CẮT ở 10, nên bất biến "≤ #frame − 1" luôn
        # đúng dù có mẫu trùng (P1 review 17-11: test không thể đỏ). Nới cửa sổ để thấy đủ mẫu.
        session._iou_window = deque(maxlen=100)
        session.run(stop_event=_StopAfter(40))
        status = json.loads((out / STATUS_NAME).read_text(encoding="utf-8"))

        assert len(goi) == status["vos_runs"], (
            f"đo stability {len(goi)} lần cho {status['vos_runs']} lần VOS")
        assert status["empty_window_n"] == status["vos_runs"], (
            "bỏ đo ở frame start() KHÔNG được làm mất mẫu cửa sổ mất dấu")
        assert len(goi) >= 4, "phải có mẫu thật để test không xanh rỗng"
        # ĐẲNG THỨC (không phải `<=`): bản lỗi đẩy thêm 1 mẫu cho cặp cùng frame ⇒ 14 cặp thay vì 13.
        khac = {fv for fv in goi if fv is not None}
        assert status["stability_n"] == len(khac) - 1, (
            f"stability_n={status['stability_n']} nhưng có {len(khac)} frame khác nhau ⇒ cặp của "
            "cùng frame (IoU ≈ 1,0) đã bị đẩy vào cửa sổ")
        # Và `_after_vos` của đường có luồng PHẢI truyền frame video thật (không phải `None`) — nếu
        # không, bước so trùng không chạy và bug quay lại (đây là hồi quy tinh vi nhất của ticket).
        assert goi[0] == 0, f"lần đo đầu (frame start()) phải có frame_video=0; nhận {goi[0]!r}"


class TestCsvDriftGhiOHienThiVaLkOk:
    """CSV drift phải ghi ô **đang hiển thị** + trạng thái LK (19-11, mở đường cho ticket 14).

    Vì sao: `drift_iou` một mình **không** nói được ai sai — 19-11 cả buổi phải dựng
    `scripts/replay_lk_frame.py` để suy ra, và bản phát lại chỉ khớp CSV ở 3/6 cặp (đường đa luồng:
    `base` lúc phát phụ thuộc VOS trước đã về chưa). Có `hien_thi_*` + `lk_ok` thì kiểm **trực tiếp**:
    `drift_iou == IoU(hien_thi, bbox VOS)` cho MỌI dòng, không cần phát lại.
    """

    def test_moi_dong_khop_dung_cong_thuc_iou(self, textured_video, tmp_path):
        from src.drift_samples import read_samples
        from src.live_tracking import _bbox_iou

        out = tmp_path / "live"
        _pre_select(out)
        LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=3,
            loop_files=True)).run(stop_event=_StopAfter(40))

        rows = read_samples(out / "drift_samples.csv")
        co_so = [r for r in rows if r["drift_iou"] is not None]
        assert co_so, "phiên có LK phải đo được mẫu drift"
        # Dòng của frame `engine.start()` KHÔNG có `lk_ok` (chưa có lần phát nào ⇒ chưa biết LK trả gì)
        # — đó là "chưa đo", đúng hợp đồng; mọi dòng còn lại phải có.
        dau = min(r["frame_idx"] for r in co_so)
        for row in co_so:
            assert row["hien_thi"] != (None, None, None, None), "thiếu ô hiển thị ⇒ không kiểm được"
            if row["frame_idx"] != dau:
                assert row["lk_ok"] is not None, "thiếu `lk_ok` ⇒ lại phải suy luận"
            # Cho phép lệch do làm tròn 4 chữ số khi ghi CSV
            assert row["drift_iou"] == pytest.approx(
                _bbox_iou(row["hien_thi"], row["bbox"]) or 0.0, abs=5e-5)

    def test_lk_ok_phai_la_0_khi_o_hien_thi_bang_o_cu(self, textured_video, tmp_path):
        """Khi LK `not-ok`, pipeline phát ô **base** ⇒ ô hiển thị trùng ô VOS của lần trước."""
        from src.drift_samples import read_samples

        out = tmp_path / "live"
        _pre_select(out)
        LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=3,
            loop_files=True)).run(stop_event=_StopAfter(40))

        rows = [r for r in read_samples(out / "drift_samples.csv") if r["lk_ok"] is not None]
        assert any(r["lk_ok"] is True for r in rows), "phải có ít nhất 1 mẫu LK ok"
        # Không khẳng định "có mẫu False" (FakeEngine có thể bám rất êm) — chỉ khẳng định hệ quả:
        # mẫu `lk_ok = False` thì ô hiển thị phải là ô VOS của một lần TRƯỚC, không phải ô hiện tại.
        for truoc, sau in zip(rows, rows[1:]):
            if sau["lk_ok"] is False and truoc["bbox"] != (None, None, None, None):
                assert sau["hien_thi"] == truoc["bbox"], (
                    "LK not-ok ⇒ phải phát ô base (ô VOS lần trước), không phát ô mới")

    def test_csv_cu_khong_co_cot_moi_van_doc_duoc(self, tmp_path):
        """CSV sinh TRƯỚC 19-11 (không có `hien_thi_*`/`lk_ok`) phải đọc ra `None`, không phải 0."""
        from src.drift_samples import read_samples

        cu = tmp_path / "drift_samples_cu.csv"
        cu.write_text("frame_idx,seq,vos_ms,empty,drift_iou,bbox_x1,bbox_y1,bbox_x2,bbox_y2\n"
                      "57,20,120.0,0,0.0000,94,0,247,435\n", encoding="utf-8")
        row = read_samples(cu)[0]
        assert row["hien_thi"] == (None, None, None, None)
        assert row["lk_ok"] is None, "ô trống = CHƯA ĐO, không được thành False"
        assert row["drift_iou"] == 0.0

    def test_tra_lk_ok_theo_dung_frame_khong_lay_bien_instance(self, tmp_path):
        """`_lk_ok_of(frame)` phải tra **theo frame** — review thay thế PR #50 bắt mutant SỐNG.

        Mutant: `_lk_ok_of` trả thẳng `self._lk_ok_frame` (trạng thái frame đang xử lý) thay vì tra
        `_lk_by_frame`. Mutant đó **qua cả 3 test đường ống** vì trong phiên tuần tự frame đang xử lý
        thường trùng frame cần tra ⇒ phải khoá bằng test đơn vị có hai frame KHÁC trạng thái.
        """
        from collections import deque

        # Chỉ cần 2 thuộc tính đã khởi tạo: dựng session rồi bỏ phần chạy phiên (hàm này là tra cứu thuần).
        out = tmp_path / "live"
        _pre_select(out)
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=out / "khong_can_video.mp4", out_dir=out, display_fps=100, vos_every=3))

        session._lk_by_frame = deque([(1, False), (2, True)])
        session._lk_ok_frame = True                 # trạng thái của frame ĐANG xử lý (2)
        assert session._lk_ok_of(1) is False, "phải trả trạng thái của frame 1, không phải frame 2"
        assert session._lk_ok_of(2) is True
        assert session._lk_ok_of(99) is None, "frame chưa phát ⇒ CHƯA ĐO (None), không phải False"


class TestLkByFrameDuyetTrongLock:
    """`_lk_ok_of` phải duyệt `_lk_by_frame` TRONG `_stats_lock` (P1 review độc lập, sau khi merge #50).

    Vì sao: luồng PHÁT append `_lk_by_frame` dưới `_stats_lock` (`_update_stats_locked`), còn
    `_measure_drift` chạy ở **luồng VOS**. Bản đầu của PR #50 gọi `_lk_ok_of` ngoài lock ⇒ CPython có
    thể ném `RuntimeError: deque mutated during iteration` ⇒ `_VosWorker` bắt `Exception` ⇒ **cả phiên
    live thành `state=error`** (không phải chỉ mất một mẫu số liệu).
    """

    def test_do_lk_ok_duoi_lock(self, video_source, tmp_path):
        from collections import deque

        da_giu_lock = []

        class _DequeTheoDoi(deque):
            def __reversed__(self):
                # `lock.locked()` = "MỘT thread đang giữ" — đủ để bắt lần duyệt ngoài lock.
                da_giu_lock.append(lock.locked())
                return super().__reversed__()

        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3))
        lock = session._stats_lock
        session._lk_by_frame = _DequeTheoDoi([(7, True)], maxlen=session._lk_by_frame.maxlen)
        # Frame 7 ĐÃ được phát (có ô hiển thị) ⇒ `_measure_drift` đi nhánh đo drift NGAY và phải tra
        # `lk_ok` của frame 7. (Nếu frame chưa phát thì code cố ý KHÔNG tra — giá trị sẽ được tính lại
        # lúc drain, xem test kế tiếp.)
        session._shown_by_frame = type(session._shown_by_frame)(
            [(7, (1, 1, 10, 10))], maxlen=session._shown_by_frame.maxlen)
        session._measure_drift(7, _Result(7, (4, 4, 12, 12), None))
        assert da_giu_lock, "phải tra `_lk_by_frame` (nếu không, test không kiểm gì)"
        assert all(da_giu_lock), "duyệt `_lk_by_frame` NGOÀI `_stats_lock` ⇒ nguy cơ RuntimeError"

    def test_pending_bi_day_ra_van_tinh_lai_lk_ok(self, video_source, tmp_path):
        """Mẫu pending bị kết quả VOS mới đẩy ra phải tra lại `lk_ok`, không dùng `None` chụp lúc chưa phát.

        Mất mẫu khỏi mẫu số của `lk_ok_frac` một cách **không ngẫu nhiên** (chỉ các frame "VOS về trước
        khi phát") ⇒ `lk_ok_frac` là tỉ lệ trên một tập bị lọc lệch.
        """
        from collections import deque

        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3))
        # Frame 3 đã được phát với LK ok ⇒ `_lk_by_frame` có entry; pending cũ (frame 3) chụp lúc chưa phát.
        session._lk_by_frame = deque([(3, True)], maxlen=session._lk_by_frame.maxlen)
        # 9 phần tử: 5 cũ + 4 giá trị danh tính của CÙNG frame (P1 review vòng 2)
        session._pending_drift = (3, (5, 5, 15, 15), None, 12.5, None, 10, 10, 100, 0.9)
        session._measure_drift(8, _Result(8, (6, 6, 16, 16), None))   # VOS mới ⇒ đẩy pending cũ ra

        from src.drift_samples import read_samples

        rows = read_samples(session._drift_log.path) if session._drift_log.path.exists() else []
        dong3 = [r for r in rows if r["frame_idx"] == 3]
        assert dong3, "pending cũ phải được ghi thành một dòng (không mất mẫu)"
        assert dong3[0]["lk_ok"] is True, "phải TRA LẠI `lk_ok` của frame 3, không dùng `None` cũ"


class TestCuaMadCuaLk:
    """`lk_max_mad` (ticket #38) phải **không** đổi hành vi mặc định, và phải tới được CẢ HAI tracker.

    Không có test này thì một lần sửa nhầm mặc định (vd đặt `6.0`) sẽ đi qua toàn bộ suite mà không ai
    biết — trong khi mọi số trong báo cáo (`lk_ok_frac`, `drift_iou`) gắn với 1,5.
    """

    def test_mac_dinh_van_la_1_5(self, video_source, tmp_path):
        from src.light_tracker import DEFAULT_MAX_MAD

        assert DEFAULT_MAX_MAD == 1.5, "đổi hằng số gốc phải kèm A/B live + mIoU (ticket #38)"
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3))
        assert session._cfg.lk_max_mad == DEFAULT_MAX_MAD
        assert session._lk._max_mad == DEFAULT_MAX_MAD
        assert session._interp._max_mad == DEFAULT_MAX_MAD, \
            "`_interp` quyết định ô hiển thị giữa hai lần VOS ⇒ phải cùng cửa với `_lk`"

    def test_dat_cua_mad_thi_ca_hai_tracker_cung_doi(self, video_source, tmp_path):
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3,
            lk_max_mad=6.0))
        assert session._lk._max_mad == 6.0 and session._interp._max_mad == 6.0

    def test_cau_hinh_echo_cua_mad(self, video_source, tmp_path):
        """`status.json` phải tự khai cửa MAD: không có nó thì không ai biết artifact đo ở 1,5 hay 6,0."""
        from src.live_tracking import cau_hinh_yeu_cau

        assert cau_hinh_yeu_cau()["lk_max_mad"] == 1.5
        assert cau_hinh_yeu_cau(lk_max_mad=6)["lk_max_mad"] == 6.0
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3,
            lk_max_mad=3.0))
        assert session._stats.cau_hinh["lk_max_mad"] == 3.0

    def test_cua_mad_khong_hop_le_thi_bao_loi(self, video_source, tmp_path):
        for xau in (0, -1.0):
            with pytest.raises(ValueError, match="lk_max_mad"):
                LiveTrackConfig(source=video_source, out_dir=tmp_path / "live", lk_max_mad=xau)


class TestLkNoiSuyTiLe:
    """`lk_scale=True` (20-11): phải (a) echo trong `status.json`, (b) mask warp CÙNG PHÉP với ô bao,
    (c) KHÔNG bao giờ rơi vào nhánh `shift_mask(mask, dx, dy)` — `dx,dy` ở chế độ scale không còn là
    phép biến đổi mask (review #65, P2/P3)."""

    def test_mac_dinh_la_TAT(self, video_source, tmp_path):
        from src.light_tracker import LkBoxTracker

        assert LiveTrackConfig(source=video_source, out_dir=tmp_path / "l").lk_scale is False
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3))
        assert session._lk._scale is False and session._interp._scale is False
        assert LkBoxTracker()._scale is False, "hằng số mặc định phải TẮT: số đã công bố đo ở chế độ này"

    def test_bat_thi_ca_hai_tracker_cung_bat(self, video_source, tmp_path):
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3,
            lk_scale=True))
        assert session._lk._scale is True and session._interp._scale is True

    def test_cau_hinh_echo_lk_scale(self, video_source, tmp_path):
        """Không echo thì artifact không biết ô bao được đo ở chế độ nào."""
        from src.live_tracking import cau_hinh_yeu_cau

        assert cau_hinh_yeu_cau()["lk_scale"] is False
        assert cau_hinh_yeu_cau(lk_scale=True)["lk_scale"] is True
        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3,
            lk_scale=True))
        assert session._stats.cau_hinh["lk_scale"] is True

    def test_mask_duoc_warp_CUNG_PHEP_voi_o_bao(self, video_source, tmp_path, monkeypatch):
        """Nơi DUY NHẤT mask và ô bao được ghép với nhau (`_result_threaded`). Nếu mask chỉ dịch
        trong khi ô co giãn thì trên hình mask và ô lệch nhau — không test nào phủ chỗ này (review #65)."""
        from src.light_tracker import warp_mask

        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3,
            lk_scale=True))
        frame = np.full((48, 64, 3), 90, np.uint8)
        # Mốc: mask VOS là hình chữ nhật 10×10 tại (5,5)
        base_mask = np.zeros((48, 64), bool)
        base_mask[5:15, 5:15] = True
        base = type("R", (), {"frame_idx": 1, "bbox": (5, 5, 15, 15), "mask": base_mask,
                              "elapsed_ms": 1.0})()
        # `_frame_index = 3` ⇒ sau khi tăng thành 4, `4 % 3 != 0` nên KHÔNG gọi `_worker.submit`
        # (session chưa `run()` ⇒ `_worker` là None).
        session._frame_index = 3
        session._vos_state = (1, base, frame, 0.0, 1.0, 0.0, 0.0, 0.0)
        # Bước nội suy GIẢ: phóng 1,5× quanh tâm ô ⇒ last_matrix không phải tịnh tiến
        import numpy as _np
        matrix = _np.array([[1.5, 0.0, -5.0], [0.0, 1.5, -5.0]], _np.float32)
        # Vá trên INSTANCE, không vá `property` lên CLASS: bản đầu làm vậy ⇒ rò sang mọi test khác
        # dùng `LkBoxTracker` (tự bắt được khi chạy cùng file).
        monkeypatch.setattr(session._interp, "update", lambda _g: ((3, 3, 30, 30), True))
        monkeypatch.setattr(session._interp, "last_matrix", matrix)
        out = session._result_threaded(frame)
        want = warp_mask(base_mask, matrix)
        assert out.mask is not None and (out.mask == want).all(), "mask phải warp cùng phép"
        assert out.mask.sum() > base_mask.sum(), "1,5× ⇒ mask to ra"

    def test_khong_bao_gio_dung_shift_mask_khi_bat_scale(self, video_source, tmp_path, monkeypatch):
        """`dx,dy` ở chế độ scale chỉ là delta góc ô bao ĐÃ đổi kích thước ⇒ dùng `shift_mask` là sai.
        Chặn bằng test để nhánh đó không quay lại."""
        from src import live_tracking as lt

        session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3,
            lk_scale=True))
        goi = []
        that = lt.shift_mask

        def theo_doi(mask, dx, dy):
            goi.append((dx, dy))
            return that(mask, dx, dy)

        monkeypatch.setattr(lt, "shift_mask", theo_doi)
        frame = np.full((48, 64, 3), 90, np.uint8)
        base_mask = np.zeros((48, 64), bool)
        base_mask[5:15, 5:15] = True
        base = type("R", (), {"frame_idx": 1, "bbox": (5, 5, 15, 15), "mask": base_mask,
                              "elapsed_ms": 1.0})()
        # `_frame_index = 3` ⇒ sau khi tăng thành 4, `4 % 3 != 0` nên KHÔNG gọi `_worker.submit`
        # (session chưa `run()` ⇒ `_worker` là None).
        session._frame_index = 3
        session._vos_state = (1, base, frame, 0.0, 1.0, 0.0, 0.0, 0.0)
        session._interp.last_matrix = np.array([[1.0, 0.0, 3.0], [0.0, 1.0, 2.0]], np.float32)
        monkeypatch.setattr(session._interp, "update", lambda _g: ((8, 7, 18, 17), True))
        out = session._result_threaded(frame)
        # `assert out.mask is not None` là BẮT BUỘC: nếu `_result_threaded` return sớm (mask None) thì
        # `goi == []` đúng một cách vô nghĩa ⇒ test xanh rỗng (review #65 vòng 2).
        assert out.mask is not None
        assert goi == [], "ở chế độ scale KHÔNG được gọi shift_mask"


def test_mask_KHONG_bi_warp_bang_matrix_CU_khi_LK_mat_dau():
    """`last_matrix` KHÔNG được reset khi `ok=False` (đúng thiết kế), nên phải ghim: lúc LK mất dấu,
    mask KHÔNG được warp bằng matrix của bước trước — pipeline trả `base_result` (mask gốc)."""
    session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
        source=str(__file__), out_dir=__import__("pathlib").Path("/tmp") / "live", display_fps=100,
        vos_every=3, lk_scale=True))
    frame = np.full((48, 64, 3), 90, np.uint8)
    base_mask = np.zeros((48, 64), bool)
    base_mask[5:15, 5:15] = True
    base = type("R", (), {"frame_idx": 1, "bbox": (5, 5, 15, 15), "mask": base_mask,
                          "elapsed_ms": 1.0})()
    session._frame_index = 3
    session._vos_state = (1, base, frame, 0.0, 1.0, 0.0, 0.0, 0.0)
    # Bước trước để lại matrix của một bước scale thành công…
    session._interp.last_matrix = np.array([[1.5, 0, -5], [0, 1.5, -5]], np.float32)
    # …rồi bước này LK mất dấu
    session._interp.update = lambda _g: (None, False)
    out = session._result_threaded(frame)
    assert out.mask is base_mask, "LK mất dấu ⇒ phải trả mask GỐC của VOS, không warp bằng matrix cũ"
    assert out.bbox == (5, 5, 15, 15)


# ------------------------------------------------- ticket #39: chẩn đoán LK ra CSV + status.json


def _session_ghi_csv(tmp_path):
    """Session tối thiểu CHỈ để gọi `_ghi_o_hien_thi` (không nạp model, không mở nguồn)."""
    import threading
    from types import SimpleNamespace

    from src.live_tracking import LiveTrackStats, LiveTrackingSession

    s = object.__new__(LiveTrackingSession)
    s._shown_fh = None
    s._shown_loi = ""
    s._cfg = SimpleNamespace(dump_shown_csv=str(tmp_path / "shown.csv"))
    s._stats = LiveTrackStats()
    s._stats_lock = threading.Lock()
    return s


def test_ghi_o_hien_thi_co_du_cot_chan_doan_va_o_trong_la_chuoi_rong(tmp_path):
    """CSV phải có 5 cột chẩn đoán ở CUỐI (ticket #39) và ô không đo được phải TRỐNG, không phải `0`."""
    import csv

    s = _session_ghi_csv(tmp_path)
    s._ghi_o_hien_thi(7, (10, 20, 30, 40), False,
                      {"ly_do": "mad_du", "ly_do_khop": None, "scale": 1.0,
                       "angle_deg": 0.0, "n_diem": 42})
    # CA f62 của ticket: KHÔNG có ô hiển thị nhưng CÓ chẩn đoán (`seed_rong`, 0 điểm). Bản trước để
    # `o=""` ⇒ dòng chỉ 8 field ⇒ `ly_do` đọc thành giá trị cột `angle_deg` (P1 review PR #66).
    s._ghi_o_hien_thi(9, None, False,
                      {"ly_do": "seed_rong", "ly_do_khop": None, "scale": 1.0,
                       "angle_deg": 0.0, "n_diem": 0, "khop": False})
    # ca (a): similarity ĐƯỢC DÙNG ⇒ `scale`/`angle_deg` phải nằm ĐÚNG CỘT (hoán vị hai cột này từng
    # không bị test nào bắt — P2 review vòng 2)
    s._ghi_o_hien_thi(10, (11, 21, 31, 41), True,
                      {"ly_do": "ok_scale", "ly_do_khop": None, "scale": 1.06,
                       "angle_deg": 1.5, "n_diem": 58, "khop": True})
    s._ghi_o_hien_thi(8, None, None, None)          # không có LK (vos_every=1) ⇒ mọi ô chẩn đoán TRỐNG
    s._shown_fh.close()
    raw = list(csv.reader((tmp_path / "shown.csv").open(encoding="utf-8")))
    # 12 cột: thêm `bam` (21-11, P4) để đo "0 frame có ô khi bam=no_evidence" trên artifact.
    assert len(raw[0]) == 12, raw[0]
    assert all(len(r) == 12 for r in raw), [(i, len(r)) for i, r in enumerate(raw)]
    rows = [dict(zip(raw[0], r)) for r in raw[1:]]
    assert list(rows[0]) == ["frame_idx", "x1", "y1", "x2", "y2", "lk_ok",
                             "ly_do", "ly_do_khop", "scale", "angle_deg", "n_diem", "bam"]
    assert rows[0]["ly_do"] == "mad_du" and rows[0]["ly_do_khop"] == "" and rows[0]["n_diem"] == "42"
    # dòng 2 = frame 9 (không có ô, CÓ chẩn đoán) — phải đọc ĐÚNG cột, không lệch
    assert rows[1]["frame_idx"] == "9" and rows[1]["x1"] == "" and rows[1]["x2"] == ""
    assert rows[1]["lk_ok"] == "0" and rows[1]["ly_do"] == "seed_rong"
    assert rows[1]["n_diem"] == "0"      # ĐO ĐƯỢC 0 điểm (seed rỗng), KHÔNG phải "chưa đo"
    assert rows[1]["scale"] == ""        # similarity không dùng ⇒ TRỐNG (không ghi 1.0000 giả)
    # dòng 3 = frame 10 (similarity dùng thật) ⇒ scale/angle ĐÚNG CỘT
    assert rows[2]["ly_do"] == "ok_scale" and rows[2]["scale"] == "1.0600"
    assert rows[2]["angle_deg"] == "1.50" and rows[2]["n_diem"] == "58"
    # dòng 4 = frame 8 (chưa có LK) ⇒ mọi ô chẩn đoán TRỐNG
    assert rows[3]["ly_do"] == "" and rows[3]["n_diem"] == "" and rows[3]["scale"] == ""
    # chế độ `shift`: `scale`/`angle_deg` phải TRỐNG dù tracker luôn reset 1.0/0.0 (P2 review #66)
    assert rows[0]["ly_do"] == "mad_du" and rows[0]["scale"] == "" and rows[0]["angle_deg"] == ""


def test_status_payload_co_chan_doan_lk_va_None_khi_chua_co():
    """`chan_doan_lk` là chẩn đoán của frame GẦN NHẤT; chưa có bước LK ⇒ `None` (không phải dict rỗng)."""
    from src.live_tracking import LiveTrackStats, status_payload

    assert status_payload(LiveTrackStats())["chan_doan_lk"] is None
    st = LiveTrackStats(chan_doan_lk={"frame_idx": 5, "ly_do": "ok_shift", "n_diem": 30})
    assert status_payload(st)["chan_doan_lk"]["ly_do"] == "ok_shift"


def test_chan_doan_lk_trong_status_la_cua_DUNG_frame_da_ghi(video_source, tmp_path, monkeypatch):
    """P2 review PR #66: tiêu chí "status.json có chẩn đoán của frame gần nhất" trước đây **chỉ** được
    chứng minh bằng lần chạy thật — xoá 2 dòng nối `_chan_doan_frame` → `chan_doan_lk` không test nào đỏ.

    Đi đúng đường thật: `_result_threaded` (snapshot) → `_update_stats` (ghi vào stats).
    """
    from src.live_tracking import LiveTrackConfig, LiveTrackingSession

    session = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
        source=video_source, out_dir=tmp_path / "live", display_fps=100, vos_every=3))
    frame = np.full((48, 64, 3), 90, np.uint8)
    base_mask = np.zeros((48, 64), bool)
    base_mask[5:15, 5:15] = True
    base = type("R", (), {"frame_idx": 1, "bbox": (5, 5, 15, 15), "mask": base_mask,
                          "elapsed_ms": 1.0})()
    session._frame_index = 4                        # 5 % 3 != 0 ⇒ không submit
    session._vos_state = (1, base, frame, 0.0, 1.0, 0.0, 0.0, 0.0)
    monkeypatch.setattr(session._interp, "update", lambda _g: (None, False))
    monkeypatch.setattr(session._interp, "last_ly_do", "mad_du")
    monkeypatch.setattr(session._interp, "last_ly_do_khop", "mad_du")
    monkeypatch.setattr(session._interp, "last_n_diem", 7)
    out = session._result_threaded(frame)
    session._update_stats(out)
    cd = session._stats.chan_doan_lk
    assert cd and cd["ly_do"] == "mad_du" and cd["ly_do_khop"] == "mad_du"
    assert cd["n_diem"] == 7 and cd["khop"] is False
    # `frame_idx` phải là frame VỪA GHI, không phải frame trước
    assert cd["frame_idx"] == session._frame_index

    # `khop` phải LẤY TỪ TRACKER (mutant hằng `False` sẽ làm `scale`/`angle_deg` luôn trống ở chế độ
    # `lk_scale` — mất đúng thứ ticket này sinh ra để phơi)
    monkeypatch.setattr(session._interp, "last_khop_similarity", True)
    monkeypatch.setattr(session._interp, "last_scale", 1.25)
    session._frame_index = 7          # 8 % 3 != 0 ⇒ không gọi `_worker.submit` (session chưa `run()`)
    session._update_stats(session._result_threaded(frame))
    cd = session._stats.chan_doan_lk
    assert cd["khop"] is True and cd["scale"] == 1.25, cd


class TestBamCoBangChung:
    """`bam` = **có bằng chứng về vật** (plan 21-11 P4) — khoá riêng, KHÔNG nhồi vào `state`.

    Vì sao phải có: `LiveStatusResponse.state` chỉ có stopped/loading/running/error, nên panel in
    "running" trong lúc hệ không có bằng chứng nào; và `lost_streak` một mình thì SAI, vì đường hybrid
    vẫn bám đúng bằng LK khi model mất dấu (ẩn ô theo `lost_streak` = xoá phần đang chạy đúng).
    """

    @staticmethod
    def _session():
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        return LiveTrackingSession(_Noop(), LiveTrackConfig(source="x", out_dir="/tmp/khong-dung",
                                                            vos_every=2))

    @staticmethod
    def _mask(rong=False):
        m = np.zeros((48, 64), bool)
        if not rong:
            m[10:30, 10:30] = True
        return m

    @staticmethod
    def _mask_rong_240x320():
        """Mask cùng khung với `test_annotate_khong_ve_o_khi_no_evidence` (11-12)."""
        m = np.zeros((240, 320), bool)
        m[50:150, 50:150] = True
        return m

    def test_mask_rong_hai_frame_lien_tiep_moi_bao_no_evidence(self):
        s = self._session()
        s._lk_ok_frame = True
        s._cap_nhat_bang_chung(False)                    # frame 1: có mask, LK ok
        assert s._stats.bam == "tracking"
        s._cap_nhat_bang_chung(True)                     # frame 2: mask rỗng LẦN ĐẦU
        assert s._stats.bam == "tracking", "một frame trượt KHÔNG được làm ô nhấp nháy"
        s._cap_nhat_bang_chung(True)                     # frame 3: rỗng liên tiếp ⇒ thôi vẽ
        assert s._stats.bam == "no_evidence"
        assert s._stats.bam_ly_do == "mask_rong"
        assert s._stats.bam_no_evidence_n == 1
        s._cap_nhat_bang_chung(False)                    # có mask lại ⇒ về tracking NGAY
        assert s._stats.bam == "tracking" and s._stats.bam_ly_do == ""

    def test_lk_tu_choi_KHONG_phai_khong_co_bang_chung(self):
        """ĐÍNH CHÍNH 21-11 (đo thật `binh2` 400 frame): bản nháp đầu coi `lk_ok = False` là
        "không có bằng chứng" và nó báo oan **296/400 frame (74 %)** — vì khi LK từ chối,
        `_result_threaded` trả `base_result` = ô VOS THẬT của frame VOS gần nhất, tức vẫn là quan sát
        (chỉ CŨ). Nếu ẩn ô theo luật đó thì gần cả buổi demo không có ô, trong khi ô đang đúng.
        Độ cũ đã có số riêng (`mask_age_total_ms`).
        """
        s = self._session()
        s._lk_ok_frame = False
        for _ in range(3):
            s._cap_nhat_bang_chung(False)
        assert s._stats.bam == "tracking"

    def test_lost_streak_cao_van_tracking_khi_lk_bam_dung(self):
        """Đường hybrid: model mất dấu nhưng LK vẫn nội suy đúng ⇒ KHÔNG được ẩn ô."""
        s = self._session()
        s._lk_ok_frame = True
        s._stats.lost_streak = 9
        for _ in range(3):
            s._cap_nhat_bang_chung(False)
        assert s._stats.bam == "tracking"

    def test_annotate_khong_ve_o_khi_no_evidence(self):
        """Ô phải BIẾN MẤT khỏi ảnh (không chỉ panel) — hội đồng nhìn ảnh, không đọc JSON."""
        from src import hud_style
        from src.live_tracking import _FrameResult

        s = self._session()
        # 11-12: khung 64×48 KHÔNG dùng được nữa vì thanh thông số/chip tự BỎ khi không đọc được
        # (`toi_da < 24 px`) ⇒ ảnh no_evidence sạch trắng và `khong_o.sum() > 0` đỏ OAN. Dùng
        # khung 320×240 (cỡ thật của clip e2e) — bất biến cần kiểm (ô/mask bị ẩn) không đổi.
        frame = np.zeros((240, 320, 3), np.uint8)
        res = _FrameResult(1, (40, 40, 200, 200), self._mask_rong_240x320(), 1.0)
        s._stats.bam = "tracking"
        co_o = s._annotate(frame, res)
        # 11-12: ô vẽ màu XANH (`hud_style.MAU_BOX`), cùng bảng màu với đường CLI.
        assert (co_o == np.array(hud_style.MAU_BOX, np.uint8)).all(axis=2).any(), \
            "có bằng chứng mà không vẽ ô ⇒ test vô nghĩa"
        s._stats.bam = "no_evidence"
        s._stats.bam_ly_do = "mask_rong"
        khong_o = s._annotate(frame, res)
        # 12-12: KHÔNG còn chữ HUD nào (banner/chip đã bỏ theo yêu cầu người dùng) ⇒ bất biến cũ
        # "phải còn chữ HUD" không còn đúng. Bất biến MỚI: ảnh no_evidence phải có CHẤM ĐỎ ở góc
        # trên-trái (nếu không thì màn hình trắng trơn, người xem tưởng hệ treo).
        goc = khong_o[2:22, 2:22]
        assert ((goc[:, :, 2] > 200) & (goc[:, :, 1] < 90) & (goc[:, :, 0] < 90)).sum() > 20, \
            "no_evidence: không có chấm đỏ ⇒ ảnh trắng trơn, không có dấu hiệu gì"
        # 11-12: KHÔNG dùng "đếm tổng pixel vẽ" làm proxy nữa — chip trạng thái nay tự CẮT cho vừa
        # khung nên số pixel mực đổi theo bề rộng khung chứ không theo việc ô có bị ẩn hay không
        # (đo: khung 64 px cho 2 742 px mực khi no_evidence > 2 434 px khi tracking ⇒ test đỏ OAN).
        # Kiểm ĐÚNG bất biến: ảnh no_evidence không được có pixel màu Ô (xanh) lẫn màu MASK.
        assert not (khong_o == np.array(hud_style.MAU_BOX, np.uint8)).all(axis=2).any(), \
            "no_evidence vẫn còn pixel màu Ô xanh ⇒ ô chưa bị ẩn"
        assert int((khong_o > 0).sum()) < 3 * int((co_o > 0).sum()), \
            "no_evidence vẽ nhiều gấp >3 lần ảnh có bằng chứng ⇒ nghi ô/mask chưa bị ẩn"

    def test_payload_co_ba_khoa_va_None_khong_bi_doc_thanh_dang_bam(self):
        from src.live_tracking import LiveTrackStats, status_payload

        p = status_payload(LiveTrackStats())
        assert p["bam"] is None, "chưa chạy frame nào ⇒ 'chưa xác định', KHÔNG phải 'tracking'"
        assert p["bam_ly_do"] is None and p["bam_no_evidence_n"] == 0
        assert "state" in p and p["state"] != "no_evidence", "không được nhét giá trị mới vào `state`"


class TestBamVoiLamMuotMask:
    """Bật `--mask-smoothing` thì `lost` (mask ĐÃ LÀM MƯỢT) ≠ `raw_lost` (mask THẬT của model).

    `MaskSmoother` GIỮ mask cũ tới `max_hold = 2` chu kỳ VOS ⇒ model vừa trả mask rỗng mà `lost = False`.
    Nếu `bam` chỉ nhìn `lost` thì hệ vẫn báo `tracking` và vẫn vẽ mask/ô GIỮ trong ~2 chu kỳ VOS sau khi
    model đã mất vật (review 21-11, P2).
    """

    def test_raw_lost_thang_lost_da_lam_muot(self):
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        s = LiveTrackingSession(_Noop(), LiveTrackConfig(source="x", out_dir="/tmp/khong-dung",
                                                         vos_every=2, mask_smoothing=0.5))
        # model KHÔNG thấy vật (raw_lost=True) nhưng mask hiển thị còn (bộ lọc giữ) ⇒ lost=False
        s._cap_nhat_bang_chung(False, raw_lost=True)
        s._cap_nhat_bang_chung(False, raw_lost=True)
        assert s._stats.bam == "no_evidence"
        assert s._stats.bam_ly_do == "mask_rong"
        # model thấy vật lại ⇒ lập tức tracking
        s._cap_nhat_bang_chung(False, raw_lost=False)
        assert s._stats.bam == "tracking"

    def test_mac_dinh_KHONG_lam_muot_thi_raw_lost_bang_lost(self):
        """Đường mặc định: `_smooth` không set `raw_lost` ⇒ `getattr(..., lost)` ⇒ hai giá trị bằng nhau."""
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        s = LiveTrackingSession(_Noop(), LiveTrackConfig(source="x", out_dir="/tmp/khong-dung"))
        assert s._smoother is None            # mặc định TẮT làm mượt (đo 10-11: không cải thiện)
        s._cap_nhat_bang_chung(True)
        s._cap_nhat_bang_chung(True)
        assert s._stats.bam == "no_evidence"


class TestCsvKhopAnhKhiKhongBangChung:
    """CSV ô-hiển-thị phải nói CÙNG một chuyện với ẢNH, và mẫu drift KHÔNG được biến mất (review 21-11).

    Hai lỗi bị bắt trong một lần:
      - **P2 off-by-one**: `shown` được tính bằng `bam` của frame TRƯỚC ⇒ đúng frame chuyển trạng thái,
        CSV ghi "có toạ độ + bam=no_evidence" trong khi ảnh không có ô.
      - **P1 che mẫu**: bản nháp cho `shown = None` rồi dùng luôn cho drift ⇒ các frame mất dấu (đúng
        loại mẫu xấu nhất) bị loại khỏi `drift_iou` ⇒ chỉ số tự đẹp lên. Nay drift chấm trên ô QUAN SÁT
        và CSV drift có cột `bam` để LỌC, không che.
    """

    class _EngineRong:
        """`start` trả mask thật; `process` trả **mask rỗng nhưng bbox HỢP LỆ** (ca thật: SAM 2 vẫn trả
        bbox khi mask đã rỗng) — đúng ca phân biệt được "vá đã ẩn ô" với "ô vốn suy biến `(0,0,0,0)`"."""

        def __init__(self, rong_tu=1):
            self.rong_tu = rong_tu
            self.n = 0

        def _r(self, mask, bbox, score=1.0):
            return type("R", (), {"frame_idx": self.n, "mask": mask, "bbox": bbox,
                                  "score": score, "elapsed_ms": 1.0})()

        def start(self, frame, bbox):
            m = np.zeros(frame.shape[:2], bool)
            m[20:60, 20:60] = True
            return self._r(m, (20, 20, 60, 60))

        def process(self, frame):
            self.n += 1
            if self.n >= self.rong_tu:
                return self._r(np.zeros(frame.shape[:2], bool), (20, 20, 60, 60))
            m = np.zeros(frame.shape[:2], bool)
            m[20:60, 20:60] = True
            return self._r(m, (20, 20, 60, 60))

        def reset(self):
            self.n = 0

    def test_csv_trong_toa_do_va_bam_no_evidence_cung_dong(self, textured_video, tmp_path):
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        out = tmp_path / "live"
        _pre_select(out)
        LiveTrackingSession(self._EngineRong(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=2,
            loop_files=True, dump_shown_csv=str(out / "shown.csv"))).run(stop_event=_StopAfter(30))

        rows = list(csv.DictReader((out / "shown.csv").open(encoding="utf-8")))
        ne = [r for r in rows if r["bam"] == "no_evidence"]
        assert ne, "phải có frame no_evidence thì test mới có nghĩa"
        for r in ne:
            assert r["x1"] == "" and r["x2"] == "", (
                f"frame {r['frame_idx']}: bam=no_evidence mà CSV vẫn ghi toạ độ ô ⇒ CSV và ảnh lệch nhau")
        # ... và các frame CÓ bằng chứng vẫn phải có toạ độ (không ẩn bừa)
        assert any(r["bam"] == "tracking" and r["x1"] != "" for r in rows)

    def test_mau_drift_khong_bi_che_khi_no_evidence(self, textured_video, tmp_path):
        """Mẫu drift của frame `no_evidence` VẪN phải có mặt (có cột `bam` để lọc ở khâu phân tích)."""
        from src.drift_samples import read_samples
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        out = tmp_path / "live"
        _pre_select(out)
        LiveTrackingSession(self._EngineRong(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=2,
            loop_files=True)).run(stop_event=_StopAfter(30))

        rows = read_samples(out / "drift_samples.csv")
        assert any(r["bam"] == "no_evidence" for r in rows), (
            "ảnh đã ẩn ô ở frame đó nhưng CSV drift phải GIỮ mẫu — nếu không, `drift_iou` tự đẹp lên")
        # GIÁ TRỊ, không chỉ sự tồn tại (review vòng 2, P2): nhánh pending từng ghi `bam` còn nhánh
        # THƯỜNG thì không ⇒ "lọc theo bam" trên máy thật trả rỗng. Mẫu `no_evidence` phải có số đo.
        co_bam_ne = [r for r in rows if r["bam"] == "no_evidence" and r["drift_iou"] is not None]
        assert co_bam_ne, "mẫu `no_evidence` phải có `drift_iou` (mẫu xấu nhất KHÔNG được bỏ)"
        for r in co_bam_ne:
            assert r["hien_thi"] != (None, None, None, None), "và phải có ô quan sát để đối chiếu"

    def test_nhanh_thuong_cung_ghi_bam(self):
        """Nhánh THƯỜNG (frame đã phát trước khi kết quả VOS về) cũng phải ghi `bam`.

        Đây là nhánh PHỔ BIẾN trên máy thật (VOS ~100 ms > nhịp phát 33 ms) — bản trước chỉ ghi `bam` ở
        nhánh pending nên "lọc theo bam" gần như luôn rỗng (review vòng 2, P2).
        """
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        session = LiveTrackingSession(_Noop(), LiveTrackConfig(source="x", out_dir="/tmp/khong-dung",
                                                              vos_every=2))
        # Giả lập: frame 5 ĐÃ phát với `bam = no_evidence`, rồi kết quả VOS của frame 5 mới về.
        session._shown_by_frame.append((5, (10, 10, 50, 50)))
        session._lk_by_frame.append((5, True))
        session._bam_by_frame.append((5, "no_evidence"))
        session._stats.bam = "no_evidence"
        assert session._bam_of(5) == "no_evidence"
        assert session._bam_of(99) is None, "frame chưa phát ⇒ CHƯA BIẾT, không phải 'tracking'"


class TestRawLostSongSotQuaFrameResult:
    """P1 review vòng 2: `_smooth` gắn `raw_lost` lên `base_result`, nhưng nhánh **LK ok** dựng
    `_FrameResult` MỚI ⇒ cờ bị rơi ⇒ với `--mask-smoothing` (bộ lọc giữ mask cũ 2 chu kỳ) hệ vẫn báo
    `tracking` và vẫn vẽ ô dù model không thấy vật.

    Test cũ (gọi thẳng `_cap_nhat_bang_chung`) không đi qua `_smooth`/`_result_threaded` nên KHÔNG bắt
    được — đúng lỗ hổng review chỉ ra. Test này chạy **end-to-end** qua `run()`.
    """

    class _EngineRongSau:
        """Mask thật 2 frame đầu, sau đó **mask rỗng** mãi (bbox vẫn hợp lệ như SAM 2 hay trả)."""

        def __init__(self, rong_tu=2):
            self.rong_tu = rong_tu
            self.n = 0

        def _r(self, mask, bbox):
            return type("R", (), {"frame_idx": self.n, "mask": mask, "bbox": bbox,
                                  "score": 1.0, "elapsed_ms": 1.0})()

        def start(self, frame, bbox):
            m = np.zeros(frame.shape[:2], bool)
            m[20:60, 20:60] = True
            return self._r(m, (20, 20, 60, 60))

        def process(self, frame):
            self.n += 1
            m = np.zeros(frame.shape[:2], bool)
            if self.n < self.rong_tu:
                m[20:60, 20:60] = True
            return self._r(m, (20, 20, 60, 60))

        def reset(self):
            self.n = 0

    def test_bat_lam_muot_van_bao_no_evidence(self, textured_video, tmp_path):
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        out = tmp_path / "live"
        _pre_select(out)
        # `vos_every=2` là BẮT BUỘC: đường `vos_every=1` (`_result_inline`) trả chính object kết quả
        # của model nên `raw_lost` không bao giờ rơi — lỗi chỉ có ở `_result_threaded` (nhánh LK ok
        # dựng `_FrameResult` MỚI). Dùng `vos_every=1` thì test xanh cả khi KHÔNG vá (đã bị bắt đúng
        # một lần bằng mutant).
        session = LiveTrackingSession(self._EngineRongSau(), LiveTrackConfig(
            source=textured_video, out_dir=out, display_fps=100, vos_every=2,
            mask_smoothing=0.5, loop_files=True))
        session.run(stop_event=_StopAfter(16))

        assert session._stats.mask_holds > 0, "bộ lọc phải THẬT SỰ giữ mask cũ thì test mới có nghĩa"
        assert session._stats.bam == "no_evidence", (
            "mask bị GIỮ nên `lost = False`, nhưng model không thấy vật ⇒ vẫn phải là no_evidence")
        assert session._stats.bam_ly_do == "mask_rong"


class TestTruyenRawLostQuaResultThreaded:
    """Ghim ĐÚNG chỗ rơi cờ: `_result_threaded` nhánh **LK ok** dựng `_FrameResult` MỚI.

    Test end-to-end (`TestRawLostSongSotQuaFrameResult`) không bắt được mutant vì trên clip test LK có
    thể trả `ok=False` ⇒ nhánh trả `base_result` (còn nguyên cờ). Test này thay `_interp` bằng stub
    `ok=True` để ĐI ĐÚNG nhánh đó — mutant `raw_lost=None` làm nó ĐỎ (đã kiểm).
    """

    def test_nhanh_lk_ok_giu_co_raw_lost(self):
        import time

        import numpy as np

        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        class _InterpOk:
            """Luôn `ok=True`, dịch 0 px ⇒ `_result_threaded` đi nhánh `ok`."""

            last_ly_do = "ok"
            last_ly_do_khop = None
            last_scale = 1.0
            last_angle_deg = 0.0
            last_n_diem = 12
            last_khop_similarity = False
            last_matrix = None

            def reset(self, gray, bbox):
                self._bbox = tuple(bbox)

            def update(self, gray):
                return self._bbox, True

        session = LiveTrackingSession(_Noop(), LiveTrackConfig(source="x", out_dir="/tmp/khong-dung",
                                                              vos_every=2))
        session._interp = _InterpOk()
        frame = np.zeros((48, 64, 3), np.uint8)
        mask = np.zeros((48, 64), bool)
        mask[10:30, 10:30] = True
        base = type("R", (), {"frame_idx": 1, "mask": mask, "bbox": (10, 10, 30, 30),
                              "score": 1.0, "elapsed_ms": 40.0,
                              "raw_lost": True})()
        session._vos_state = (1, base, session._gray(frame), time.perf_counter(), 40.0, 1.0, 0.0, 0.0)
        out = session._result_threaded(frame)
        assert out.mask is not None and out.mask.any(), "mask phải còn (bộ lọc giữ) để test có nghĩa"
        assert out.raw_lost is True, (
            "cờ `raw_lost` bị RƠI ở nhánh LK ok ⇒ `--mask-smoothing` giữ mask cũ sẽ làm hệ báo "
            "`tracking` dù model không thấy vật (P1 review vòng 2)")


class TestBamOfDocDequeDuoiLock:
    """P1 review vòng 3: `_bam_of` duyệt `_bam_by_frame` (append ở luồng chính dưới `_stats_lock`) từ
    luồng VOS ⇒ `RuntimeError: deque mutated during iteration` ⇒ `_VosWorker` bắt `Exception` ⇒ **cả
    phiên live thành `error`**. Đúng lớp lỗi P1 đã bị bắt cho `_lk_ok_of`.

    Test ĐO ĐIỀU KIỆN LOCK, không phụ thuộc may rủi (race không tái lập được trong unit test).
    """

    class _DequeGhi(  # deque ghi lại trạng thái lock tại thời điểm duyệt
        __import__("collections").deque
    ):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.locked_khi_duyet = []

        def __reversed__(self):
            self.locked_khi_duyet.append(self._lock_do.locked())
            return super().__reversed__()

    def _session(self):
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        return LiveTrackingSession(_Noop(), LiveTrackConfig(source="x", out_dir="/tmp/khong-dung",
                                                            vos_every=2))

    def test_bam_of_giu_lock_khi_duyet(self):
        session = self._session()
        d = self._DequeGhi(maxlen=90)
        d._lock_do = session._stats_lock
        session._bam_by_frame = d
        session._bam_by_frame.append((5, "no_evidence"))
        assert session._bam_of(5) == "no_evidence"
        assert d.locked_khi_duyet == [True], (
            "duyệt deque ngoài `_stats_lock` ⇒ có thể RuntimeError làm chết phiên (P1 vòng 3)")

    def test_bam_of_locked_khong_tu_lock(self):
        """Biến thể `_locked` dùng ở chỗ ĐANG giữ lock — nếu nó tự lock thì DEADLOCK
        (`_stats_lock` là `threading.Lock`, không phải RLock)."""
        session = self._session()
        session._bam_by_frame.append((7, "tracking"))
        with session._stats_lock:
            assert session._bam_of_locked(7) == "tracking"


class _EngineVatTo:
    """Engine giả có vật **đủ lớn** để qua `signature_quality_ok` (`DEFAULT_MIN_AREA = 600` px).

    `FakeEngine` mặc định trả mask 10×10 = **100 px** ⇒ neo bị cổng chất lượng loại ⇒ `track_cos`
    luôn `None` (đúng hành vi mong đợi, nhưng không dùng được để test đường chấm).
    """

    def __init__(self, canh=40):
        self.canh = canh
        self.processed = 0

    def start(self, frame, bbox):
        self.processed = 1
        return self._result(0, (10, 10, 10 + self.canh, 10 + self.canh), frame.shape)

    def process(self, frame):
        self.processed += 1
        x = 10 + (self.processed % 3)
        return self._result(self.processed, (x, 10, x + self.canh, 10 + self.canh), frame.shape)

    @staticmethod
    def _result(index, bbox, shape):
        mask = np.zeros(shape[:2], bool)
        mask[bbox[1]:bbox[3], bbox[0]:bbox[2]] = True
        return _Result(index, bbox, mask)


class TestDanhTinhChayOHaiDuongVOS:
    """P2 review 21-11: test allowlist chỉ kiểm TÊN khoá ⇒ nếu `_store_vos` quên gọi

    `_cap_nhat_danh_tinh` thì `track_cos` im lặng `None` mà cả suite vẫn xanh (đúng bug 6/6 lần chạy
    đã gặp trước commit `214e74b`). Test này khoá HÀNH VI ở cả hai đường VOS.
    """

    @pytest.mark.parametrize("vos_every", [1, 3])
    def test_track_cos_co_so_o_ca_hai_duong(self, video_source, tmp_path, vos_every):
        out = tmp_path / f"live{vos_every}"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 5, "y": 5, "w": 20, "h": 16}), encoding="utf-8")
        sess = LiveTrackingSession(_EngineVatTo(), LiveTrackConfig(
            source=video_source, out_dir=out, vos_every=vos_every, display_fps=60,
            stop_after_frames=12))
        st = sess.run()
        # `track_cos_n >= 1` ⇒ đã chấm được ít nhất 1 lần ⇒ neo có mẫu và `cos` không None
        assert (st.track_cos_n or 0) >= 1, f"vos_every={vos_every}: track_cos không hề được chấm"
        assert st.bbox_w and st.bbox_h and st.mask_area is not None


class _EngineRongSau(_EngineVatTo):
    """Vật đủ lớn 5 frame đầu rồi model trả mask RỖNG (mất dấu) — để kiểm nhánh mask thô."""

    def process(self, frame):
        self.processed += 1
        if self.processed > 5:
            bbox = (10, 10, 10 + self.canh, 10 + self.canh)
            return _Result(self.processed, bbox, np.zeros(frame.shape[:2], bool))
        return super().process(frame)


class TestDanhTinhDungMaskThoKhiLamMuot:
    """P2 review 21-11: với `--mask-smoothing 0.5`, smoother GIỮ mask cũ khi model trả rỗng.

    Nếu chấm danh tính trên `result.mask` (đã làm mượt) thì `track_cos`/`mask_area` **mù đúng lúc
    model mất vật** — tức đúng lúc cần phát hiện nhất. Phải dùng mask THÔ.
    """

    @pytest.mark.parametrize("vos_every", [1, 3])
    def test_mask_area_theo_mask_tho_khong_theo_mask_giu(self, video_source, tmp_path, vos_every):
        out = tmp_path / "live_smooth"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 10, "y": 10, "w": 40, "h": 40}), encoding="utf-8")
        sess = LiveTrackingSession(_EngineRongSau(), LiveTrackConfig(
            source=video_source, out_dir=out, vos_every=vos_every, display_fps=60,
            mask_smoothing=0.5, stop_after_frames=12))
        st = sess.run()
        # mask THÔ đã rỗng ở các frame cuối ⇒ mask_area phải về 0 (nếu dùng mask đã GIỮ thì > 0)
        assert st.mask_area == 0, f"mask_area={st.mask_area} ⇒ đang chấm trên mask đã làm mượt"


class _EngineXenKeRong(_EngineVatTo):
    """Có mask ở lần gọi CHẴN, mask RỖNG ở lần gọi LẺ (mô phỏng model chập chờn)."""

    def process(self, frame):
        r = super().process(frame)
        if self.processed % 2 == 1:
            bbox = (10, 10, 10 + self.canh, 10 + self.canh)
            return _Result(self.processed, bbox, np.zeros(frame.shape[:2], bool))
        return r


class TestDongCsvMotTheHeKhongTron:
    """P1 review vòng 2 (21-11): 4 cột danh tính của `drift_samples.csv` từng đọc từ `self._stats`

    = lần VOS **gần nhất**, nên 18/364 dòng mâu thuẫn: `empty=1` mà `mask_area=59333`, và
    `empty=0` mà `mask_area=0`. Mỗi dòng CSV là MỘT frame ⇒ mọi cột phải của đúng frame đó.
    """

    def test_ghi_dung_identity_truyen_vao_khong_doc_stats(self, video_source, tmp_path):
        """Khoá ĐÚNG lỗi P1: `_log_drift_sample` phải dùng `identity` được truyền, KHÔNG đọc

        `self._stats` (= lần VOS gần nhất). Test này giết được mutant "trả lại đọc `_stats`" —
        test qua cả phiên ở dưới thì không, vì đảo thứ tự làm `_stats` tình cờ khớp.
        """
        out = tmp_path / "live_identity"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 10, "y": 10, "w": 40, "h": 40}), encoding="utf-8")
        sess = LiveTrackingSession(_EngineVatTo(), LiveTrackConfig(
            source=video_source, out_dir=out, vos_every=3, stop_after_frames=1))
        # `_stats` cố tình giữ số của một lần VOS KHÁC
        sess._stats.bbox_w, sess._stats.bbox_h = 999, 888
        sess._stats.mask_area, sess._stats.track_cos = 777, 0.111
        sess._log_drift_sample(frame_idx=5, seq=1, value=None,
                               identity=(60, 50, 1234, 0.9321))
        sess._drift_log.close()
        rows = list(csv.DictReader((out / DRIFT_CSV_NAME).open(encoding="utf-8")))
        assert (rows[-1]["bbox_w"], rows[-1]["bbox_h"]) == ("60", "50")
        assert rows[-1]["mask_area"] == "1234"
        assert rows[-1]["track_cos"] == "0.9321"

    def test_mask_area_va_empty_khong_mau_thuan(self, video_source, tmp_path):
        out = tmp_path / "live_xenke"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 10, "y": 10, "w": 40, "h": 40}), encoding="utf-8")
        sess = LiveTrackingSession(_EngineXenKeRong(), LiveTrackConfig(
            source=video_source, out_dir=out, vos_every=3, display_fps=60,
            stop_after_frames=60))
        sess.run()
        csv_path = out / DRIFT_CSV_NAME
        assert csv_path.is_file(), "đường có luồng phải ghi drift_samples.csv"
        rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
        assert rows, "CSV rỗng ⇒ không kiểm được gì"
        for r in rows:
            ma = r["mask_area"]
            if r["empty"] == "1":
                assert ma == "0", f"frame {r['frame_idx']}: empty=1 nhưng mask_area={ma}"
                assert r["track_cos"] == "", f"frame {r['frame_idx']}: mask rỗng mà vẫn có cos"
            elif r["empty"] == "0" and ma != "":
                assert int(ma) > 0, f"frame {r['frame_idx']}: empty=0 nhưng mask_area={ma}"
            # cỡ ô phải khớp ô của CÙNG dòng (không phải ô của lần VOS khác)
            if r["bbox_x1"] != "" and r["bbox_w"] != "":
                w = int(r["bbox_x2"]) - int(r["bbox_x1"])
                assert int(r["bbox_w"]) == w, f"frame {r['frame_idx']}: bbox_w={r['bbox_w']} nhưng ô rộng {w}"


class TestCongNhayCoNhoDuongWeb:
    """21-11: cổng nhảy CÓ NHỚ trên đường WEB (worker) — ẩn ô + xác nhận qua `confirm.json`.

    Vì sao: cùng ca đã đo trên CLI (bám sang cửa/tường be cùng tông, cổng báo đúng 1 lần rồi hệ vẽ
    mask sai 65 frame). `track_cos` không phân biệt được (0,752–0,989 nằm trong dải ca đúng) ⇒ hành
    động đúng là NGỪNG VẼ + hỏi người dùng, và phải làm được trên web chứ không chỉ CLI.
    """

    def _config(self, video_source, tmp_path):
        out = tmp_path / "live_nhay"
        out.mkdir(parents=True, exist_ok=True)
        (out / BBOX_NAME).write_text(json.dumps({"x": 10, "y": 10, "w": 40, "h": 40}),
                                     encoding="utf-8")
        return out, LiveTrackConfig(source=video_source, out_dir=out, vos_every=1,
                                    display_fps=60, stop_after_frames=12)

    @pytest.fixture
    def video_to(self, write_video, tmp_path):
        """Video 240×320 (KHÔNG dùng fixture 48×64: ngưỡng nhảy = 0,25 × đường chéo = 20 px, hộp
        nhảy trong khung 48 px không vượt nổi ngưỡng ⇒ test không kiểm được gì)."""
        frames = np.full((6, 240, 320, 3), 90, np.uint8)
        return str(write_video(tmp_path / "to.mp4", frames, fps=10))

    def test_o_nhay_thi_bam_nghi_doi_tuong_va_an_o(self, video_to, tmp_path):
        out, cfg = self._config(video_to, tmp_path)

        class EngineNhay(_EngineVatTo):
            def process(self, frame):
                r = super().process(frame)
                if self.processed > 4:            # nhảy sang góc kia (vô lý với chuyển động thật)
                    # Suy kích thước từ FRAME (fixture đổi cỡ ảnh): hộp cứng 240×180 từng rơi ra
                    # ngoài khung ⇒ mask rỗng ⇒ nhánh `mask_rong` che mất phép kiểm cổng nhảy.
                    h, w = frame.shape[:2]
                    box = (w - 60, h - 60, w - 10, h - 10)
                    m = np.zeros((h, w), bool)
                    m[box[1]:box[3], box[0]:box[2]] = True
                    return _Result(self.processed, box, m)
                return r

        sess = LiveTrackingSession(EngineNhay(), cfg)
        st = sess.run()
        # Frame CUỐI có thể là mask rỗng (video hết) ⇒ `bam` cuối = `no_evidence`; điều phải đúng là
        # cổng đã BẬT và ĐÃ có frame bị ẩn vì nghi (không phải "chưa từng nghi").
        assert st.nghi_doi_tuong is True, "cờ nghi phải được giữ sau khi bật"
        assert st.nghi_doi_tuong_n > 0, "phải có ít nhất 1 frame bị ẩn vì nghi"
        bam_da_ghi = [b for _, b in sess._bam_by_frame]
        assert "nghi_doi_tuong" in bam_da_ghi, f"bam đã ghi: {sorted(set(bam_da_ghi))}"
        payload = json.loads((out / "status.json").read_text(encoding="utf-8"))
        assert payload["nghi_doi_tuong"] is True and payload["nghi_doi_tuong_n"] > 0
        # ô ĐÃ BỊ ẨN khỏi ảnh: worker vẽ lại frame gốc, không có mask/ô
        assert (out / FRAME_NAME).is_file()

    def test_confirm_json_xoa_trang_thai_nghi(self, video_to, tmp_path):
        out, cfg = self._config(video_to, tmp_path)

        class EngineNhay(_EngineVatTo):
            def process(self, frame):
                r = super().process(frame)
                if self.processed > 4:
                    h, w = frame.shape[:2]
                    box = (w - 60, h - 60, w - 10, h - 10)
                    m = np.zeros((h, w), bool)
                    m[box[1]:box[3], box[0]:box[2]] = True
                    return _Result(self.processed, box, m)
                return r

        sess = LiveTrackingSession(EngineNhay(), cfg)
        # chạy tới khi nghi, rồi ghi `confirm.json` (như API làm) và cho worker xử lý
        st = sess.run()
        assert st.nghi_doi_tuong is True
        (out / CONFIRM_NAME).write_text('{"ts": 1}', encoding="utf-8")
        sess._check_confirm(out)
        assert sess._stats.nghi_doi_tuong is False
        assert sess._stats.bam != "nghi_doi_tuong"
        assert not (out / CONFIRM_NAME).exists(), "file lệnh phải được xoá để chỉ có hiệu lực 1 lần"

    def test_o_nhay_khong_ghi_de_last_good_bbox(self, video_to, tmp_path):
        """Khi mask nhảy đột ngột sang nền, gate chặn không nhận vị trí nhảy vào last_good_bbox."""
        out, cfg = self._config(video_to, tmp_path)

        class EngineNhay(_EngineVatTo):
            def process(self, frame):
                r = super().process(frame)
                if self.processed > 4:
                    h, w = frame.shape[:2]
                    box = (w - 60, h - 60, w - 10, h - 10)
                    m = np.zeros((h, w), bool)
                    m[box[1]:box[3], box[0]:box[2]] = True
                    return _Result(self.processed, box, m)
                return r

        sess = LiveTrackingSession(EngineNhay(), cfg)
        sess.run()
        h, w = 240, 320
        jumped_box = (w - 60, h - 60, w - 10, h - 10)
        assert sess._last_good_bbox is not None
        assert sess._last_good_bbox != jumped_box, "vị trí nhảy sang nền không được ghi đè vào last_good_bbox"


class TestTuDongChonMucTieu:
    """22-11: `--auto-detect` — phiên tự tìm vật bằng YOLO-World, không cần ai kéo chuột.

    Vì sao: đường "thiết bị camera" không có màn hình để chọn ô. Detector chạy 38–52 ms/lần trên
    máy này nên phải THROTTLE, và mọi thứ phải fail-open (thiếu weights ⇒ chờ như cũ, không chết).
    """

    def _sess(self, video_source, tmp_path, **cfg_kw):
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        out = tmp_path / "live_auto"
        out.mkdir(parents=True, exist_ok=True)
        cfg = LiveTrackConfig(source=video_source, out_dir=out, display_fps=100,
                              vos_every=1, stop_after_frames=4, **cfg_kw)
        return LiveTrackingSession(FakeEngine(), cfg), out

    def test_tat_mac_dinh_thi_khong_co_detector(self, video_source, tmp_path):
        sess, _ = self._sess(video_source, tmp_path)
        assert sess._detector is None
        assert sess._auto_selection(np.zeros((48, 64, 3), np.uint8)) is None

    def test_bat_thi_tao_detector_theo_mo_ta_van_ban(self, video_source, tmp_path):
        sess, _ = self._sess(video_source, tmp_path, auto_detect="remote control")
        assert sess._detector is not None
        assert sess._detector.classes == ("remote control",)

    def test_throttle_chi_hoi_detector_moi_n_frame(self, video_source, tmp_path):
        from src.open_vocab_detector import Detection

        sess, _ = self._sess(video_source, tmp_path, auto_detect="remote control",
                             auto_detect_every=3)
        goi = []

        class _Dem:
            last_ms = 40.0
            def best(self, frame):
                goi.append(1)
                return Detection(bbox=(10, 10, 60, 60), conf=0.9, label="remote control")

        sess._detector = _Dem()
        frame = np.zeros((48, 64, 3), np.uint8)
        for _ in range(6):
            sess._auto_selection(frame)
        assert len(goi) == 2, "6 frame / every=3 ⇒ đúng 2 lần hỏi detector"

    def test_o_qua_nho_bi_loai_va_o_hop_le_thanh_xywh(self, video_source, tmp_path):
        from src.open_vocab_detector import Detection

        sess, _ = self._sess(video_source, tmp_path, auto_detect="remote control",
                             auto_detect_every=1)
        frame = np.zeros((48, 64, 3), np.uint8)

        class _Nho:
            last_ms = 40.0
            def best(self, frame):
                return Detection(bbox=(10, 10, 20, 20), conf=0.9, label="remote control")

        sess._detector = _Nho()
        assert sess._auto_selection(frame) is None, "ô 10×10 < MIN_BOX 16 ⇒ dương tính giả"

        class _To:
            last_ms = 40.0
            def best(self, frame):
                return Detection(bbox=(10, 12, 50, 52), conf=0.8, label="remote control")

        sess._detector = _To()
        sel = sess._auto_selection(frame)
        assert sel is not None
        assert sel.bbox == (10, 12, 40, 40)      # xyxy -> xywh (x, y, w, h)
        assert sel.points is None                # KHÔNG có prompt tay nào

    def test_phien_tu_bam_duoc_khi_khong_ai_chon_o(self, video_source, tmp_path):
        """Không có bbox.json mà có `auto_detect` ⇒ phiên TỰ bám (không kẹt `waiting_selection`)."""
        from src.open_vocab_detector import Detection
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        out = tmp_path / "live_tu_dong"
        out.mkdir(parents=True, exist_ok=True)
        assert not (out / BBOX_NAME).exists(), "tiền đề: KHÔNG ai chọn ô"

        sess = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source=video_source, out_dir=out, display_fps=100, vos_every=1,
            stop_after_frames=6, auto_detect="remote control", auto_detect_every=1))

        class _Detector:
            last_ms = 40.0
            def best(self, frame):
                return Detection(bbox=(5, 5, 45, 45), conf=0.9, label="remote control")

        sess._detector = _Detector()
        stats = sess.run()

        # `stop_after_frames` làm phiên kết thúc ở `stopped`; điều phải đúng là nó ĐÃ bám được
        # (không kẹt `waiting_selection`) và ô dùng đúng box của detector.
        assert stats.frames > 0, "phiên phải phát được frame trong trạng thái bám"
        assert sess._chon_bbox == (5, 5, 40, 40)   # xyxy -> xywh, ghi vào manifest


class TestNghiDoiTuongVeONetDut:
    """Ticket #45 — "nghi đổi đối tượng" phải VẼ ô nét đứt, không ẩn sạch cả khung.

    Số đo dẫn tới: phiên `demoip_1123-144505` (re-ID tắt) — cổng bật ở f144 rồi không tự xoá
    (`reacquired_count=0`, `reselect_n=0`) ⇒ **50/194 frame = 25,8 %** phiên không có gì trên ảnh,
    trong khi vật vẫn rõ trong khung. Ẩn sạch không phải "an toàn"; nét đứt + nhãn "NGHI" mới đúng:
    người xem thấy hệ đang ở đâu và biết hệ KHÔNG khẳng định vùng đó là vật.
    """

    def _session(self, tmp_path):
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        out = tmp_path / "live45"
        _pre_select(out)
        return LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3))

    @staticmethod
    def _frame_va_mask():
        frame = np.zeros((120, 160, 3), np.uint8)
        mask = np.zeros((120, 160), bool)
        mask[30:80, 30:90] = True
        return frame, _Result(0, (30, 30, 90, 80), mask)

    def test_nghi_ve_o_net_dut_va_khong_to_mask(self, tmp_path):
        sess = self._session(tmp_path)
        sess._stats.bam = "nghi_doi_tuong"
        frame, res = self._frame_va_mask()
        img = sess._annotate(frame, res)

        # 1) CÓ nét đứt ĐỎ ở viền ô (03-12: vàng → đỏ; 11-12: bo góc + màu `hud_style.MAU_CANH_BAO`).
        #    So theo THỨ TỰ kênh (R > G) chứ không theo giá trị tuyệt đối: `cv2.LINE_AA` làm nét 2 px
        #    trộn ~50 % với nền nên R chỉ ~120, không phải 232 (ngưỡng tuyệt đối sẽ báo nhầm).
        vien = img[30:33, 36:84]
        do = (vien[:, :, 2].astype(int) - vien[:, :, 1].astype(int)) > 40
        assert do.any(), "không thấy ô nét đứt đỏ ở viền trên khi bam=nghi_doi_tuong"
        # 2) KHÔNG tô mask BÊN TRONG ô (mask màu cam (0,140,255) sẽ làm G≈90..160)
        trong = img[40:70, 40:80]
        assert trong.sum() == 0, "trong ô phải là nền (không tô mask) khi đang nghi"

    def test_het_nghi_thi_ve_o_dac_lai(self, tmp_path):
        sess = self._session(tmp_path)
        sess._stats.bam = None
        frame, res = self._frame_va_mask()
        img = sess._annotate(frame, res)
        # 11-12: ô ĐANG BÁM màu XANH (`hud_style.MAU_BOX`) — đỏ chỉ còn nghĩa "có chuyện".
        #    Cùng lý do trên: so THỨ TỰ kênh (G > B), không dùng ngưỡng tuyệt đối.
        canh = img[30:33, 36:84]
        xanh = (canh[:, :, 1].astype(int) - canh[:, :, 2].astype(int)) > 30
        assert xanh.any(), "khi không nghi phải là ô xanh (đang bám)"

    def test_mac_dinh_KHONG_ve_duong_tim(self, tmp_path):
        """03-12: đường quỹ đạo trên ĐƯỜNG WEB cũng mặc định TẮT.

        Vì sao cần test riêng: trước 03-12 `_annotate` vẽ cứng `cv2.line(..., (255,0,255))` — **không
        có cờ nào** đọc được. Sửa mặc định ở `Visualizer` mà quên chỗ này thì HUD web vẫn còn đường
        tím, và đó đúng là đường đi vào buổi demo (web là đường chính).
        """
        sess = self._session(tmp_path)
        sess._trail.append((10, 10))
        sess._trail.append((40, 40))
        assert sess._cfg.show_trajectory is False
        frame, res = self._frame_va_mask()
        img = sess._annotate(frame, res)
        tim = (np.abs(img.astype(int) - np.array([255, 0, 255])).sum(axis=2) < 30)
        assert not tim.any(), "vẫn vẽ đường tím mặc định trên đường web"

    def test_worker_command_co_duong_bat_lai_quy_dao(self, tmp_path):
        """Review 03-12 P3-2: mặc định TẮT thì đúng, nhưng phiên spawn từ WEB phải có đường bật lại.

        Trước lượt sửa này `build_live_worker_command` không có tham số nào cho quỹ đạo ⇒
        `--show-trajectory` tồn tại trong `tools/live_worker.py` mà **không ai gọi tới được**.
        """
        from src.worker import build_live_worker_command

        mac_dinh = " ".join(build_live_worker_command("0", tmp_path, repo_root=tmp_path))
        bat = " ".join(build_live_worker_command("0", tmp_path, show_trajectory=True,
                                                repo_root=tmp_path))
        assert "--show-trajectory" not in mac_dinh, "mặc định không được bật quỹ đạo"
        assert "--show-trajectory" in bat, "không có đường bật lại quỹ đạo từ lệnh spawn worker"

    def test_bat_co_cung_KHONG_ve_duong_tim_tren_web(self, tmp_path):
        """03-12 (lượt 2): cờ `show_trajectory=True` là NO-OP — đã bỏ hẳn nhánh vẽ trên đường web.

        Bản trước là "đối chứng dương" cho cờ; khi bỏ hẳn đường vẽ thì nó phải đổi chiều, nếu không
        test sẽ đỏ vĩnh viễn và người sau sẽ "sửa" bằng cách thêm lại nhánh vẽ.
        """
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        out = tmp_path / "live46"
        _pre_select(out)
        sess = LiveTrackingSession(FakeEngine(), LiveTrackConfig(
            source="x.mp4", out_dir=out, display_fps=100, vos_every=3, show_trajectory=True))
        sess._trail.append((10, 10))
        sess._trail.append((40, 40))
        frame, res = self._frame_va_mask()
        img = sess._annotate(frame, res)
        tim = (np.abs(img.astype(int) - np.array([255, 0, 255])).sum(axis=2) < 30)
        assert not tim.any(), "cờ True vẫn vẽ đường tím ⇒ chưa bỏ hẳn trên đường web"

    def test_khong_bang_chung_van_an_sach(self, tmp_path):
        """`no_evidence` (ô do LK suy diễn, không có bằng chứng model) vẫn ẩn — KHÔNG đổi luật 21-11."""
        sess = self._session(tmp_path)
        sess._stats.bam = "no_evidence"
        frame, res = self._frame_va_mask()
        img = sess._annotate(frame, res)
        # chỉ còn HUD (chữ đỏ ở góc trên-trái); vùng ô phải nguyên nền
        assert img[40:70, 40:80].sum() == 0


class TestChuaXacMinhDuongWeb:
    """24-11: trạng thái thứ ba của cổng nghi trên ĐƯỜNG WEB — phải giống CLI.

    Nếu web vẫn ẩn sạch thì hai đường demo nói hai chuyện (bài học review 21-11): phiên
    `demoip_1124-125109` hệ **tự bám lại đúng vật** mà vẫn ẩn ⇒ 44,3 % phiên trắng.
    """

    @staticmethod
    def _session():
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        return LiveTrackingSession(_Noop(), LiveTrackConfig(source="x", out_dir="/tmp/khong-dung",
                                                            vos_every=2))

    @staticmethod
    def _mask():
        m = np.zeros((48, 64), bool)
        m[10:30, 10:30] = True
        return m

    def _day_sang_chua_xac_minh(self, s):
        from src.identity_guard import TRANG_THAI_CHUA_XAC_MINH

        s._watch._trang_thai = TRANG_THAI_CHUA_XAC_MINH

    def test_bam_van_la_tracking_nhung_co_co_chua_xac_minh(self):
        s = self._session()
        s._lk_ok_frame = True
        self._day_sang_chua_xac_minh(s)
        s._cap_nhat_bang_chung(False)
        assert s._stats.bam == "tracking", "chưa xác minh thì VẪN vẽ (khác `nghi_doi_tuong`)"
        assert s._stats.chua_xac_minh is True
        assert s._stats.nghi_doi_tuong is False

    def test_nghi_van_an_va_xoa_co_chua_xac_minh(self):
        from src.identity_guard import TRANG_THAI_NGHI

        s = self._session()
        s._lk_ok_frame = True
        s._stats.chua_xac_minh = True
        s._watch._trang_thai = TRANG_THAI_NGHI
        s._cap_nhat_bang_chung(False)
        assert s._stats.bam == "nghi_doi_tuong"
        assert s._stats.chua_xac_minh is False, "đang ẩn thì không được nói 'chưa xác minh'"

    def test_annotate_chua_xac_minh_khong_to_mask(self):
        from src.live_tracking import _FrameResult

        s = self._session()
        frame = np.zeros((200, 320, 3), np.uint8)
        mask = np.zeros((200, 320), bool)
        mask[100:160, 100:160] = True
        res = _FrameResult(1, (100, 100, 160, 160), mask, 1.0)
        s._stats.bam = "tracking"
        s._stats.chua_xac_minh = True
        img = s._annotate(frame, res)
        # vùng GIỮA mask, tránh dòng HUD ở y≈28 và nhãn "CHUA XAC MINH" trên đỉnh ô
        giua = img[120:145, 120:145]
        assert not giua.any(), "mask bị TÔ như đã kiểm — phải chỉ vẽ viền"
        vien = img[100:102, 105:155]
        assert vien.any(), "không vẽ gì ⇒ người xem không biết hệ đang bám ở đâu"

    def test_annotate_da_xac_minh_thi_to_mask(self):
        """Đối chứng: `chua_xac_minh = False` ⇒ tô như cũ (nếu không, test trên vô nghĩa)."""
        from src.live_tracking import _FrameResult

        s = self._session()
        frame = np.zeros((200, 320, 3), np.uint8)
        mask = np.zeros((200, 320), bool)
        mask[100:160, 100:160] = True
        res = _FrameResult(1, (100, 100, 160, 160), mask, 1.0)
        s._stats.bam = "tracking"
        s._stats.chua_xac_minh = False
        img = s._annotate(frame, res)
        assert img[120:145, 120:145].any(), "mask tin cậy phải được tô"


class TestChuaXacMinhKhongKet:
    """24-11 (review độc lập P2/P3) — 3 lỗi của trạng thái mới trên đường WEB.

    (a) `chua_xac_minh` KHÔNG bị xoá khi mất bằng chứng ⇒ `status.json` nói "chưa xác minh" cho
        frame KHÔNG VẼ GÌ và `chua_xac_minh_n` bị thổi;
    (b) `_check_confirm` (nút "Vẫn đúng") chỉ xoá `nghi_doi_tuong_n`, không xoá `chua_xac_minh*`;
    (c) quỹ đạo (`_trail`) không được nối qua cú nhảy.
    """

    @staticmethod
    def _session(out_dir):
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        return LiveTrackingSession(_Noop(), LiveTrackConfig(source="x", out_dir=str(out_dir),
                                                            vos_every=2))

    def test_mat_bang_chung_thi_tat_co_chua_xac_minh(self, tmp_path):
        s = self._session(tmp_path)
        s._stats.chua_xac_minh = True
        s._stats.bam = "tracking"
        s._lk_ok_frame = True
        s._cap_nhat_bang_chung(True, raw_lost=True)     # frame trượt đầu
        s._cap_nhat_bang_chung(True, raw_lost=True)     # đủ 2 frame ⇒ no_evidence
        assert s._stats.bam == "no_evidence"
        assert s._stats.chua_xac_minh is False, "'chưa xác minh' nghĩa là VẪN VẼ"
        # REVIEW vòng 2 (P3): assert `_n` trên một hàm KHÔNG tăng `_n` là vô nghĩa. Bộ đếm tăng ở
        # `_update_stats_locked` ⇒ phải đi qua đúng đường đó mới chứng minh được.
        truoc = s._stats.chua_xac_minh_n
        from src.live_tracking import _FrameResult

        s._update_stats_locked(_FrameResult(1, (0, 0, 0, 0), None, 1.0, raw_lost=True))
        assert s._stats.chua_xac_minh_n == truoc, "frame KHÔNG vẽ không được đếm là 'chưa xác minh'"

    def test_nut_van_dung_xoa_ca_hai_trang_thai(self, tmp_path):
        import json

        from src.live_tracking import CONFIRM_NAME

        s = self._session(tmp_path)
        s._stats.nghi_doi_tuong = True
        s._stats.nghi_doi_tuong_n = 12
        s._stats.chua_xac_minh = True
        s._stats.chua_xac_minh_n = 83
        s._watch._trang_thai = "chua_xac_minh"
        s._trail.append((10, 10))
        (tmp_path / CONFIRM_NAME).write_text(json.dumps({"x": 1}), encoding="utf-8")
        s._check_confirm(tmp_path)
        assert (s._stats.chua_xac_minh, s._stats.chua_xac_minh_n) == (False, 0)
        assert (s._stats.nghi_doi_tuong, s._stats.nghi_doi_tuong_n) == (False, 0)
        assert s._watch.nghi is False and s._watch.chua_xac_minh is False
        assert list(s._trail) == [], "quỹ đạo không được nối qua cú nhảy sau khi xác nhận"

    def test_dang_nghi_thi_quy_dao_bi_xoa(self, tmp_path):
        s = self._session(tmp_path)
        s._trail.append((1, 1))
        s._watch._trang_thai = "nghi"
        s._lk_ok_frame = True
        s._cap_nhat_bang_chung(False)
        assert s._stats.bam == "nghi_doi_tuong"
        assert list(s._trail) == []

    def test_bo_dem_tang_khi_that_su_chua_xac_minh(self, tmp_path):
        """ĐỐI CHỨNG DƯƠNG (review vòng 3, P3): assert "không tăng" một mình không chứng minh bộ đếm
        còn sống — xoá hẳn nhánh `elif self._stats.chua_xac_minh: ... += 1` thì mọi test cũ vẫn xanh
        trong khi web/status báo 0 mãi."""
        from src.live_tracking import _FrameResult

        s = self._session(tmp_path)
        mask = np.zeros((48, 64), bool)
        mask[10:30, 10:30] = True
        s._watch._trang_thai = "chua_xac_minh"
        s._stats.bam = "tracking"
        s._stats.chua_xac_minh = True
        assert s._stats.chua_xac_minh_n == 0
        s._update_stats_locked(_FrameResult(1, (10, 10, 30, 30), mask, 1.0))
        assert s._stats.chua_xac_minh_n == 1, "bộ đếm 'chưa xác minh' chết im lặng"


class TestCongNghiAnMotBuocVOSKhongPhaiMoiFramePhat:
    """24-11 (review độc lập P1): cổng nghi trên đường web ăn MỖI frame PHÁT.

    `vos_every>1` ⇒ cùng một kết quả VOS được phát ~`display_fps/vos_fps` lần (AGENTS §6: 29,8 FPS
    hiển thị / 8,5 VOS mỗi giây ≈ 3,5). Đếm theo frame phát làm `lost_reset_streak=3` co còn ~1 bước VOS
    (một VOS rỗng là reset ⇒ mất ca nhấp nháy) và `reacq_grace_steps=2` hết hạn TRƯỚC bước VOS kế ⇒
    đúng cú "mẩu rác 559 px → vật 24 100 px" của phiên `demoip_1124-193026` vẫn bị chấm và vẫn báo.
    """

    def _session(self, vos_every=3):
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        class _WorkerStub:
            def submit(self, seq, frame, gray): ...

        class _InterpStub:
            """LK "ok" dịch 0 px ⇒ `_result_threaded` đi nhánh dựng result từ mask VOS."""

            last_dx = last_dy = None
            last_ly_do = "ok"
            last_ly_do_khop = None
            last_scale = 1.0
            last_angle_deg = 0.0
            last_n_diem = 8
            last_khop_similarity = False
            last_matrix = None

            def reset(self, gray, bbox):
                self._bbox = tuple(bbox)

            def update(self, gray):
                return self._bbox, True

        session = LiveTrackingSession(_Noop(), LiveTrackConfig(
            source="x", out_dir="/tmp/khong-dung", vos_every=vos_every))
        session._worker = _WorkerStub()
        session._interp = _InterpStub()
        return session

    def _dat_ket_qua_vos(self, session, seq, bbox, co_mask=True):
        import time

        import numpy as np

        frame = np.zeros((48, 64, 3), np.uint8)
        mask = np.zeros((48, 64), bool)
        if co_mask:
            mask[bbox[1]:bbox[3], bbox[0]:bbox[2]] = True
        base = type("R", (), {"frame_idx": seq, "mask": mask, "bbox": bbox, "score": 1.0,
                              "elapsed_ms": 40.0, "raw_lost": not co_mask})()
        session._vos_state = (seq, base, session._gray(frame), time.perf_counter(),
                              40.0, 1.0, 0.0, 0.0)
        return base

    def test_co_buoc_vos_moi_chi_bat_o_lan_dau(self):
        session = self._session(vos_every=3)
        self._dat_ket_qua_vos(session, 1, (10, 10, 30, 30))
        session._result_threaded(np.zeros((48, 64, 3), np.uint8))
        assert session._buoc_vos_moi is True, "kết quả VOS seq=1 là bước mới ở lần phát đầu"
        for _ in range(2):          # 2 frame phát lặp lại CÙNG kết quả VOS seq=1
            session._result_threaded(np.zeros((48, 64, 3), np.uint8))
            assert session._buoc_vos_moi is False, "cùng seq ⇒ KHÔNG phải bước VOS mới"
        self._dat_ket_qua_vos(session, 2, (12, 12, 32, 32))
        session._result_threaded(np.zeros((48, 64, 3), np.uint8))
        assert session._buoc_vos_moi is True, "seq đổi ⇒ bước VOS mới"

    def _ket_qua(self, mask_rong=True, bbox=(0, 0, 0, 0)):
        """Kết quả VOS ĐÚNG như `tracker_engine` sinh ra: mask rỗng ⇒ bbox `(0,0,0,0)`.

        Review vòng 2 (P2): test cũ dùng `bbox=(10,10,30,30)` với mask RỖNG — trạng thái engine
        KHÔNG BAO GIỜ sinh ra — nên nó xanh dù đường web bỏ qua VOS rỗng thật.
        """
        import numpy as np

        mask = np.zeros((48, 64), bool)
        if not mask_rong:
            mask[bbox[1]:bbox[3], bbox[0]:bbox[2]] = True

        class _R:
            frame_idx = 1
            score = 1.0
            elapsed_ms = 40.0
            raw_lost = mask_rong

        _R.mask = mask
        _R.bbox = bbox
        return _R()

    def test_khong_phai_buoc_moi_thi_cong_khong_doi(self):
        """Đáy nối: `_update_stats_locked` KHÔNG được đẩy frame lặp vào cổng."""
        session = self._session(vos_every=3)
        session._watch.update((10, 10, 30, 30), (10, 10, 30, 30), (48, 64))
        truoc = (session._watch._lost, session._watch._grace, session._watch.trang_thai)
        rong = self._ket_qua(mask_rong=True)

        session._buoc_vos_moi = False
        for _ in range(5):
            with session._stats_lock:
                session._update_stats_locked(rong)
        assert (session._watch._lost, session._watch._grace, session._watch.trang_thai) == truoc, \
            "5 frame phát lặp cùng kết quả VOS không được đếm thành 5 bước vắng (sẽ reset oan)"

        session._buoc_vos_moi = True
        with session._stats_lock:
            session._update_stats_locked(rong)
        assert session._watch._lost == 1, "một BƯỚC VOS rỗng = đúng 1 bước vắng"

    def test_VOS_rong_THAT_phai_lam_tang_lost_va_reset_moc(self):
        """P1 vòng 2: mask rỗng ⇒ engine trả bbox `(0,0,0,0)` ⇒ `_bbox_hop_le` loại ⇒ `obs_bbox=None`.

        Bản trước bọc `if obs_bbox is not None` nên trên đường web cổng **không bao giờ thấy VOS rỗng**
        ⇒ `_lost` không tăng ⇒ đúng ca "vật rời khung rồi vào lại" vẫn bị báo nghi trên web.
        """
        session = self._session(vos_every=3)
        session._watch.update((10, 10, 30, 30), (10, 10, 30, 30), (48, 64))
        rong = self._ket_qua(mask_rong=True)
        for _ in range(3):                      # 3 BƯỚC VOS rỗng (mỗi bước 1 lần đẩy cổng)
            session._buoc_vos_moi = True
            with session._stats_lock:
                session._update_stats_locked(rong)
            session._buoc_vos_moi = False
            for _lap in range(2):               # 2 frame phát lặp lại của chính bước đó
                with session._stats_lock:
                    session._update_stats_locked(rong)
        assert session._watch._lost == 3, "3 bước VOS rỗng ⇒ `_lost` = 3 (không phải 1, không phải 9)"
        assert session._last_good_bbox == (0, 0, 0, 0), \
            "mất dấu ⇒ xoá mốc (CLI làm ở `smooth_display`); không xoá thì vật hiện lại ở chỗ khác " \
            "sẽ bị so với ô của NHIỀU GIÂY TRƯỚC"

        # Vật hiện lại ở chỗ KHÁC HẲN: đây là phiên bám mới ⇒ KHÔNG báo nghi, KHÔNG chưa-xác-minh
        vat = self._ket_qua(mask_rong=False, bbox=(40, 30, 60, 46))
        session._buoc_vos_moi = True
        with session._stats_lock:
            session._update_stats_locked(vat)
        session._buoc_vos_moi = True
        with session._stats_lock:
            session._update_stats_locked(self._ket_qua(mask_rong=False, bbox=(40, 30, 60, 46)))
        assert session._watch.nghi is False and session._watch.chua_xac_minh is False, \
            "vật rời khung rồi vào lại KHÔNG phải đổi đối tượng (ca demoip_1124-193026)"


class TestCongNghiKhiMaskNone:
    """24-11 (vòng 3, tự kiểm) — **NHÁNH PHÒNG THỦ**, không phải ca web thật.

    Engine SAM 2 **không** sinh `result.mask = None` (`_mask_to_bbox` luôn trả mảng, kể cả rỗng); chỉ có
    sentinel `_interp_base_result` trước `start()` mang `mask=None`. Test này khoá nhánh phòng thủ đó
    (nếu `mask` là None thì KHÔNG được bỏ qua bước, phải coi là mất dấu).

    Bản trước bỏ qua cả bước (`elif obs_bbox is not None: _last_good_bbox = obs_bbox`) ⇒ `_lost` không
    tăng ⇒ ca "model trả None rồi vật hiện lại chỗ khác" vẫn bị báo nghi. Nay lấy khung của bước VOS
    gần nhất (`_watch_shape`) nên cổng vẫn ăn bước đó với `co_mask=False`.
    """

    def test_mask_none_van_la_mot_buoc_vang(self):
        import numpy as np

        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        session = LiveTrackingSession(_Noop(), LiveTrackConfig(
            source="x", out_dir="/tmp/khong-dung", vos_every=3))
        session._ghi_khung_cho_cong(np.zeros((48, 64, 3), np.uint8))
        session._watch.update((10, 10, 30, 30), (10, 10, 30, 30), (48, 64))

        class _R:
            frame_idx, mask, bbox, score, elapsed_ms, raw_lost = 1, None, (0, 0, 0, 0), 1.0, 40.0, True

        session._buoc_vos_moi = True
        with session._stats_lock:
            session._update_stats_locked(_R())
        assert session._watch._lost == 1, "mask None = mất dấu ⇒ phải là MỘT bước vắng"

        # và mốc phải bị xoá để vật hiện lại chỗ khác không bị so với ô cũ
        assert session._last_good_bbox == (0, 0, 0, 0)


class TestStartKhongBiDemHaiLan:
    """24-11 (review vòng 3, P3): kết quả `engine.start()` mang seq=0 và là CÙNG frame video với frame

    đang phát. Nếu `_watch_seq` còn `None` thì `_result_threaded` coi seq 0 là "bước VOS mới" ⇒ cùng
    một frame bị đếm 2 lần vào `_lost` ⇒ `lost_reset_streak=3` reset sớm một bước.
    """

    def test_start_danh_dau_seq_0(self):
        import numpy as np

        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        session = LiveTrackingSession(_Noop(), LiveTrackConfig(
            source="x", out_dir="/tmp/khong-dung", vos_every=3))
        assert session._watch_seq is None
        frame = np.zeros((48, 64, 3), np.uint8)
        try:
            session._start_worker(frame, session._gray(frame))
        finally:
            session._worker.stop() if hasattr(session._worker, "stop") else None
        assert session._watch_seq == 0, \
            "phải đánh dấu đã ăn seq 0 ngay trong `_start_worker`, nếu không frame start bị đếm 2 lần"

    def test_chon_lai_giua_phien_khong_bo_sot_buoc_that(self):
        """`start()` lần HAI (chọn lại giữa phiên) cũng đặt `_watch_seq = 0`, còn `self._seq` KHÔNG reset.

        Nếu `_watch_seq` bị đặt sai (về `None`, hoặc về giá trị `self._seq` sắp dùng) thì bước VOS THẬT
        kế tiếp có thể bị bỏ qua ⇒ `_lost` không tăng. Test: gọi `_start_worker` lần hai, rồi cho một
        kết quả VOS thật (seq mới do worker sinh) ⇒ phải được tính là bước mới.
        """
        import numpy as np

        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        session = LiveTrackingSession(_Noop(), LiveTrackConfig(
            source="x", out_dir="/tmp/khong-dung", vos_every=3))
        frame = np.zeros((48, 64, 3), np.uint8)
        for _lan in range(2):
            session._start_worker(frame, session._gray(frame))
            if hasattr(session._worker, "stop"):
                session._worker.stop()
            assert session._watch_seq == 0, "lần start nào cũng phải tiêu thụ sentinel seq 0"
        # `self._seq` phải đã tăng lên > 0 ⇒ kết quả VOS thật kế tiếp mang seq mới, không phải 0
        assert session._seq >= 1
        base = type("R", (), {"frame_idx": 9, "mask": np.zeros((48, 64), bool),
                              "bbox": (0, 0, 0, 0), "score": 1.0, "elapsed_ms": 40.0,
                              "raw_lost": True})()
        session._vos_state = (session._seq, base, session._gray(frame), 0.0, 40.0, 1.0, 0.0, 0.0)
        session._result_threaded(frame)
        assert session._buoc_vos_moi is True, "bước VOS thật sau chọn lại KHÔNG được bỏ qua"


class TestHudWebKhongTranKhung:
    """11-12 (review độc lập P2-3): thanh thông số + chip của ĐƯỜNG WEB phải vừa khung.

    Vì sao cần khoá: `_ve_thanh_stats` tính `tong = sum(rong_chu) + ...` rồi vẽ panel, KHÔNG cắt;
    `_chip_trang_thai` kẹp bề rộng PANEL bằng `min(..., w-16)` nhưng vẫn `putText` nguyên chuỗi ⇒
    chữ tràn ra ngoài panel và bị OpenCV **cắt im lặng**. Đo trước khi sửa: thanh 4 ô cần **367 px**
    (tràn 55 px ở khung 320, 215 px ở 160), chip "KHONG PHAI VAT - VUNG BAM TRUNG KHUON MAT" cần
    **374 px**. Đường CLI đã có luật "chỉ vẽ ô VỪA" từ 11-12 sáng (`_ve_thanh_tren`) — đây là bản
    tương đương cho cv2, và nếu mất thì hai đường demo lại lệch năng lực.
    """

    O_DAY_DU = [("LIVE", "29.8"), ("VOS", "7.9/s"), ("Model", "108 ms"), ("LK", "12.0 ms")]
    CHIP_DAI = "KHONG PHAI VAT - VUNG BAM TRUNG KHUON MAT"

    @staticmethod
    def _mep_phai_co_noi_dung(img, nen=90, nguong=8) -> int:
        """Cột PHẢI NHẤT có pixel khác nền — dùng để biết nội dung có chạm mép khung không."""
        khac = np.abs(img.astype(int) - nen).max(axis=2) > nguong
        cot = np.where(khac.any(axis=0))[0]
        return int(cot.max()) if len(cot) else -1

    @pytest.mark.parametrize("w,h", [(640, 480), (320, 240), (160, 120), (120, 160)])
    def test_thanh_va_chip_khong_cham_mep_phai(self, w, h):
        from src.live_tracking import LiveTrackingSession as L

        img = np.full((h, w, 3), 90, np.uint8)
        L._ve_thanh_stats(img, self.O_DAY_DU)
        L._chip_trang_thai(img, self.CHIP_DAI, (58, 58, 232))
        mep = self._mep_phai_co_noi_dung(img)
        assert 0 <= mep < w - 1, (
            f"khung {w}×{h}: nội dung HUD chạm cột {mep} (mép phải = {w - 1}) ⇒ tràn/cắt cụt")

    def test_khung_hep_bo_bot_o_chu_khong_bop_panel(self):
        """Khung hẹp: panel phải RỘNG ĐÚNG nội dung còn lại (không để panel dài hơn chữ)."""
        from src.live_tracking import LiveTrackingSession as L

        img = np.full((240, 200, 3), 90, np.uint8)
        L._ve_thanh_stats(img, self.O_DAY_DU)
        khac = np.abs(img.astype(int) - 90).max(axis=2) > 8
        cot = np.where(khac.any(axis=0))[0]
        assert cot.max() <= 200 - 8, "panel phải chừa lề phải ≥ 8 px"
        assert cot.max() > 40, "panel rỗng — bỏ hết ô là mất thông số"

    def test_chip_thu_co_chu_truoc_khi_cat_tu(self):
        """Chip dài phải THU cỡ chữ (còn đọc được) trước khi cắt theo TỪ + '...'.

        Vì sao không chỉ kiểm "không tràn": bản đầu bỏ hẳn vòng thu cỡ chữ mà test vẫn XANH — vì
        cắt-thoe-TỪ cũng làm chip vừa khung (diễn tập đột biến M6 sống sót). Muốn khoá đúng hành
        vi phải kiểm NỘI DUNG ĐÃ VẼ: ở khung 320 px câu dài nhất phải còn NGUYÊN (thu cỡ chữ đủ),
        chỉ ở khung rất hẹp mới được cắt thành "...".
        """
        import src.live_tracking as lt
        from src.live_tracking import LiveTrackingSession as L

        def _ve(w):
            da_ve = []
            goc = lt.cv2.putText
            lt.cv2.putText = lambda img, t, *a, **k: (da_ve.append(t), goc(img, t, *a, **k))[1]
            try:
                L._chip_trang_thai(np.full((240, w, 3), 90, np.uint8), self.CHIP_DAI, (58, 58, 232))
            finally:
                lt.cv2.putText = goc
            return da_ve

        assert _ve(640) == [self.CHIP_DAI], "khung rộng phải vẽ NGUYÊN câu"
        assert _ve(320) == [self.CHIP_DAI], (
            "khung 320 px phải còn NGUYÊN câu nhờ THU CỠ CHỮ (bỏ thu cỡ ⇒ cắt thành '...')")
        hep = _ve(200)
        assert hep and hep[0].endswith("..."), f"khung 200 px mới phải cắt theo từ, đang là {hep}"
        assert hep[0].startswith("KHONG PHAI VAT"), f"cắt xong vẫn phải đọc được: {hep}"

    def test_chip_rong_hon_panel_khong_xay_ra(self):
        """Bất biến: bề rộng chip ≤ khung, ở MỌI cỡ khung chẵn 40..640."""
        from src.live_tracking import LiveTrackingSession as L

        for w in range(40, 641, 40):
            img = np.full((120, w, 3), 90, np.uint8)
            L._chip_trang_thai(img, self.CHIP_DAI, (58, 58, 232))
            mep = self._mep_phai_co_noi_dung(img)
            # `-1` = KHÔNG vẽ gì (khung quá nhỏ để đọc ⇒ bỏ chip, xem `toi_da < 24`)
            assert mep == -1 or mep < w - 1, f"khung {w}: chip chạm cột {mep}"


class TestNhanChuaXacMinhKhongDeLenThanh:
    """11-12 (review độc lập P1-1): nhãn "CHUA XAC MINH" trên ô KHÔNG được đè lên thanh thông số.

    Thanh thông số đường web được thêm cùng đợt 11-12 (`_ve_thanh_stats`): panel chiếm
    `y ∈ [le//2, le//2 + cao]` = **[4, 32]** và chữ của nó có baseline **23**. Nhãn trên ô cũ dùng
    `(x1, max(18, y1 - 6))` ⇒ với `y1 ≤ 24` baseline ra **18**, nằm GIỮA chữ thanh. Đo trước khi
    sửa: `y1=18/20/24` đều cho baseline 18.

    Luật giống CLI từ 25-11 (`visualizer.co_cho_nhan`): không có chỗ thì BỎ nhãn — không mất thông
    tin vì chip ở ĐÁY vẫn nói "CHUA XAC MINH - bam XAC NHAN…".
    """

    @staticmethod
    def _session():
        from src.live_tracking import LiveTrackConfig, LiveTrackingSession

        class _Noop:
            def start(self, frame, bbox): ...
            def process(self, frame): ...

        return LiveTrackingSession(_Noop(), LiveTrackConfig(source="x", out_dir="/tmp/khong-dung",
                                                            vos_every=2))

    @staticmethod
    def _mask():
        m = np.zeros((240, 320), bool)
        m[80:200, 60:260] = True
        return m

    def _nhan_tren_o(self, y1):
        """Trả các baseline của nhãn NGẮN "CHUA XAC MINH" (khác chip dài ở đáy)."""
        import src.live_tracking as lt
        from src.live_tracking import _FrameResult

        s = self._session()
        st = s._stats
        st.bam, st.measured_fps, st.vos_fps, st.vos_ms = "tracking", 29.8, 7.9, 108.0
        st.lk_ms, st.lost_streak, st.chua_xac_minh = 12.0, 0, True
        st.nghi_doi_tuong, st.bam_ly_do = False, None
        s._bam_khong_bang_chung = 0
        goi = []
        goc = lt.cv2.putText
        lt.cv2.putText = lambda img, t, org, *a, **k: (
            goi.append((t, org)), goc(img, t, org, *a, **k))[1]
        try:
            s._annotate(np.full((240, 320, 3), 90, np.uint8),
                        _FrameResult(1, (60, y1, 260, 200), self._mask(), 100.0))
        finally:
            lt.cv2.putText = goc
        return [org for t, org in goi if t == "CHUA XAC MINH"]

    def test_o_sat_thanh_thi_KHONG_dan_nhan(self):
        from src.live_tracking import LiveTrackingSession as L

        day_thanh = L._day_thanh_stats()
        for y1 in (18, 20, 24, 30):
            assert self._nhan_tren_o(y1) == [], (
                f"y1={y1}: có nhãn trên ô trong khi đáy thanh là {day_thanh} ⇒ đè chữ thanh")

    def test_o_du_cho_thi_VAN_dan_nhan(self):
        """Đối chứng DƯƠNG — nếu không có test này thì xoá hẳn tính năng vẫn xanh."""
        assert self._nhan_tren_o(90), "y1=90 phải dán nhãn (đủ chỗ dưới thanh)"

    def test_day_thanh_khop_voi_panel_thuc_ve(self):
        """`_day_thanh_stats` phải đúng là đáy panel THẬT, không phải hằng số chép tay."""
        import numpy as np

        from src.live_tracking import LiveTrackingSession as L

        img = np.full((240, 320, 3), 90, np.uint8)
        L._ve_thanh_stats(img, [("LIVE", "29.8"), ("VOS", "7.9/s")])
        khac = np.abs(img.astype(int) - 90).max(axis=2) > 8
        hang = np.where(khac[:60].any(axis=1))[0]
        assert hang.max() == L._day_thanh_stats() - 1, (
            f"panel vẽ tới hàng {hang.max()} nhưng `_day_thanh_stats` = {L._day_thanh_stats()}")

    def test_chua_xac_minh_bao_bang_CHAM_DO_khong_chip(self):
        """12-12: bỏ nhãn trên ô VÀ bỏ luôn chip đáy (yêu cầu người dùng: *"bỏ các banner"*).

        Bất biến cũ ("bỏ nhãn trên ô không được làm mất thông tin") vẫn giữ, nhưng tín hiệu nay là
        CHẤM ĐỎ góc trên-trái thay vì câu chữ. Đổi TÍN HIỆU, không đổi BẤT BIẾN.
        """
        import src.live_tracking as lt
        from src.live_tracking import _FrameResult

        s = self._session()
        st = s._stats
        st.bam, st.measured_fps, st.vos_fps, st.vos_ms = "tracking", 29.8, 7.9, 108.0
        st.lk_ms, st.lost_streak, st.chua_xac_minh = 12.0, 0, True
        st.nghi_doi_tuong, st.bam_ly_do = False, None
        s._bam_khong_bang_chung = 0
        goi = []
        goc = lt.cv2.putText
        lt.cv2.putText = lambda img, t, org, *a, **k: (goi.append(t), goc(img, t, org, *a, **k))[1]
        try:
            s._annotate(np.full((240, 320, 3), 90, np.uint8),
                        _FrameResult(1, (60, 18, 260, 200), self._mask(), 100.0))
        finally:
            lt.cv2.putText = goc
        # 12-12: không còn chữ nào. Dấu hiệu của "chưa xác minh" là Ô NÉT ĐỨT HỔ PHÁCH (không chấm
        # — chấm dành riêng cho mất dấu).
        assert not any("CHUA XAC MINH" in t for t in goi), f"vẫn còn chip chữ: {goi}"
        img = np.full((240, 320, 3), 90, np.uint8)
        # mask phải CÙNG CỠ frame: `_annotate` bỏ qua mask lệch cỡ (luật 24-11) ⇒ chấm sẽ không
        # vẽ vì nhánh `chua_xac_minh` cần `mask.any()`. Fixture `self._mask()` là 48×64.
        mask_dung_co = np.zeros((240, 320), bool)
        mask_dung_co[40:120, 60:260] = True
        # `_annotate` TRẢ ảnh mới (`img = frame.copy()`) — bỏ giá trị trả về là kiểm ảnh gốc, đúng
        # bẫy làm test này đỏ oan lần đầu.
        ra = s._annotate(img, _FrameResult(1, (60, 18, 260, 200), mask_dung_co, 100.0))
        goc = ra[2:22, 2:22]
        do = ((goc[:, :, 2] > 200) & (goc[:, :, 1] < 90) & (goc[:, :, 0] < 90)).sum()
        assert do == 0, f"chưa-xác-minh đã có ô nét đứt mà vẫn chấm (đếm {do} px)"
        # ô nét đứt HỔ PHÁCH phải có ⇒ thay thế cho câu chữ vừa bỏ
        vien = ra[18, 60:260]
        assert ((vien[:, 2] > 180) & (vien[:, 1] > 120) & (vien[:, 1] < 210)).any(), \
            "không thấy ô nét đứt hổ phách ⇒ mất hết dấu hiệu 'chưa xác minh'"
