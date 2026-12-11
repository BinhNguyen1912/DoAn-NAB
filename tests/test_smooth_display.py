"""Test chế độ hiển thị mượt (tách luồng) — webcam realtime thật trên CPU.

Vấn đề: SAM 2 trên CPU mất 0.4–3 s/frame. Nếu đọc–suy luận–hiển thị tuần tự thì video
giật đúng bằng tốc độ model (0.3–2 FPS). Giải pháp: 3 luồng —
  (1) capture: liên tục đọc frame mới nhất,
  (2) inference: lấy frame mới nhất đem suy luận (bỏ qua frame nếu đang bận),
  (3) display (main thread, vì OpenCV chỉ cho 1 luồng dùng GUI): vẽ frame mới nhất
      + overlay của lần suy luận gần nhất, HUD ghi rõ "overlay cách đây bao lâu".
"""
import threading
import time

import pytest

import numpy as np

from src.smooth_display import InferenceWorker, LatestFrameSource
from src.tracker_engine import TrackingResult  # import Ở MAIN THREAD (torch) trước khi chạy thread


class FakeSource:
    """Nguồn frame giả: mỗi lần read() trả một frame mới, có thể chậm tuỳ ý."""

    def __init__(self, size=(120, 160), delay=0.01, limit=200):
        self._n = 0
        self._delay = delay
        self._limit = limit
        self.closed = False
        self._lock = threading.Lock()
        self.size = size

    def read(self):
        time.sleep(self._delay)
        with self._lock:
            self._n += 1
            n = self._n
        if n > self._limit:
            return None
        frame = np.full((self.size[0], self.size[1], 3), n % 256, dtype=np.uint8)
        return frame

    def close(self):
        self.closed = True


class FakeEngine:
    def __init__(self, delay=0.05):
        self.calls = []
        self._delay = delay
        self._idx = -1
        self.lock = threading.Lock()

    def start(self, frame, bbox):
        time.sleep(self._delay)
        with self.lock:
            self.calls.append("start")
            self._idx = 0
        return self._res(0, bbox)

    def process(self, frame):
        time.sleep(self._delay)
        with self.lock:
            self.calls.append("process")
            self._idx += 1
        return self._res(self._idx, (10, 10, 50, 50))

    def reset(self):
        with self.lock:
            self.calls.append("reset")
            self._idx = -1

    def _res(self, i, bbox):
        mask = np.zeros((120, 160), dtype=bool)
        mask[10:50, 10:50] = True
        return TrackingResult(frame_idx=i, mask=mask, bbox=tuple(bbox),
                              score=1.0, elapsed_ms=self._delay * 1000)


class TestLatestFrameSource:
    def test_luon_tra_frame_moi_nhat_va_so_frame_tang(self):
        src = LatestFrameSource(FakeSource(delay=0.005))
        src.start()
        try:
            f1 = src.latest()
            time.sleep(0.08)
            f2 = src.latest()
        finally:
            src.stop()
        assert f1 is not None and f2 is not None
        assert src.frames_captured > 1
        # frame mới nhất phải KHÁC frame đầu (giá trị pixel đổi theo số thứ tự)
        assert not np.array_equal(f1, f2)

    def test_stop_dong_nguon_va_join_thread(self):
        fake = FakeSource(delay=0.005)
        src = LatestFrameSource(fake)
        src.start()
        time.sleep(0.05)
        src.stop()
        assert fake.closed is True
        assert not any(t.name == "capture" for t in threading.enumerate())


class TestInferenceWorker:
    def test_start_roi_process_lien_tuc_va_dung_sach(self, monkeypatch):
        src = LatestFrameSource(FakeSource(delay=0.005))
        src.start()
        engine = FakeEngine(delay=0.03)
        worker = InferenceWorker(engine, src)
        worker.start()
        try:
            worker.set_bbox((10, 10, 50, 50))
            time.sleep(0.25)
            calls = list(engine.calls)
            res = worker.latest_result()
        finally:
            worker.stop()
            src.stop()

        assert calls[:2] == ["reset", "start"]      # set_bbox reset rồi start
        assert calls.count("process") >= 2          # đã suy luận nhiều frame
        assert res is not None and res.result is not None
        assert res.age_ms >= 0

    def test_set_bbox_lai_thi_reset_va_start_lai(self):
        src = LatestFrameSource(FakeSource(delay=0.005))
        src.start()
        engine = FakeEngine(delay=0.01)
        worker = InferenceWorker(engine, src)
        worker.start()
        try:
            worker.set_bbox((10, 10, 50, 50))
            time.sleep(0.1)
            worker.set_bbox((20, 20, 60, 60))     # chọn lại đối tượng
            time.sleep(0.15)
            calls = list(engine.calls)
        finally:
            worker.stop()
            src.stop()
        assert calls.count("start") >= 2
        assert "reset" in calls

    def test_khong_co_bbox_thi_chua_suy_luan(self):
        src = LatestFrameSource(FakeSource(delay=0.005))
        src.start()
        engine = FakeEngine(delay=0.01)
        worker = InferenceWorker(engine, src)
        worker.start()
        try:
            time.sleep(0.1)
            assert engine.calls == []          # chưa chọn đối tượng → không chạy model
            assert worker.latest_result() is None
        finally:
            worker.stop()
            src.stop()


class TestVisualizerConsumeRender:
    """consume() 1 lần/kết quả; render() nhiều lần/frame hiển thị → không nhân đôi quỹ đạo."""

    def test_render_nhieu_lan_khong_them_diem_quy_dao(self):
        from src.visualizer import Visualizer

        frame = np.zeros((120, 160, 3), np.uint8)
        viz = Visualizer()
        res = InferenceWorker  # noqa: F841  (chỉ để rõ ngữ cảnh)
        from src.tracker_engine import TrackingResult

        mask = np.zeros((120, 160), bool)
        mask[10:50, 10:50] = True
        r = TrackingResult(frame_idx=0, mask=mask, bbox=(10, 10, 50, 50),
                           score=1.0, elapsed_ms=100.0)
        viz.consume(r)
        for _ in range(5):
            img = viz.render(frame, r, overlay_age_ms=120.0, display_fps=30.0)
        assert len(viz.trajectory_points) == 1
        assert img.shape == (120, 160, 3)
        assert viz.lost_frames == 0

    def test_hud_co_tuoi_overlay(self):
        from src.visualizer import Visualizer
        from src.tracker_engine import TrackingResult

        # Khung cỡ DEMO: ở khung 300 px thanh thông số chỉ chứa được 2 ô (ô "Mask" bị bỏ đúng
        # thiết kế — ưu tiên FPS/độ trễ/điểm mô hình), nên không kiểm nội dung ở đó.
        frame = np.zeros((480, 640, 3), np.uint8)
        # 11-12 tối: thanh thông số mặc định TẮT (yêu cầu người dùng) ⇒ bật tường minh, vì test này
        # kiểm NỘI DUNG thanh chứ không kiểm việc thanh có hiện hay không.
        viz = Visualizer(show_thanh=True)
        mask = np.zeros((480, 640), bool)
        r = TrackingResult(frame_idx=0, mask=mask, bbox=(0, 0, 0, 0),
                           score=0.0, elapsed_ms=50.0)
        viz.render(frame, r, overlay_age_ms=321.0, display_fps=30.0)
        # 11-12: tuổi mask KHÔNG còn là dòng chữ rời ở y≈80 — nó là ô "Mask" trong THANH thông số
        # (cùng chỗ với FPS/độ trễ). Kiểm bằng nội dung chữ (spy) + đối chứng: không truyền thì
        # KHÔNG có ô đó. So pixel ở y≈80 là khoá vào layout cũ và sẽ đỏ vô nghĩa.
        chu = []
        that = viz._chu
        viz._chu = lambda im, text, org, mau=None, size=None: (
            chu.append(str(text)), that(im, text, org, mau, size))[1]
        try:
            viz.render(frame, r, overlay_age_ms=321.0, display_fps=30.0)
            co = list(chu)
            chu.clear()
            viz.render(frame, r, display_fps=30.0)
            khong = list(chu)
        finally:
            viz._chu = that
        assert any("321" in t for t in co), f"thiếu tuổi mask trên HUD: {co}"
        assert not any("321" in t for t in khong), "vẫn hiện khi không truyền overlay_age_ms"


class TestRunSmoothDisplay:
    def _engine(self):
        from src.tracker_engine import TrackingResult

        class Eng:
            def __init__(self):
                self.calls = 0

            def start(self, frame, bbox):
                self.calls += 1
                return self._res()

            def process(self, frame):
                self.calls += 1
                time.sleep(0.12)     # model thật CHẬM hơn nhịp vẽ (~33 ms) — đúng thực tế
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 160), bool)
                mask[10:50, 10:50] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(10, 10, 50, 50),
                                      score=1.0, elapsed_ms=20.0)

        return Eng()

    def test_hien_thi_nhieu_hon_suy_luan_va_thoat_bang_q(self, tmp_path, write_video):
        """Bằng chứng 'mượt': số lần VẼ > số lần SUY LUẬN (video 30 FPS, model chậm)."""
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence

        fx = generate_tracking_sequence(num_frames=20, frame_size=(120, 200),
                                        square_size=40, start=(10, 10))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        engine = self._engine()
        selector = PromptSelector(frame_shape=(120, 200, 3))
        state = {"display": 0, "infer": 0}

        def display(img, mode):
            state["display"] += 1
            # chỉ thoát khi ĐÃ có ít nhất 1 suy luận và đã vẽ đủ 12 frame
            if state["infer"] >= 1 and state["display"] >= 12:
                return list(QUIT_KEYS)[0]      # q
            return -1

        summary = run_smooth_display(source=str(path), engine=engine, selector=selector,
                                     display=display, preselect_bbox=(10, 10, 50, 50),
                                     on_result=lambda r: state.__setitem__("infer",
                                                                           state["infer"] + 1))
        assert state["display"] >= 12
        assert summary.processed >= 1
        assert state["display"] > summary.processed     # vẽ nhiều hơn suy luận → mượt


class TestThreadSafety:
    """Bug thật 18-10: bấm `r` → main thread gọi engine.reset() trong khi luồng suy luận đang
    chạy model → `TypeError: 'NoneType' object is not subscriptable`, state hỏng, engine trả
    mãi frame cũ và KHÔNG chọn lại được. Sửa: main thread chỉ gửi yêu cầu, worker thực hiện.
    """

    def _setup(self, engine_cls=None):
        src = LatestFrameSource(FakeSource(delay=0.005)).start()
        engine = (engine_cls or FakeEngine)(delay=0.03)
        worker = InferenceWorker(engine, src).start()
        return src, engine, worker

    def test_set_bbox_khong_goi_engine_o_main_thread(self):
        src, engine, worker = self._setup()
        try:
            worker.set_bbox((10, 10, 50, 50))
            # NGAY sau khi gọi: main thread chưa được chạm vào engine
            assert engine.calls == []
            time.sleep(0.15)                      # worker mới là nơi reset+start
            assert engine.calls[:2] == ["reset", "start"]
        finally:
            worker.stop()
            src.stop()

    def test_clear_xoa_ket_qua_cu_va_ngung_suy_luan(self):
        src, engine, worker = self._setup()
        try:
            worker.set_bbox((10, 10, 50, 50))
            time.sleep(0.15)
            assert worker.latest_result() is not None
            worker.clear()                        # như bấm r
            assert worker.latest_result() is None, "phải xoá kết quả cũ để về chế độ chọn"
            assert worker.is_tracking() is False
            time.sleep(0.15)                      # để worker xử lý yêu cầu clear
            n = len(engine.calls)
            time.sleep(0.2)
            assert len(engine.calls) == n, "không được suy luận khi đã clear"
        finally:
            worker.stop()
            src.stop()

    def test_loi_suy_luan_quay_ve_che_do_chon_khong_loop(self, capsys):
        """Engine lỗi LIÊN TIẾP (state hỏng) → về chế độ chờ chọn, KHÔNG lặp lỗi vô hạn."""

        class LoiEngine(FakeEngine):
            def process(self, frame):
                with self.lock:
                    self.calls.append("process")
                raise TypeError("'NoneType' object is not subscriptable")

        src, engine, worker = self._setup(LoiEngine)
        try:
            worker.set_bbox((10, 10, 50, 50))
            time.sleep(1.0)          # đủ cho 3 lần thử lại (0,1 s/lần) + lần bỏ cuộc
            assert worker.is_tracking() is False      # về chế độ chọn
            assert worker.latest_result() is None
            # ĐẾM CÓ TRẦN: 2 dòng "thử lại" + 1 dòng bỏ cuộc = 3 dòng (không phải vòng lặp spam)
            n_err = capsys.readouterr().out.count("[LOI]")
            assert n_err == 3, f"in {n_err} dòng [LOI] — phải có trần (2 thử lại + 1 bỏ cuộc)"
        finally:
            worker.stop()
            src.stop()

    def test_mot_loi_khong_giet_ca_phien(self):
        """23-11-2026 (review vòng 2): MỘT ngoại lệ `step()` không được bỏ ô của cả phiên.

        Nhánh cũ đặt `_bbox = None` ngay lần lỗi đầu ⇒ về chế độ chờ chọn, mà vòng hiển thị còn
        dán `stamped.result` cũ lên frame live ⇒ demo "trông như đang chạy" với mask ĐÓNG BĂNG.
        """

        class ChopEngine(FakeEngine):
            """Ném đúng MỘT lần ở `process` thứ 2, sau đó chạy bình thường."""

            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                self.n_process = 0

            def process(self, frame):
                with self.lock:
                    self.n_process += 1
                    n = self.n_process
                if n == 2:
                    raise TypeError("chập một lần")
                return super().process(frame)

        src, engine, worker = self._setup(ChopEngine)
        try:
            worker.set_bbox((10, 10, 50, 50))
            time.sleep(0.6)                       # > 3 vòng (delay 0,05 s) sau cú chập
            assert worker.is_tracking() is True, "một lần chập không được bỏ ô"
            assert worker.latest_result() is not None
            assert engine.n_process >= 4, "phải thử lại và tiếp tục suy luận"
        finally:
            worker.stop()
            src.stop()

    def test_r_roi_chon_lai_duoc_trong_vong_lap(self, tmp_path, write_video):
        """Đúng kịch bản người dùng: chạy → bấm r → kéo ô mới → phải bám lại được."""
        from src.live_pipeline import RESET_KEY, QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence

        fx = generate_tracking_sequence(num_frames=20, frame_size=(120, 200),
                                        square_size=40, start=(10, 10))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        engine = FakeEngine(delay=0.05)
        selector = PromptSelector(frame_shape=(120, 200, 3))
        state = {"display": 0, "infer": 0, "pressed_r": False, "armed": False}

        def display(img, mode):
            import cv2 as _cv2

            state["display"] += 1
            if mode == "track" and state["infer"] >= 1 and not state["pressed_r"]:
                state["pressed_r"] = True
                return RESET_KEY                     # bấm r
            if (state["pressed_r"] and not state["armed"] and mode == "select"
                    and not selector.has_bbox()):
                state["armed"] = True                # kéo ô mới — CHỈ 1 lần
                selector.on_mouse(_cv2.EVENT_LBUTTONDOWN, 20, 20, 0, None)
                selector.on_mouse(_cv2.EVENT_LBUTTONUP, 60, 60, 0, None)
                return -1
            if state["pressed_r"] and state["infer"] >= 3:
                return list(QUIT_KEYS)[0]            # q
            return -1

        summary = run_smooth_display(
            source=str(path), engine=engine, selector=selector, display=display,
            preselect_bbox=(10, 10, 50, 50),
            on_result=lambda r: state.__setitem__("infer", state["infer"] + 1),
        )
        assert state["pressed_r"] is True
        starts = [c for c in engine.calls if c == "start"]
        assert len(starts) >= 2, "sau khi bấm r + kéo ô mới phải start lại"
        assert summary.processed >= 2


class TestWorkerVoiReId:
    """InferenceWorker nhận reid_session (ADR-0003): dùng máy trạng thái thay vì gọi engine trực tiếp."""

    def test_dung_may_trang_thai_va_bao_trang_thai_ra_ngoai(self):
        from src.reid import ReIdSession

        class NoFaceEmbedder:
            def detect(self, frame):
                return []

        src = LatestFrameSource(FakeSource(delay=0.005))
        src.start()
        engine = FakeEngine(delay=0.01)
        session = ReIdSession(engine, NoFaceEmbedder(), threshold=0.5, lost_after_frames=99)
        worker = InferenceWorker(engine, src, reid_session=session)
        worker.start()
        try:
            worker.set_bbox((10, 10, 50, 50))
            time.sleep(0.15)
            state, score, reacquired, ncc = worker.reid_status()
            res = worker.latest_result()
        finally:
            worker.stop()
            src.stop()

        assert state == "tracking"          # mask còn → vẫn đang bám
        assert res is not None and res.result is not None
        assert engine.calls[:2] == ["reset", "start"]
        assert engine.calls.count("process") >= 1


class TestKhongQuayVongHetTocKhiDongBang:
    """Đang đóng băng (mất dấu) thì vòng suy luận phải được hãm nhịp.

    Lỗi thật 22-10: khi LOST, vòng lặp chỉ chạy detect mặt nên quay ~50–100 lần/giây,
    frame_idx phình lên 213 trong khi chỉ 145 kết quả thật được hiển thị.
    """

    def test_so_buoc_suy_luan_bi_gioi_han_khi_mat_dau(self):
        from src.reid import ReIdSession
        from src.tracker_engine import TrackingResult

        class NoFace:
            def detect(self, frame):
                return []

        class LostEngine:
            """start → mask có; process → mask RỖNG (mất dấu ngay) để rơi vào LOST."""

            def __init__(self):
                self.calls = 0

            def start(self, frame, bbox):
                m = np.zeros((120, 160), bool)
                m[10:50, 10:50] = True
                return TrackingResult(frame_idx=0, mask=m, bbox=tuple(bbox),
                                      score=1.0, elapsed_ms=1.0)

            def process(self, frame):
                self.calls += 1
                return TrackingResult(frame_idx=self.calls, mask=np.zeros((120, 160), bool),
                                      bbox=(0, 0, 0, 0), score=0.0, elapsed_ms=0.0)

            def reset(self):
                self.calls = 0

        src = LatestFrameSource(FakeSource(delay=0.005))
        src.start()
        engine = LostEngine()
        session = ReIdSession(engine, NoFace(), threshold=0.5, lost_after_frames=1)
        worker = InferenceWorker(engine, src, reid_session=session, frozen_poll_interval=0.04)
        worker.start()
        try:
            worker.set_bbox((10, 10, 50, 50))
            time.sleep(0.1)                        # để rơi vào LOST (mask rỗng từ frame 1)
            start_count = worker.inference_count
            time.sleep(0.4)                        # 0,4 s ở nhịp 40 ms ⇒ tối đa ~10 vòng
            spun = worker.inference_count - start_count
        finally:
            worker.stop()
            src.stop()
        assert session.state in ("lost", "reacquiring")
        assert spun <= 20, f"vòng suy luận quay {spun} lần trong 0,4 s — chưa hãm nhịp?"


class TestCoVetoQuaInferenceWorker:
    """P3 review vòng 3 (21-11): đường `--smooth` (đường demo CHÍNH `./run demoip`) là đường **duy

    nhất** không có test chạm `reid_vetoed` — xoá `InferenceWorker.reid_vetoed()` hoặc dòng gán
    `_reid_vetoed` thì suite vẫn xanh, và HUD sẽ in lại "khop X / can Y" (hiểu ngược: đủ điểm mà
    không nhận). Test này khoá chuỗi worker → HUD.
    """

    def test_worker_bao_co_veto_ra_ngoai(self):
        from src.reid import Step
        from src.tracker_engine import TrackingResult

        class FakeSession:
            state = "reacquiring"

            def start(self, frame, bbox):
                return TrackingResult(frame_idx=0, mask=np.ones((20, 20), bool),
                                      bbox=(10, 10, 50, 50), score=5.0, elapsed_ms=1.0)

            def step(self, frame):
                return Step(result=TrackingResult(frame_idx=1, mask=np.zeros((20, 20), bool),
                                                  bbox=(0, 0, 0, 0), score=0.0, elapsed_ms=1.0),
                            state="reacquiring", reid_score=0.9, ncc=0.42, vetoed=True)

            def reset(self):
                pass

        src = LatestFrameSource(FakeSource(delay=0.005))
        src.start()
        engine = FakeEngine(delay=0.01)
        worker = InferenceWorker(engine, src, reid_session=FakeSession())
        worker.start()
        try:
            worker.set_bbox((10, 10, 50, 50))
            deadline = time.time() + 2.0
            seen = False
            while time.time() < deadline and not seen:
                time.sleep(0.02)
                seen = worker.reid_vetoed() is True
        finally:
            worker.stop()
            src.stop()

        assert seen, "HUD không nhận được cờ veto ⇒ sẽ in 'khop X / can Y' gây hiểu ngược"


class TestCongNhayCoNhoTrenDuongMuot:
    """21-11 (bug thật, bắt từ phiên `demoip_1121-131421`): `smooth_display` cập nhật `last_bbox`

    TRƯỚC khi gọi `watch.update(last_bbox, bbox)` ⇒ so ô với **chính nó** ⇒ nhảy = 0 ⇒ cổng CÓ NHỚ
    không bao giờ bật trên đúng đường `./run demoip` (chế độ MƯỢT). Hậu quả người dùng thấy: console
    in "nghi ngờ ĐỔI ĐỐI TƯỢNG" nhưng hệ **vẫn vẽ** mask của vùng sai (CSV ghi `nghi_doi_tuong` trống
    cả 334 dòng). Test này khoá THỨ TỰ đó.
    """

    def test_cong_nhay_bat_duoc_khi_o_nhay(self):
        import inspect

        from src import smooth_display as sd

        src = inspect.getsource(sd.run_smooth_display)
        cap_nhat = src.index("watch.update(last_bbox, stamped.result.bbox")
        gan_lai = src.index("last_bbox = stamped.result.bbox", cap_nhat)
        assert cap_nhat < gan_lai, ("cổng nhảy phải được cập nhật TRƯỚC khi gán `last_bbox` = ô hiện "
                                    "tại, nếu không nó so ô với chính nó và không bao giờ bật")

    def test_canh_bao_chi_in_khi_cong_that_su_cham(self):
        """24-11 (phiên `demoip_1124-193026`): cổng MIỄN chấm bước đầu của phiên bám mới (vật rời

        khung rồi vào lại) nhưng `_switch_warning` tự gọi `is_suspect_switch` LẦN NỮA ⇒ vẫn in WARN
        và bật banner. Đường in cảnh báo phải đọc `watch.vua_bao` (phán quyết của cổng), không tự chấm.
        """
        import inspect

        from src import live_pipeline as lp
        from src import smooth_display as sd

        for mod in (sd, lp):
            src = inspect.getsource(mod)
            assert "watch.vua_bao" in src, f"{mod.__name__} chưa đọc `watch.vua_bao` để in cảnh báo"

    def test_switch_warning_khong_tu_cham_lai(self, capsys):
        """24-11 (review vòng 2): `_switch_warning` từng gọi `is_suspect_switch` lần HAI, với

        `max_jump_ratio` MẶC ĐỊNH ⇒ với `--max-jump-ratio < 0,25` cổng báo mà console im lặng. Nay nó
        chỉ in. Test: gọi với hai ô GẦN NHAU (cú nhảy = 0, tức `is_suspect_switch` sẽ trả False) mà
        vẫn phải in ⇒ chứng minh nó không tự chấm.
        """
        from src.live_pipeline import _switch_warning

        assert _switch_warning((100, 100, 200, 200), (101, 101, 201, 201)) is True
        out = capsys.readouterr().out
        assert "ĐỔI ĐỐI TƯỢNG" in out, "phải IN khi được gọi (cổng đã phán quyết trước đó)"

    def test_reacquired_giai_phong_latch_nghi_doi_tuong(self):
        """22-11 (bug thật, phiên `demoip_1122-195623`): vật chạm mép nhảy ô ⇒ `IdentityWatch`

        latch nghi ngờ; sau đó Re-ID tìm lại được vật (khớp 98%), nhưng vì `reacquired` không
        reset `watch` nên ô bao bị giấu vĩnh viễn suốt 10 giây còn lại. Khi Re-ID đã nhận lại,
        hệ thống phải tin Re-ID, xoá cờ nghi và đặt lại mốc `last_bbox`.
        """
        import inspect

        from src import smooth_display as sd

        src = inspect.getsource(sd.run_smooth_display)
        assert "if reacquired:" in src
        pos_reacq = src.index("if reacquired:")
        pos_reset = src.index("watch.reset()", pos_reacq)
        pos_switch_false = src.index("switch = False", pos_reacq)
        assert pos_reacq < pos_reset < pos_switch_false

    def test_phim_c_giai_phong_deadlock_last_bbox(self):
        """Bấm 'c' = "vẫn đúng, tiếp tục" phải NEO LẠI engine ở ô vừa bị nghi.

        ĐÍNH CHÍNH 23-11: từ khi cờ nghi khiến `ReIdSession` **bỏ track** (đi tìm lại), `last_bbox`
        của kết quả mới là `(0,0,0,0)` ⇒ chỉ cập nhật `last_bbox = stamped.result.bbox` như bản 22-11
        là **không đủ**: hệ vẫn ở trạng thái tìm lại và người dùng tưởng đã xác nhận xong. Nay phím
        `c` gọi `worker.set_bbox(bbox_luc_nghi)` — ô đã lưu TRƯỚC khi bỏ track.
        """
        import inspect

        from src import smooth_display as sd

        src = inspect.getsource(sd.run_smooth_display)
        pos_c = src.index("if key == CONTINUE_KEY and (watch.nghi or watch.chua_xac_minh):")
        pos_neo = src.index("worker.reanchor(bbox_luc_nghi)", pos_c)
        assert pos_c < pos_neo, "phím `c` phải neo lại engine ở ô vừa bị nghi"
        # và phải có biến lưu ô đó tại THỜI ĐIỂM cổng bật nghi (lúc `last_bbox` còn giá trị thật)
        assert "bbox_luc_nghi = tuple(last_bbox)" in src

    def test_mat_dau_dat_moc_last_bbox_rong(self):
        """Khi mask rỗng (mất dấu), `last_bbox` phải được đặt `(0, 0, 0, 0)` để khi vật xuất hiện

        lại ở vị trí mới, `is_suspect_switch` không so với ô từ nhiều giây trước.
        """
        import inspect

        from src import smooth_display as sd

        src = inspect.getsource(sd.run_smooth_display)
        assert "last_bbox = (0, 0, 0, 0)" in src


class TestCongNghiEpTimLai:
    """23-11-2026 (phiên `demoip_1123-092343`): cổng nghi chỉ ẨN overlay, `ReIdSession` vẫn

    `tracking` 48/312 bước trên ÁO NGƯỜI ⇒ Re-ID không được gọi lần nào. Nay cổng nghi phải được
    BÁO XUỐNG luồng suy luận (đổi thành "bỏ track + tìm lại").
    """

    def test_cong_nghi_bao_xuong_session(self):
        import inspect

        from src import smooth_display as sd

        src = inspect.getsource(sd.run_smooth_display)
        assert "_bao_nghi(watch.nghi)" in src, "cổng nghi phải chuyển xuống luồng suy luận"
        # phải gọi TRƯỚC khi log/`continue` để cờ kịp tới worker ở vòng sau
        assert src.index("_bao_nghi(watch.nghi)") < src.index("if on_result is not None:")
        # `c` và `r` phải XOÁ cờ, nếu không bước tracking kế tiếp lại bị bỏ ⇒ quay vòng
        # Cắt theo `continue` của CHÍNH nhánh đó (không dùng cửa sổ ký tự: thêm chú thích là trượt)
        pos_c = src.index("if key == CONTINUE_KEY and (watch.nghi or watch.chua_xac_minh):")
        nhanh_c = src[pos_c:src.index("continue", pos_c)]
        assert "_bao_nghi(False)" in nhanh_c
        pos_r = src.index("if key == RESET_KEY:")
        nhanh_r = src[pos_r:src.index("continue", pos_r)]
        assert "_bao_nghi(False)" in nhanh_r

    def test_worker_chuyen_co_nghi_vao_session(self):
        """Khoá đường worker → session (main thread không được chạm engine/session)."""
        from src.reid import Step

        calls = []

        class FakeSession:
            state = "tracking"

            def start(self, frame, bbox):
                return TrackingResult(frame_idx=0, mask=np.ones((20, 20), bool),
                                      bbox=(10, 10, 50, 50), score=5.0, elapsed_ms=1.0)

            def step(self, frame):
                return Step(result=TrackingResult(frame_idx=1, mask=np.ones((20, 20), bool),
                                                  bbox=(10, 10, 50, 50), score=5.0, elapsed_ms=1.0),
                            state="tracking")

            def reset(self):
                pass

            def set_suspicious(self, co):
                calls.append(bool(co))

        src = LatestFrameSource(FakeSource(delay=0.005))
        src.start()
        engine = FakeEngine(delay=0.01)
        worker = InferenceWorker(engine, src, reid_session=FakeSession())
        worker.start()
        try:
            worker.set_bbox((10, 10, 50, 50))
            deadline = time.time() + 2.0
            while time.time() < deadline and not worker.latest_result():
                time.sleep(0.02)
            worker.request_suspicious(True)
            deadline = time.time() + 2.0
            while time.time() < deadline and True not in calls:
                time.sleep(0.02)
            worker.request_suspicious(False)
            deadline = time.time() + 2.0
            while time.time() < deadline and False not in calls:
                time.sleep(0.02)
        finally:
            worker.stop()
            src.stop()

        assert True in calls, "cờ nghi phải tới được ReIdSession"
        assert False in calls, "hết nghi phải xoá cờ trong ReIdSession"


class TestCongNghiEpBoTrackThatSu:
    """Chứng minh END-TO-END (không chỉ đọc source): cổng nghi của vòng hiển thị làm

    `ReIdSession` **bỏ track** trong phiên thật.

    Cú nhảy chọn trong cửa sổ mà **chỉ cổng hiển thị** bắt được: 70 px, trong khi ngưỡng nội bộ
    `_is_suspicious_jump` là `1,5 × đường chéo ô` = 1,5 × 56,6 ≈ 85 px (đúng ca phiên 23-11: cổng
    hiển thị báo ở 204 px còn cổng nội bộ cần 446 px). Nhờ vậy test này KHÔNG thể xanh nhờ cổng
    nội bộ.
    """

    def test_cong_nghi_lam_session_bo_track(self, tmp_path, write_video):
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.reid import ReIdSession
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult

        A, B = (10, 10, 50, 50), (80, 10, 120, 50)     # nhảy 70 px (ngưỡng hiển thị ≈ 58 px)

        class NhayEngine:
            """Trả ô A; cú nhảy sang B được bật từ ngoài (sau khi đã tiêu thụ vài kết quả).

            Điều khiển bằng cờ chứ không bằng bộ đếm `process()`: luồng suy luận chạy NHANH hơn
            vòng vẽ rất nhiều, nên "nhảy sau N lần process" sẽ nhảy TRƯỚC khi vòng vẽ kịp thấy ô A
            ⇒ cổng không có mốc cũ để so và test thành vô nghĩa (đã gặp khi viết test này).
            """

            def __init__(self):
                self.jump = False
                self.calls = 0
                self.reset_calls = 0

            def _res(self, bbox):
                m = np.zeros((120, 200), bool)
                m[bbox[1]:bbox[3], bbox[0]:bbox[2]] = True
                return TrackingResult(frame_idx=0, mask=m, bbox=bbox, score=5.0, elapsed_ms=5.0)

            def start(self, frame, bbox):
                self.calls += 1
                return self._res(A)

            def process(self, frame):
                self.calls += 1
                return self._res(B if self.jump else A)

            def reset(self):
                self.reset_calls += 1

        fx = generate_tracking_sequence(num_frames=40, frame_size=(120, 200),
                                        square_size=40, start=(10, 10), velocity=(0, 0))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        engine = NhayEngine()
        # `lost_after_frames` lớn ⇒ session KHÔNG tự mất dấu; nếu bỏ track thì là do CỔNG HIỂN THỊ
        session = ReIdSession(engine=engine, embedder=None, cue="object",
                              lost_after_frames=99, reacquire_confirm=1, verify_frames=0)
        selector = PromptSelector(frame_shape=(120, 200, 3))
        bboxes = []
        state = {"n": 0}
        # Đếm lần session TỰ BỎ track — đo trực tiếp trên session, không phụ thuộc việc vòng vẽ có
        # kịp "nhìn thấy" kết quả LOST thoáng qua (~40 ms) hay không (P2 review 23-11: assert vào
        # transient đó là test flaky trên CI tải nặng).
        auto_recover = {"n": 0}
        _goc = session._auto_recover

        def _dem(*a, **kw):
            auto_recover["n"] += 1
            return _goc(*a, **kw)

        session._auto_recover = _dem

        def display(img, mode):
            state["n"] += 1
            return list(QUIT_KEYS)[0] if state["n"] >= 90 else -1

        def on_result(r):
            bboxes.append(tuple(r.bbox))
            if len(bboxes) >= 5:            # đã thấy ô A vài lần ⇒ bật cú nhảy sang B
                engine.jump = True

        run_smooth_display(source=str(path), engine=engine, selector=selector,
                           display=display, preselect_bbox=A, reid_session=session,
                           on_result=on_result)

        assert B in bboxes, "giả lập phải thực sự tạo cú nhảy (nếu không test vô nghĩa)"
        # KHÔNG assert `engine.reset_calls >= 1`: worker reset engine cho MỌI yêu cầu `set_bbox`
        # (kể cả lúc preselect) nên con số đó xanh dù xoá nhánh sửa (P2 review 23-11).
        assert auto_recover["n"] >= 1, (
            "cổng nghi phải làm session BỎ track + đi tìm lại (gọi `_auto_recover`), nếu không hệ "
            "lại 'tracking' vùng sai — đúng lỗi 48 bước trên áo người của phiên demoip_1123-092343"
        )


def test_reanchor_giu_mau_tham_chieu_reid():
    """`c` = "vẫn đúng": neo lại engine nhưng KHÔNG được xoá ký ức đặc trưng của Re-ID.

    `set_bbox()` (chọn lại vật khác) thì phải xoá; `reanchor()` (xác nhận vùng hiện tại) thì không —
    nếu xoá, người dùng vừa xác nhận xong đã mất luôn khả năng nhận lại khi vật bị che.
    """
    calls = []

    class FakeSession:
        state = "tracking"

        def start(self, frame, bbox):
            calls.append(("start", tuple(bbox)))
            return TrackingResult(frame_idx=0, mask=np.ones((20, 20), bool),
                                  bbox=(10, 10, 50, 50), score=5.0, elapsed_ms=1.0)

        def step(self, frame):
            time.sleep(0.01)
            return Step(result=TrackingResult(frame_idx=1, mask=np.ones((20, 20), bool),
                                              bbox=(10, 10, 50, 50), score=5.0, elapsed_ms=1.0),
                        state="tracking")

        def reset(self):
            calls.append(("reset", None))

        def set_suspicious(self, co):
            pass

    from src.reid import Step

    src = LatestFrameSource(FakeSource(delay=0.005))
    src.start()
    engine = FakeEngine(delay=0.01)
    worker = InferenceWorker(engine, src, reid_session=FakeSession())
    worker.start()
    try:
        worker.set_bbox((10, 10, 50, 50))
        deadline = time.time() + 2.0
        while time.time() < deadline and not worker.latest_result():
            time.sleep(0.02)
        n_reset = sum(1 for c in calls if c[0] == "reset")
        worker.reanchor((12, 12, 52, 52))
        deadline = time.time() + 2.0
        while time.time() < deadline and ("start", (12, 12, 52, 52)) not in calls:
            time.sleep(0.02)
    finally:
        worker.stop()
        src.stop()

    assert ("start", (12, 12, 52, 52)) in calls, "phải bám lại từ ô vừa xác nhận"
    assert sum(1 for c in calls if c[0] == "reset") == n_reset, (
        "`reanchor` KHÔNG được reset Re-ID (xoá mẫu tham chiếu)"
    )


class TestBannerMatDauNoiDungTheoReId:
    """Ticket #43, phần DÂY NỐI: vòng hiển thị phải báo cho Visualizer biết có re-ID hay không.

    Vì sao cần test riêng: unit test `lost_banner_text` chỉ chốt CÂU CHỮ. Nếu `run_smooth_display`
    quên gán `visualizer.reid_enabled`, mặc định `False` sẽ khiến phiên CÓ re-ID in sai câu
    ("bấm r chọn lại" trong khi hệ tự tìm lại được) — sai chiều ngược, cũng là nói dối.
    """

    class _Reid:
        """re-ID giả tối thiểu: đúng các thuộc tính `InferenceWorker` đọc."""

        state = "tracking"

        def start(self, frame, bbox):
            mask = np.zeros(frame.shape[:2], bool)
            mask[10:50, 10:50] = True
            return TrackingResult(frame_idx=0, mask=mask, bbox=(10, 10, 50, 50),
                                  score=1.0, elapsed_ms=20.0)

        def step(self, frame):
            raise AssertionError("test chỉ cần `start`")

        def reset(self):
            pass

        def set_suspicious(self, co):
            pass

    def _chay(self, tmp_path, write_video, reid_session):
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.visualizer import Visualizer

        fx = generate_tracking_sequence(num_frames=10, frame_size=(120, 200),
                                        square_size=40, start=(10, 10))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        viz = Visualizer()
        state = {"n": 0}

        def display(img, mode):
            state["n"] += 1
            return list(QUIT_KEYS)[0] if state["n"] >= 6 else -1

        class Eng:
            def start(self, frame, bbox):     # dùng khi KHÔNG có re-ID
                mask = np.zeros(frame.shape[:2], bool)
                mask[10:50, 10:50] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(10, 10, 50, 50),
                                      score=1.0, elapsed_ms=5.0)

            def process(self, frame):
                return self.start(frame, None)

            def reset(self):
                pass

        run_smooth_display(source=str(path), engine=Eng(), selector=PromptSelector(
            frame_shape=(120, 200, 3)), display=display, max_frames=1,
            visualizer=viz, preselect_bbox=(10, 10, 50, 50), reid_session=reid_session)
        return viz

    def test_co_reid_thi_banner_duoc_phep_noi_tu_tim_lai(self, tmp_path, write_video):
        viz = self._chay(tmp_path, write_video, self._Reid())
        assert viz.reid_enabled is True

    def test_khong_reid_thi_banner_bao_bam_r(self, tmp_path, write_video):
        viz = self._chay(tmp_path, write_video, None)
        assert viz.reid_enabled is False


class TestTranDocNguon:
    """Plan 24-11 việc 3 — vòng đọc nguồn phải có TRẦN cho nguồn live.

    Số đo: relay ảnh JPEG localhost 16 fps bị đọc **263–293 lần/s** (18 lần giải mã vô ích mỗi
    khung, 1,6 MB/s loopback, **0,36 lõi = 8 % của 4,3 lõi**) trong khi model đã ăn 85 %.
    """

    def test_co_tran_thi_doc_dung_nhip(self):
        """Cận TRÊN theo thời gian ĐO ĐƯỢC — không phải "phải đúng 30".

        Trên CI dùng chung, `sleep(33 ms)` trượt thành 45–50 ms ⇒ nhịp thật 20–22/s; test cũ đòi
        `n >= 20` nên sát biên và đã từng flaky (P3 review 24-11). Hợp đồng của code là **trần**,
        không phải "luôn đạt 30" ⇒ khẳng định `n <= 1,2 × 30 × elapsed` và `n >= 5` (có chạy).
        """
        import time as _time

        src = LatestFrameSource(FakeSource(delay=0.0, limit=10_000), max_fps=30.0).start()
        _t0 = _time.monotonic()
        _time.sleep(1.0)
        n = src.frames_captured
        elapsed = _time.monotonic() - _t0
        src.stop()
        assert n <= 1.2 * 30.0 * elapsed, f"{n} lần đọc trong {elapsed:.2f} s — VƯỢT trần 30/s"
        assert n >= 5, f"{n} lần đọc trong {elapsed:.2f} s — trần chặn quá tay"

    def test_stop_ngat_duoc_giac_ngu_tran_doc(self):
        """`max_fps` nhỏ ⇒ `time.sleep` dài không ngắt được ⇒ `stop()` join hết 2 s rồi `close()`
        chạy trong lúc thread còn `read()` ⇒ nguồn ném RuntimeError sau Ctrl+C (P3 review 24-11)."""
        import time as _time

        src = LatestFrameSource(FakeSource(delay=0.0, limit=10_000), max_fps=1.0).start()
        _time.sleep(0.05)
        _t0 = _time.monotonic()
        src.stop()
        assert _time.monotonic() - _t0 < 0.5, "stop() phải ngắt được giấc ngủ (dùng _stop.wait)"

    def test_mac_dinh_khong_tran(self):
        """`None` = không chặn: nguồn FILE phải đọc nhanh nhất để replay đúng thứ tự frame."""
        import time as _time

        src = LatestFrameSource(FakeSource(delay=0.0, limit=10_000)).start()
        _time.sleep(0.5)
        n = src.frames_captured
        src.stop()
        assert n > 200, f"{n} lần đọc trong 0,5 s — mặc định phải KHÔNG chặn"

    def test_ngu_dung_moc_dau_vong_khong_cong_don(self):
        """Bài học AGENTS §6: `sleep(interval)` SAU khi làm việc ⇒ chu kỳ = việc + interval.

        Nguồn giả chậm 20 ms: nếu code sai (ngủ thêm 1/30 s), nhịp = 20 + 33 = 53 ms ⇒ 19 lần/s;
        nếu đúng (trừ thời gian đọc), nhịp ≈ 33 ms ⇒ ~30 lần/s.
        """
        import time as _time

        src = LatestFrameSource(FakeSource(delay=0.02, limit=10_000), max_fps=30.0).start()
        _t0 = _time.monotonic()
        _time.sleep(1.2)
        n = src.frames_captured
        elapsed = _time.monotonic() - _t0
        src.stop()
        # Sai (cộng dồn): chu kỳ 20+33 = 53 ms ⇒ ~19/s. Đúng: ≈ 33 ms ⇒ tối đa 30/s.
        # Khẳng định theo NHỊP ĐO ĐƯỢC chứ không theo hằng số 26 (flaky khi máy bận — P3 24-11).
        nhip = n / elapsed
        assert nhip >= 0.60 * 30.0, (
            f"{nhip:.0f} lần/s (n={n}, {elapsed:.2f} s) ⇒ quá xa trần 30: đang CỘNG DỒN thời gian ngủ")
        assert nhip <= 1.2 * 30.0, f"{nhip:.0f} lần/s — VƯỢT trần 30/s"


class TestTuHaMucTrenDuongMuot:
    """24-11: cổng nghi phải TỰ HẠ MỨC (`nghi` → `chua_xac_minh`) trên đúng đường `./run demoip`.

    Vì sao: phiên `demoip_1124-125109` — cổng báo đúng ở f137, hệ tự bám lại đúng cái thìa ở t≈40 s,
    nhưng latch chỉ xoá được bằng `r`/`c`/reacquire (re-ID TẮT) ⇒ **109/246 = 44,3 % phiên** chỉ có ô
    nét đứt. Replay **22 phiên ĐO ĐƯỢC / 4 346 frame**: ẩn 32,67 % → 4,16 %; 28,51 % chưa xác minh
(`data/replay_latch_settle_2026-11-24_metrics.json`) — ĐỪNG trích "20,17 % → 2,57 %" (mẫu số cũ sai).
    """

    def test_render_nhan_chua_xac_minh_sau_khi_bam_on_dinh(self, tmp_path, write_video, monkeypatch):
        from src import smooth_display as sd
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        # Ô: 60 px/bước (hợp lệ: bán kính = max(0,10×800, 1,5×40) = 80 px) → 1 cú NHẢY 420 px
        # → rồi yên 40 bước (đúng ca phiên 1124: báo đúng rồi tự bám lại)
        o_list = [(10, 10, 50, 50)]
        for i in range(1, 8):
            o_list.append((10 + i * 60, 10, 50 + i * 60, 50))
        o_list.append((20, 150, 60, 190))              # nhảy vô lý (~420 px)
        o_list += [(21 + i, 151 + i, 61 + i, 191 + i) for i in range(40)]

        class Eng:
            def __init__(self):
                self.i = -1

            def start(self, frame, bbox):
                return self._res(bbox)

            def process(self, frame):
                # PHẢI chậm hơn nhịp vẽ: engine tức thời sẽ chạy trước và mọi lần render chỉ thấy
                # kết quả CUỐI (bỏ qua cú nhảy) ⇒ test đo nhầm chỗ.
                time.sleep(0.05)
                self.i = min(self.i + 1, len(o_list) - 1)
                return self._res(o_list[self.i])

            def reset(self):
                self.i = -1

            def _res(self, bbox):
                mask = np.zeros((240, 640), bool)
                mask[100:140, 20:60] = True
                return TrackingResult(frame_idx=self.i, mask=mask, bbox=tuple(bbox),
                                      score=1.0, elapsed_ms=10.0)

        da_goi = []
        goc = Visualizer.render

        def ghi_render(self, frame, result, **kw):
            da_goi.append({"switch": kw.get("switch_warning"),
                           "chua_xac_minh": kw.get("chua_xac_minh")})
            return goc(self, frame, result, **kw)

        monkeypatch.setattr(Visualizer, "render", ghi_render)

        from src.synthetic_video import generate_tracking_sequence

        fx = generate_tracking_sequence(num_frames=60, frame_size=(240, 640),
                                       square_size=40, start=(10, 10))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        state = {"hien": 0}

        def display(img, mode):
            state["hien"] += 1
            return list(QUIT_KEYS)[0] if state["hien"] >= 70 else -1

        # `run_smooth_display` KHÔNG tự tạo Visualizer (caller `tools/run_live.py` làm) ⇒ phải truyền
        sd.run_smooth_display(source=str(path), engine=Eng(),
                              selector=PromptSelector(frame_shape=(240, 640, 3)),
                              display=display, preselect_bbox=(10, 10, 50, 50),
                              visualizer=Visualizer())

        assert any(d["switch"] for d in da_goi), "cổng nhảy KHÔNG bật ⇒ test vô nghĩa"
        assert any(d["chua_xac_minh"] for d in da_goi), (
            "không lần render nào nhận `chua_xac_minh` ⇒ hệ vẫn ẩn tới hết phiên (bug 44,3 %)")
        # Thứ tự phải đúng: nghi TRƯỚC, chưa xác minh SAU (không được hạ mức ngay ở cú nhảy)
        chi_so_nghi = [i for i, d in enumerate(da_goi) if d["switch"]]
        chi_so_ha = [i for i, d in enumerate(da_goi) if d["chua_xac_minh"]]
        assert min(chi_so_ha) > min(chi_so_nghi)
        # 24-11 (review vòng 2, P2): khoá HÀNH VI, không chỉ chuỗi source. Bản cũ gán
        # `switch = watch.nghi or switch` (sticky) ⇒ sau khi hạ mức, `switch` vẫn True ⇒ ảnh KHÔNG có
        # mask tô tới hết phiên (đúng triệu chứng người dùng báo) mà test này vẫn xanh.
        assert not any(d["switch"] for d in da_goi[min(chi_so_ha):]), (
            "sau khi chuyển `chua_xac_minh` vẫn còn `switch_warning=True` ⇒ `switch` dính sticky: "
            "`visualizer.render` sẽ KHÔNG tô mask (dang_mat_dau) ⇒ mất mask tới hết phiên")

    def test_mask_model_khong_duoc_to_trong_chin_frame_nghi_khong_can_sam(
            self, tmp_path, write_video, monkeypatch):
        """Cổng `nghi` phải chặn mask ở đầu ra thật, kể cả khi engine liên tục trả mask đặc.

        Đây là test đường `run_smooth_display` + `Visualizer` với engine giả; không phụ thuộc SAM.
        `mask_area` trong metrics chỉ là mask engine trả về, không phải bằng chứng pixel đã lên HUD.
        """
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        o_cu = (10, 10, 50, 50)
        o_nhay = (300, 150, 340, 190)

        class Engine:
            def __init__(self):
                self.i = 0

            def start(self, _frame, _bbox):
                self.i = 0
                return self._result(o_cu)

            def process(self, _frame):
                time.sleep(0.04)
                self.i += 1
                return self._result(o_cu if self.i < 4 else o_nhay)

            def reset(self):
                pass

            def _result(self, bbox):
                mask = np.zeros((240, 640), dtype=bool)
                mask[100:140, 20:60] = True  # cố ý tách khỏi ô bao để nhận ra mask tô
                return TrackingResult(frame_idx=self.i, mask=mask, bbox=bbox,
                                      score=1.0, elapsed_ms=40.0)

        frames = np.stack([np.full((240, 640, 3), (40, 40, 40), dtype=np.uint8)
                           for _ in range(90)])
        path = write_video(tmp_path / "nghi.avi", frames, fps=30)
        suspect_renders, normal_renders = [], []
        render_goc = Visualizer.render

        def capture_render(viz, frame, result, **kwargs):
            out = render_goc(viz, frame, result, **kwargs)
            record = (frame.copy(), out.copy())
            (suspect_renders if kwargs.get("switch_warning") else normal_renders).append(record)
            return out

        monkeypatch.setattr(Visualizer, "render", capture_render)
        shown = {"n": 0}

        def display(_img, _mode):
            shown["n"] += 1
            if len(suspect_renders) >= 9 or shown["n"] >= 120:
                return next(iter(QUIT_KEYS))
            return -1

        run_smooth_display(
            source=str(path), engine=Engine(), selector=PromptSelector(
                frame_shape=(240, 640, 3)), display=display,
            preselect_bbox=o_cu, visualizer=Visualizer(), source_max_fps=15,
            settle_steps=1000, round_trip_steps=0,
        )

        assert len(suspect_renders) >= 9, "test phải đi qua ít nhất 9 frame `nghi`"
        mask_slice = (slice(105, 135), slice(25, 55))
        for frame, rendered in suspect_renders:
            assert np.array_equal(rendered[mask_slice], frame[mask_slice]), (
                "mask engine bị tô lên HUD trong lúc `nghi`; chỉ ô nét đứt mới được vẽ")
        assert any(not np.array_equal(rendered[mask_slice], frame[mask_slice])
                   for frame, rendered in normal_renders), (
            "đối chứng: cùng mask phải được tô khi hệ không `nghi`")


class TestPhimCTaiChuaXacMinh:
    """24-11 (review độc lập P1-a): HUD MỜI bấm `c` nhưng `c` chỉ có tác dụng ở trạng thái `nghi`.

    Hậu quả: ở `chua_xac_minh` (mask chỉ còn viền) bấm `c` không có gì xảy ra ⇒ kẹt tới hết phiên —
    đúng cái người dùng phàn nàn ("không focus lại"), chỉ khác là còn thấy viền.
    """

    def test_c_xoa_ca_chua_xac_minh(self):
        import inspect

        from src import smooth_display as sd
        from src import live_pipeline as lp

        for mod in (sd, lp):
            src = inspect.getsource(mod.run_smooth_display if mod is sd else mod.run_interactive)
            assert "key == CONTINUE_KEY and (watch.nghi or watch.chua_xac_minh)" in src, \
                f"{mod.__name__}: phím `c` phải có tác dụng ở CẢ trạng thái chưa xác minh"

    def test_c_xoa_quy_dao_khong_noi_qua_cu_nhay(self):
        """Đối chứng P2: xác nhận xong mà giữ quỹ đạo ⇒ đường tím nối điểm trước cú nhảy với vùng
        mới (một đoạn thẳng xuyên khung) đi thẳng vào video demo."""
        from src.visualizer import Visualizer

        viz = Visualizer()
        for i in range(5):
            viz._trajectory.append((10 * i, 10 * i))
            viz._traj_ts.append(0.0)
        viz.clear_trajectory()
        assert viz.trajectory_points == ()
        # `clear_trajectory` KHÔNG được xoá số liệu FPS (khác `reset()`) — nếu không HUD nhảy về 0
        viz._latencies.append(100.0)
        viz.clear_trajectory()
        assert viz.effective_fps == pytest.approx(10.0)


class TestPhimCTaiChuaXacMinhHanhVi:
    """24-11 (review vòng 2, P1): bản HÀNH VI cho đường `./run demoip` (không chỉ đọc source).

    Đột biến "giữ điều kiện mới nhưng bỏ `watch.reset()`" phải làm test này ĐỎ — nếu không, lỗi
    "bấm `c` không có tác dụng" quay lại mà không ai biết.
    """

    def test_bam_c_thoat_chua_xac_minh(self, tmp_path, write_video, monkeypatch):
        from src import smooth_display as sd
        from src.live_pipeline import CONTINUE_KEY, QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        o_list = [(10, 10, 50, 50)]
        for i in range(1, 4):
            o_list.append((10 + i * 45, 10, 50 + i * 45, 50))
        o_list.append((20, 150, 60, 190))          # nhảy vô lý
        o_list += [(21 + i, 151 + i, 61 + i, 191 + i) for i in range(40)]

        class Eng:
            def __init__(self):
                self.i = -1

            def start(self, frame, bbox):
                return self._res(bbox)

            def process(self, frame):
                time.sleep(0.05)                   # chậm hơn nhịp vẽ ⇒ mỗi render thấy 1 kết quả mới
                self.i = min(self.i + 1, len(o_list) - 1)
                return self._res(o_list[self.i])

            def reset(self):
                self.i = -1

            def _res(self, bbox):
                mask = np.zeros((240, 320), bool)
                mask[100:140, 20:60] = True
                return TrackingResult(frame_idx=self.i, mask=mask, bbox=tuple(bbox),
                                      score=1.0, elapsed_ms=10.0)

        nhan = []
        goc = Visualizer.render

        def ghi(self, frame, result, **kw):
            nhan.append({"switch": kw.get("switch_warning"),
                         "chua": kw.get("chua_xac_minh")})
            return goc(self, frame, result, **kw)

        monkeypatch.setattr(Visualizer, "render", ghi)

        from src.synthetic_video import generate_tracking_sequence

        fx = generate_tracking_sequence(num_frames=60, frame_size=(240, 320),
                                        square_size=40, start=(10, 10))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        state = {"n": 0, "da_bam_c": False, "quy_dao_sau_c": None}
        viz = Visualizer()

        def display(img, mode):
            state["n"] += 1
            if (state["da_bam_c"] and state["quy_dao_sau_c"] is None
                    and viz.trajectory_points):          # chờ frame ĐẦU của vùng mới
                state["quy_dao_sau_c"] = viz.trajectory_points
            if nhan and nhan[-1]["chua"] and not state["da_bam_c"]:
                state["da_bam_c"] = True
                # SENTINEL (review vòng 3, P2): cắm điểm "vùng CŨ" ngay trước khi bấm `c`, nếu không
                # test vẫn xanh khi xoá call-site `clear_trajectory` ở `smooth_display`.
                viz._trajectory.append((30, 30))
                viz._traj_ts.append(0.0)
                return CONTINUE_KEY
            return list(QUIT_KEYS)[0] if state["n"] >= 90 else -1

        sd.run_smooth_display(source=str(path), engine=Eng(),
                              selector=PromptSelector(frame_shape=(240, 320, 3)),
                              display=display, preselect_bbox=(10, 10, 50, 50),
                              visualizer=viz)

        assert any(d["chua"] for d in nhan), "phải tới được 'chưa xác minh' (nếu không, test vô nghĩa)"
        chi_so = next(i for i, d in enumerate(nhan) if d["chua"])
        sau = nhan[chi_so + 1:]
        assert sau, "phải có frame render SAU khi bấm `c`"
        assert not any(d["chua"] for d in sau), "bấm `c` mà vẫn 'chưa xác minh' ⇒ kẹt (bug P1-a)"
        assert not any(d["switch"] for d in sau), "bấm `c` mà vẫn còn cờ nghi"
        snap = state["quy_dao_sau_c"]
        assert snap, "quỹ đạo sau khi bấm `c` rỗng ⇒ không chứng minh được gì"
        assert (30, 30) not in snap, ("sentinel vùng CŨ còn trong quỹ đạo ⇒ call-site "
                                      "`clear_trajectory` ở `smooth_display` không chạy")
        assert any(x > 150 for x, _ in snap) or any(x > 15 for x, _ in snap), \
            "quỹ đạo sau `c` phải có điểm của vùng MỚI"


class TestDemChuaXacMinhDuongDemoip:
    """24-11 (ticket #47): đường `./run demoip` (smooth_display) cũng phải đếm "chưa xác minh".

    Trước đây chỉ đường web có (`status.json`), nên phiên live của `./run demoip` **không sinh ra số
    nào** — mọi tuyên bố về `chua_xac_minh` phải suy từ replay CSV.
    """

    def test_summary_dem_duoc(self, tmp_path, write_video):
        from src import smooth_display as sd
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        o_list = [(10, 10, 50, 50)]
        for i in range(1, 4):
            o_list.append((10 + i * 45, 10, 50 + i * 45, 50))
        o_list.append((20, 150, 60, 190))                 # nhảy vô lý ⇒ nghi
        o_list += [(21 + i, 151 + i, 61 + i, 191 + i) for i in range(40)]

        class Eng:
            def __init__(self):
                self.i = -1

            def start(self, frame, bbox):
                return self._res(bbox)

            def process(self, frame):
                time.sleep(0.05)
                self.i = min(self.i + 1, len(o_list) - 1)
                return self._res(o_list[self.i])

            def reset(self):
                self.i = -1

            def _res(self, bbox):
                mask = np.zeros((240, 320), bool)
                mask[100:140, 20:60] = True
                return TrackingResult(frame_idx=self.i, mask=mask, bbox=tuple(bbox),
                                      score=1.0, elapsed_ms=10.0)

        from src.synthetic_video import generate_tracking_sequence

        fx = generate_tracking_sequence(num_frames=60, frame_size=(240, 320),
                                        square_size=40, start=(10, 10))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        state = {"n": 0}

        def display(img, mode):
            state["n"] += 1
            return list(QUIT_KEYS)[0] if state["n"] >= 60 else -1

        summary = sd.run_smooth_display(source=str(path), engine=Eng(),
                                        selector=PromptSelector(frame_shape=(240, 320, 3)),
                                        display=display, preselect_bbox=(10, 10, 50, 50),
                                        visualizer=Visualizer())
        assert summary.chua_xac_minh_n > 0
        assert summary.chua_xac_minh_n < summary.processed


class TestCongMatChotTheoBuoc:
    """Số của cổng MẶT phải thuộc ĐÚNG bước của kết quả (ticket `lech-buoc-smooth-display`).

    Trước 30-11 vòng hiển thị gọi `worker.bam_mat()` / `worker.do_gan_day()` **sau** khi publish,
    mà publish xong worker chạy `kiem()` cho kết quả KẾ TIẾP ⇒ dòng CSV của `seq N` mang nguyên
    liệu của bước `N+1` (ước ~1 % số dòng). Test dưới đây đỏ ngay khi bỏ phần chốt trong
    `StampedResult` (đã diễn tập: bỏ snapshot ⇒ **3** test đỏ; trả `bam_mat`/`gan_day` về đọc từ worker
    ⇒ **1** test đỏ — ca cuối là `TestDongCsvKhopBuoc`, nhờ monkeypatch 8 accessor thành `raise`).
    """

    class _CongDay:
        """Cổng giả: mỗi `kiem()` là một bước, nguyên liệu mang đúng số bước đó."""

        hieu_luc = True

        def __init__(self):
            self.n = 0
            self._gd = {}

        def chon(self, frame, bbox):
            return False

        def kiem(self, frame, bbox):
            self.n += 1
            self._gd = {"phu": 1.0, "chua": 1.0, "tam": True, "n_mat": 1, "moi": True,
                        "buoc": self.n}
            return self.n % 2 == 0

        def do_gan_day(self):
            return dict(self._gd)

        def bo_qua(self):
            self._gd = {}

        def reset(self):
            self.n = 0
            self._gd = {}

    def _thu(self, so_buoc=3):
        cong = self._CongDay()
        src = LatestFrameSource(FakeSource(delay=0.002, limit=500))
        src.start()
        worker = InferenceWorker(FakeEngine(delay=0.0), src, cong_mat=cong)
        worker.start()
        worker.set_bbox((10, 10, 50, 50))
        snaps, t0 = [], time.monotonic()
        try:
            while len(snaps) < so_buoc and time.monotonic() - t0 < 5.0:
                s = worker.latest_result()
                if s is not None and (not snaps or s.seq != snaps[-1].seq):
                    snaps.append(s)
                time.sleep(0.002)
        finally:
            worker.stop()
            src.stop()
        return cong, snaps

    def test_dong_cua_buoc_N_khong_mang_so_cua_buoc_N_1(self):
        cong, snaps = self._thu(3)
        assert len(snaps) >= 2, "worker phải publish được ít nhất 2 kết quả"
        # Worker đã chạy tiếp các bước sau ⇒ đây đúng là ca race của ticket.
        assert cong.n >= snaps[-1].seq
        for s in snaps:
            assert s.gan_day.get("buoc") == s.seq, (
                f"kết quả seq {s.seq} mang nguyên liệu của bước {s.gan_day.get('buoc')}")

    def test_snapshot_khong_bi_buoc_sau_ghi_de(self):
        cong, snaps = self._thu(2)
        assert snaps
        chot = dict(snaps[0].gan_day)
        bam_chot = snaps[0].bam_mat
        # Ép cổng chấm thêm 1 bước nữa rồi đọc lại ảnh chụp cũ.
        cong.kiem(np.zeros((120, 160, 3), np.uint8), (10, 10, 50, 50))
        assert snaps[0].gan_day == chot
        assert snaps[0].bam_mat == bam_chot
        assert cong.do_gan_day()["buoc"] != chot["buoc"]

    def test_cham_cong_theo_buoc(self):
        """`cham_cong` phải đi cùng `gan_day` của CHÍNH bước đó (ticket `hieu-luc-null-hai-nghia`)."""
        cong, snaps = self._thu(3)
        assert snaps
        for s in snaps:
            assert s.cham_cong is True, "cổng được hỏi ở mọi bước ⇒ `cham_cong` phải True"
            # KHÔNG assert `cham_cong == bool(gan_day)`: đẳng thức đó chỉ đúng vì `do_gan_day()` không
            # bao giờ rỗng, tức đúng cái chi tiết mà cờ này sinh ra để KHÔNG phụ thuộc (review 30-11, P3-7).
            assert "phu" in s.gan_day, "bước đã chấm cổng phải mang nguyên liệu đo, không phải `{}`"

    def test_buoc_khong_cham_cong_thi_nguyen_lieu_rong(self):

        class CongTat:
            hieu_luc = None

            def chon(self, frame, bbox):
                return True          # ô CHỌN phủ mặt ⇒ cổng thôi áp cho cả phiên

            def kiem(self, frame, bbox):  # pragma: no cover — không được gọi
                raise AssertionError("cổng bị tắt mà vẫn chấm")

            def do_gan_day(self):
                return {"phu": 0.9, "chua": 0.9, "tam": True, "n_mat": 1, "moi": True}

            def reset(self):
                pass

            def bo_qua(self):
                pass

        src = LatestFrameSource(FakeSource(delay=0.002, limit=200))
        src.start()
        worker = InferenceWorker(FakeEngine(delay=0.0), src, cong_mat=CongTat())
        worker.start()
        worker.set_bbox((10, 10, 50, 50))
        try:
            s = None
            t0 = time.monotonic()
            while s is None and time.monotonic() - t0 < 5.0:
                s = worker.latest_result()
                time.sleep(0.002)
        finally:
            worker.stop()
            src.stop()
        assert s is not None
        # Bước không chấm cổng ⇒ `{}` ("chưa chấm"), KHÔNG phải nguyên liệu nhớ từ bước trước.
        assert s.gan_day == {}
        assert s.bam_mat is False
        # Cờ nói "cổng có được HỎI không" cũng phải False, nếu không `cong_mat_cham_n` đếm sai.
        assert s.cham_cong is False

    def test_hieu_luc_ra_ngoai_de_run_info_tu_khai_cong_cam(self):
        worker = InferenceWorker(FakeEngine(), FakeSource(), cong_mat=self._CongDay())
        assert worker.hieu_luc() is True
        assert InferenceWorker(FakeEngine(), FakeSource()).hieu_luc() is None

class TestDongCsvKhopBuoc:
    """Đầu-cuối: dòng CSV phải mang số của ĐÚNG bước (worker → vòng hiển thị → `MetricsLogger`).

    Ticket `lech-buoc-smooth-display`: trước 30-11 vòng hiển thị đọc `worker.bam_mat()` và
    `worker.do_gan_day()` SAU publish ⇒ dòng của bước N mang nguyên liệu của bước N+1. Test này mã hoá
    số bước vào chính `mat_phu` (`phu = n/100`) nên đọc CSV là biết dòng đó thuộc bước nào.
    """

    class _Cong:
        hieu_luc = True

        def __init__(self):
            self.n = 0

        def chon(self, frame, bbox):
            return False

        def kiem(self, frame, bbox):
            self.n += 1
            self._gd = {"phu": self.n / 100.0, "chua": 0.9, "tam": True, "n_mat": 1, "moi": True}
            return False

        def do_gan_day(self):
            return dict(self._gd)

        def bo_qua(self):
            self._gd = {}

        def reset(self):
            self.n = 0
            self._gd = {}

    def test_mat_phu_trong_csv_khop_buoc_seq(self, tmp_path, write_video, monkeypatch):
        import csv

        from src.live_pipeline import QUIT_KEYS
        from src.metrics_logger import MetricsLogger
        from src.prompt_selector import PromptSelector
        from src.smooth_display import InferenceWorker, run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult

        # P3 review vòng 4: đổi cửa sổ race thành CỨNG — ai quay lại đọc trạng thái "mới nhất" của
        # worker để ghi số của MỘT bước thì nổ ngay, không phụ thuộc nhịp (bản cũ chỉ đỏ khi may rủi).
        def _no(**kw):
            def _boom(self, *a, **k):
                raise AssertionError(f"vòng hiển thị đọc `worker.{kw['ten']}()` cho một bước cụ thể "
                                     "— phải đọc `StampedResult`")
            return _boom

        for ten in ("bam_mat", "do_gan_day", "reid_status", "reid_vetoed", "track_cos",
                    "verify_cos", "cos_truoc_cong", "cand_n"):
            monkeypatch.setattr(InferenceWorker, ten, _no(ten=ten))

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                time.sleep(0.12)
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 200), bool)
                mask[10:50, 10:50] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(10, 10, 50, 50),
                                      score=1.0, elapsed_ms=20.0)

        fx = generate_tracking_sequence(num_frames=30, frame_size=(120, 200),
                                        square_size=40, start=(10, 10))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        metrics = MetricsLogger()
        state = {"n": 0}

        def display(img, mode):
            state["n"] += 1
            return list(QUIT_KEYS)[0] if state["n"] >= 40 else -1

        run_smooth_display(source=str(path), engine=Eng(),
                           selector=PromptSelector(frame_shape=(120, 200, 3)),
                           display=display, preselect_bbox=(10, 10, 50, 50),
                           metrics=metrics, cong_mat=self._Cong(), max_frames=3)
        metrics.write_csv(str(tmp_path / "p_metrics.csv"))

        with (tmp_path / "p_metrics.csv").open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        co = [r for r in rows if r["buoc_seq"] != ""]
        assert len(co) >= 2, "phải ghi được ít nhất 2 bước có `buoc_seq`"
        seq = [int(r["buoc_seq"]) for r in co]
        assert seq == sorted(seq), "buoc_seq phải tăng dần"
        for r in co:
            # `phu` mã hoá số bước ⇒ dòng phải mang phép đo của CHÍNH bước đó.
            assert round(float(r["mat_phu"]) * 100) == int(r["buoc_seq"]), (
                f"dòng buoc_seq={r['buoc_seq']} mang mat_phu của bước {r['mat_phu']}")


class TestMatNKhiCongKhongCham:
    """P2#3 review vòng 4: `_gan_day_rong()` của `face_guard` = `n_mat: 0` + `moi: None`.

    Ca mask RỖNG (và ca cổng CÂM) đi qua đúng dict đó ⇒ ghi thẳng `mat_n = 0` là nói "đã chấm và
    không có mặt trong danh sách RỖNG", đúng bẫy `0/None ≠ đã đo`. Phải ghi TRỐNG.
    """

    def test_mask_rong_thi_mat_n_trong(self, tmp_path, write_video):
        import csv
        import time as _t

        from src.live_pipeline import QUIT_KEYS
        from src.metrics_logger import MetricsLogger
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult

        class CongRong:
            """Đúng dict `_gan_day_rong()`: `n_mat = 0` nhưng `moi = None` = "không chấm"."""

            hieu_luc = None

            def __init__(self):
                self._gd = {}

            def chon(self, frame, bbox):
                return False

            def kiem(self, frame, bbox):
                self._gd = {"phu": None, "chua": None, "tam": None, "n_mat": 0, "moi": None}
                return False

            def do_gan_day(self):
                return dict(self._gd)

            def bo_qua(self):
                self._gd = {}

            def reset(self):
                pass

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                _t.sleep(0.05)
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 200), bool)
                mask[10:50, 10:50] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(10, 10, 50, 50),
                                      score=1.0, elapsed_ms=20.0)

        fx = generate_tracking_sequence(num_frames=20, frame_size=(120, 200),
                                        square_size=40, start=(10, 10))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        metrics = MetricsLogger()
        state = {"n": 0}

        def display(img, mode):
            state["n"] += 1
            return list(QUIT_KEYS)[0] if state["n"] >= 30 else -1

        run_smooth_display(source=str(path), engine=Eng(),
                           selector=PromptSelector(frame_shape=(120, 200, 3)),
                           display=display, preselect_bbox=(10, 10, 50, 50),
                           metrics=metrics, cong_mat=CongRong(), max_frames=2)
        metrics.write_csv(str(tmp_path / "m.csv"))

        with (tmp_path / "m.csv").open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        co = [r for r in rows if r["buoc_seq"] != ""]
        assert co
        for r in co:
            assert r["mat_n"] == "", f"cổng không chấm mà `mat_n = {r['mat_n']!r}` (bẫy 0 ≠ chưa đo)"
            assert r["mat_phu"] == "" and r["mat_moi"] == ""


class TestChamCongNDemOWorker:
    """P2-1 (review độc lập 30-11): `cong_mat_cham_n` phải đếm Ở WORKER, cùng nguồn với `hieu_luc()`.

    Đếm ở vòng hiển thị thì hai khoá của cùng một câu hỏi có hai nguồn ⇒ `hieu_luc = true` + `cham_n = 0`
    vẫn xuất hiện (worker đã dò YuNet trong khi vòng hiển thị chưa tiêu thụ bước nào), tức đúng vẻ ngoài
    "phiên thoát trước khi chọn ô" mà cờ này sinh ra để loại. Ca dưới đây KHÔNG có vòng hiển thị nào.
    """

    class _CongDem:
        hieu_luc = True

        def __init__(self):
            self.n = 0

        def chon(self, frame, bbox):
            return False

        def kiem(self, frame, bbox):
            self.n += 1
            return False

        def do_gan_day(self):
            return {"phu": 0.0, "chua": 0.0, "tam": False, "n_mat": 1, "moi": True}

        def reset(self):
            pass

        def bo_qua(self):
            pass

    def _chay_worker(self, so_buoc=3):
        src = LatestFrameSource(FakeSource(delay=0.005))
        src.start()
        cong = self._CongDem()
        worker = InferenceWorker(FakeEngine(delay=0.01), src, cong_mat=cong)
        worker.start()
        try:
            worker.set_bbox((10, 10, 50, 50))
            for _ in range(300):                   # chờ đủ số bước, không ngủ mù
                if cong.n >= so_buoc:
                    break
                time.sleep(0.01)
        finally:
            worker.stop()
            src.stop()
        # Đọc SAU `stop()` = số CHỐT **khi `join(3.0)` không timeout** (`stop()` không xoá state; accessor
        # chỉ đọc dưới lock); đọc lúc worker còn chạy thì bước đang bay chưa kịp cộng (review vòng 13, P3).
        return cong, worker.cham_cong_n()

    def test_dem_du_khong_ai_tieu_thu(self):
        cong, cham_n = self._chay_worker(3)
        assert cong.n >= 3, "cổng phải được hỏi thật"
        # Đếm Ở WORKER ⇒ có số dù KHÔNG vòng hiển thị nào tiêu thụ bước (`processed` = 0). Đếm ở vòng
        # hiển thị thì con số này là 0 và `hieu_luc = true` + `cham_n = 0` đọc thành "thoát trước khi
        # chọn ô".
        assert cham_n == cong.n, "đếm bằng ĐÚNG số lần `kiem()` (đếm TRƯỚC lời gọi, đọc SAU stop)"

    def test_khong_co_cong_thi_tra_none(self):
        src = LatestFrameSource(FakeSource(delay=0.005))
        src.start()
        worker = InferenceWorker(FakeEngine(delay=0.01), src)
        worker.start()
        try:
            worker.set_bbox((10, 10, 50, 50))
            time.sleep(0.15)
        finally:
            worker.stop()
            src.stop()
        assert worker.cham_cong_n() is None, "không có cổng ⇒ chưa đo, KHÔNG phải 0 bước"


class TestCongMatTuKhai:
    """Hai ticket P3 còn nợ (30-11): `hieu_luc = null` hai nghĩa + `run_info` thiếu `tat_do_o_chon`.

    Mỗi đại lượng mới phải có ĐÚNG MỘT nghĩa:

    - `StampedResult.cham_cong` = bước đó cổng MẶT có được HỎI không (KHÔNG phải "dò được mặt").
    - `InteractiveSummary.cong_mat_cham_n` = số bước **worker** đã hỏi cổng (cùng nguồn với
      `cong_mat_co_model`) ⇒ `hieu_luc = null` + `cham_n = 0` nghĩa là phiên thoát trước khi chọn ô,
      KHÔNG phải "cổng câm".
    - `InteractiveSummary.cong_mat_tat_do_o_chon` = ô CHỌN đã từng phủ mặt (sticky, y nghĩa của
      `LiveStatus.cong_mat_tat_do_o_chon` bên đường web).
    """

    class _Cong:
        hieu_luc = True

        def __init__(self, phu_mat=False):
            self.phu_mat = phu_mat
            self.n = 0
            self.goi = []          # bbox của từng lần gọi `kiem` (`None` = bước mask rỗng)
            self._gd = {}

        def chon(self, frame, bbox):
            return self.phu_mat

        def kiem(self, frame, bbox):
            self.n += 1
            self.goi.append(bbox)
            self._gd = {"phu": 0.0, "chua": 0.0, "tam": False, "n_mat": 1, "moi": True}
            return False

        def do_gan_day(self):
            return dict(self._gd)

        def reset(self):
            self.n = 0
            self.goi = []
            self._gd = {}

        def bo_qua(self):
            self._gd = {}

    def test_tat_do_o_chon_sticky_nhu_duong_web(self):
        """`bam_mat_n = 0` phải phân biệt được "chưa gặp mặt" với "cổng bị tắt vì ô CHỌN phủ mặt"."""
        assert InferenceWorker(FakeEngine(), FakeSource()).tat_do_o_chon() is None

        src = LatestFrameSource(FakeSource(delay=0.002, limit=400))
        src.start()
        cong = self._Cong(phu_mat=True)
        worker = InferenceWorker(FakeEngine(delay=0.0), src, cong_mat=cong)
        worker.start()
        try:
            worker.set_bbox((10, 10, 50, 50))
            t0 = time.monotonic()
            while worker.latest_result() is None and time.monotonic() - t0 < 5.0:
                time.sleep(0.002)
            assert worker.tat_do_o_chon() is True
            # Chọn LẠI ô không phải mặt ⇒ cổng sống lại, nhưng cờ STICKY vẫn `True`: phiên đó ĐÃ từng
            # bị tắt cổng, và đó đúng là thứ `run_info` phải khai để giải thích `bam_mat_n`.
            cong.phu_mat = False
            worker.clear()
            worker.set_bbox((10, 10, 50, 50))
            t0 = time.monotonic()
            while worker.latest_result() is None and time.monotonic() - t0 < 5.0:
                time.sleep(0.002)
            assert worker.tat_do_o_chon() is True
        finally:
            worker.stop()
            src.stop()

    @staticmethod
    def _chay(tmp_path, write_video, cong, mask_rong=False):
        import time as _t

        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                _t.sleep(0.05)
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 200), bool)
                if not mask_rong:
                    mask[10:50, 10:50] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(10, 10, 50, 50),
                                      score=1.0, elapsed_ms=20.0)

        fx = generate_tracking_sequence(num_frames=20, frame_size=(120, 200),
                                        square_size=40, start=(10, 10))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        state = {"n": 0}

        def display(img, mode):
            state["n"] += 1
            # Trần 200 tick (không phải 30): `max_frames=3` đã chặn vòng lặp, còn nếu máy bị đói CPU
            # thì 30 tick có thể cạn TRƯỚC 3 bước VOS ⇒ assert `cham_n == processed` đỏ oan
            # (review vòng 12b, P3).
            return list(QUIT_KEYS)[0] if state["n"] >= 200 else -1

        return run_smooth_display(source=str(path), engine=Eng(),
                                  selector=PromptSelector(frame_shape=(120, 200, 3)),
                                  display=display, preselect_bbox=(10, 10, 50, 50),
                                  cong_mat=cong, max_frames=3)

    def test_cong_duoc_hoi_thi_cham_n_bang_so_lan_kiem(self, tmp_path, write_video):
        """`cong_mat_cham_n` phải bằng ĐÚNG số lần `CongMat.kiem()` — cùng nguồn với `hieu_luc`."""
        cong = self._Cong(phu_mat=False)
        s = self._chay(tmp_path, write_video, cong)
        assert s.processed >= 2
        assert s.cong_mat_cham_n >= s.processed
        # Đọc 3 khoá SAU `worker.stop()` (số chốt) + đếm TRƯỚC lời gọi `kiem()` ⇒ bằng ĐÚNG số lần gọi
        # (review độc lập 30-11, P3 — trước đó phải nới `cong.n - 1 <= ...` vì đọc lúc worker còn chạy).
        assert s.cong_mat_cham_n == cong.n
        assert s.cong_mat_tat_do_o_chon is False
        assert s.cong_mat_co_model is True

    def test_o_chon_phu_mat_thi_cong_tat_va_khai_ro(self, tmp_path, write_video):
        """Ô CHỌN phủ mặt ⇒ `bam_mat_n = 0` NHƯNG `tat_do_o_chon = True` (ticket P3#5)."""
        s = self._chay(tmp_path, write_video, self._Cong(phu_mat=True))
        assert s.bam_mat_n == 0
        assert s.cong_mat_tat_do_o_chon is True, "cổng đã bị tắt mà phiên im lặng"
        assert s.cong_mat_cham_n == 0, "cổng bị tắt ⇒ không bước nào được hỏi"
        # Bộ ba phải đi CÙNG nhau: `co_model = true` (vì `chon()` đã `detect()`) CẠNH `cham_n = 0`
        # ⇒ chính là ca `co_model = true` + `cham_n = 0` mà không có `tat_do_o_chon` thì đọc thành
        # "phiên thoát trước khi chọn ô" (review độc lập 30-11, P3). Khoá cả ba để comment không lệch.
        assert s.cong_mat_co_model is True

    def test_khong_bat_cong_thi_ca_ba_deu_none(self, tmp_path, write_video):
        """Không có cổng ⇒ CẢ BA `None` (không phải `0`/`False`): "chưa đo" ≠ "đo được 0"."""
        s = self._chay(tmp_path, write_video, None)
        assert s.cong_mat_co_model is None
        assert s.cong_mat_tat_do_o_chon is None
        assert s.cong_mat_cham_n is None, "không có cổng ⇒ chưa đo, KHÔNG phải 0 bước"

    def test_mask_rong_van_la_buoc_cong_duoc_hoi(self, tmp_path, write_video):
        """"Được HỎI" ≠ "dò được mặt": mask RỖNG vẫn gọi `kiem(frame, None)` ⇒ `cham_cong = True`.

        Ca này trước 30-11 không có test nào (review vòng 12, P3#7). Thiếu nó thì ai "sửa"
        `cham_cong = bool(mask.any())` vẫn thấy cả suite xanh, trong khi `cong_mat_cham_n` tụt về 0 và
        `hieu_luc = null` quay lại nghĩa "cổng câm" — đúng cái đang phải tách.
        """
        cong = self._Cong(phu_mat=False)
        s = self._chay(tmp_path, write_video, cong, mask_rong=True)
        assert s.processed >= 2
        assert s.cong_mat_cham_n >= s.processed, "mask rỗng vẫn là bước cổng ĐƯỢC HỎI"
        assert s.cong_mat_cham_n == cong.n
        assert None in cong.goi, "mask rỗng ⇒ `kiem(frame, None)` (không có ô để chấm mặt)"
        assert s.cong_mat_tat_do_o_chon is False


class TestCsvLyDoTheoBuoc:
    """02-12: `ly_do` phải đi qua SNAPSHOT `StampedResult` như 9 khoá re-ID còn lại.

    Vì sao phải khoá: đọc `worker._ly_do` SAU publish là đọc trạng thái của bước KẾ TIẾP (bug đo
    30-11: 3/13 dòng của một phiên khoẻ mang số của bước sau). Cột mới mà không có test thì xoá
    `"ly_do"` khỏi `_reid_buoc` **không test nào đỏ** — đúng P2 của review 02-12.
    """

    def test_ly_do_trong_csv_khop_buoc_seq(self, tmp_path, write_video, monkeypatch):
        import csv

        from src.live_pipeline import QUIT_KEYS
        from src.metrics_logger import MetricsLogger
        from src.prompt_selector import PromptSelector
        from src.reid import ReIdSession
        from src.smooth_display import InferenceWorker, run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult

        def _no(ten):
            def _boom(self, *a, **k):
                raise AssertionError(f"vòng hiển thị đọc `worker.{ten}()` cho một bước cụ thể — "
                                     "phải đọc `StampedResult`")
            return _boom

        for ten in ("bam_mat", "do_gan_day", "reid_status", "reid_vetoed", "track_cos",
                    "verify_cos", "cos_truoc_cong", "cand_n"):
            monkeypatch.setattr(InferenceWorker, ten, _no(ten))

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                time.sleep(0.12)
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 200), bool)
                mask[10:50, 10:50] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(10, 10, 50, 50),
                                      score=1.0, elapsed_ms=20.0)

        session = ReIdSession(engine=Eng(), embedder=None, cue="object",
                              lost_after_frames=99, reacquire_confirm=1, verify_frames=0)
        dem = {"n": 0}
        _goc = session.step

        def _step_danh_dau(frame):
            s = _goc(frame)
            dem["n"] += 1
            s.ly_do = f"b{dem['n']}"      # dấu riêng của TỪNG bước, không phải giá trị của bước khác
            return s

        session.step = _step_danh_dau

        fx = generate_tracking_sequence(num_frames=30, frame_size=(120, 200),
                                        square_size=40, start=(10, 10))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        metrics = MetricsLogger()
        state = {"n": 0}

        def display(img, mode):
            state["n"] += 1
            return list(QUIT_KEYS)[0] if state["n"] >= 40 else -1

        run_smooth_display(source=str(path), engine=Eng(),
                           selector=PromptSelector(frame_shape=(120, 200, 3)),
                           display=display, preselect_bbox=(10, 10, 50, 50),
                           metrics=metrics, reid_session=session, max_frames=4)
        metrics.write_csv(str(tmp_path / "lydo_metrics.csv"))

        with (tmp_path / "lydo_metrics.csv").open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        co = [r for r in rows if r["buoc_seq"] != ""]
        assert len(co) >= 2, "phải ghi được ít nhất 2 bước có `buoc_seq`"
        # Bước `buoc_seq = 1` là lần PUBLISH của `engine.start()` (không có `session.step()`) ⇒
        # `ly_do` TRỐNG là đúng. Từ bước 2 trở đi mỗi dòng phải mang dấu `b<k>` của CHÍNH bước đó:
        # `k = buoc_seq - 1` (số lần `step()` đã chạy). Đọc lại worker sau publish sẽ lệch 1 bước
        # (n+1 hoặc n-1 tuỳ nhịp) ⇒ assert này đỏ, đúng thứ cần khoá.
        assert co[0]["ly_do"] == "", "publish của `start()` không có `step()` ⇒ TRỐNG (không phải b0)"
        for r in co[1:]:
            assert r["ly_do"] != "", \
                "cột `ly_do` TRỐNG ⇒ khoá đã rơi khỏi `StampedResult.reid`"
            assert int(r["ly_do"][1:]) == int(r["buoc_seq"]) - 1, (
                f"dòng buoc_seq={r['buoc_seq']} mang ly_do={r['ly_do']} của bước khác")


class TestCotTsMs:
    """Cột `ts_ms` = mốc **monotonic** lúc bước VOS BẮT ĐẦU, để ánh xạ bước ↔ frame 1:1.

    Vì sao phải có (đo 10-12): video ghi theo nhịp thực nên số frame/bước dao động 2,5–11,3 và không
    đều trong một phiên. Ba cách ánh xạ cho ba kết quả khác nhau (tỉ lệ 0, DTW 16, phân loại nét ô 12)
    trên cùng dữ liệu ⇒ câu "mask có bị tô khi nghi không" **không trả lời được**. Có `ts_ms` thì tra
    frame theo thời gian, không phải đoán.

    Khoá 3 điều: (a) cột tồn tại và tăng **đơn điệu**; (b) đo bằng đồng hồ **đơn điệu** — `time.time()`
    nhảy (NTP/đổi giờ) KHÔNG được ảnh hưởng; (c) giá trị là mốc **BẮT ĐẦU** bước, không phải lúc xong.
    """

    def test_co_cot_ts_ms_tang_don_dieu(self, tmp_path, write_video):
        import csv

        from src.live_pipeline import QUIT_KEYS
        from src.metrics_logger import MetricsLogger
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                time.sleep(0.03)
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 200), bool)
                mask[10:50, 10:50] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(10, 10, 50, 50),
                                      score=1.0, elapsed_ms=10.0)

        fx = generate_tracking_sequence(num_frames=20, frame_size=(120, 200),
                                        square_size=40, start=(10, 10))
        path = write_video(tmp_path / "ts.avi", fx.frames, fps=30)
        metrics = MetricsLogger()
        st = {"n": 0}

        def display(img, mode):
            st["n"] += 1
            return list(QUIT_KEYS)[0] if st["n"] >= 40 else -1

        run_smooth_display(source=str(path), engine=Eng(),
                           selector=PromptSelector(frame_shape=(120, 200, 3)),
                           display=display, preselect_bbox=(10, 10, 50, 50),
                           metrics=metrics, max_frames=6)
        out = tmp_path / "ts_metrics.csv"
        metrics.write_csv(str(out))

        with out.open(encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            assert "ts_ms" in (reader.fieldnames or []), \
                "CSV phải có cột `ts_ms` — thiếu nó thì ánh xạ bước↔frame phải ĐOÁN (đo 10-12: 3 cách, 3 kết quả)"
            rows = list(reader)

        vals = [float(r["ts_ms"]) for r in rows if r["ts_ms"] != ""]
        assert len(vals) >= 3, f"phải có >=3 mốc ts_ms, chỉ có {len(vals)}"
        assert vals[0] > 0, "ts_ms phải là mốc ĐỒNG HỒ (ms), không phải 0"
        for a, b in zip(vals, vals[1:]):
            assert b >= a, f"ts_ms phải TĂNG đơn điệu: {a} rồi {b}"

    def test_dong_ho_nhay_khong_anh_huong_ts_ms(self, tmp_path, write_video, monkeypatch):
        """`time.time()` và `time.monotonic()` nhảy 1 giờ mỗi lần đọc ⇒ `ts_ms` KHÔNG được nhảy.

        Bản `tracker_engine` từng đo bằng `time.time()`: NTP/đổi giờ/VM suspend làm một frame 90 ms ra
        3 600 000 ms. Cùng lớp lỗi đó không được quay lại qua cột mới.
        """
        import src.metrics_logger as ml_mod

        hop = {"t": 0.0}

        def dong_ho_nhay():
            hop["t"] += 3600.0        # mỗi lần đọc nhảy 1 giờ
            return hop["t"]

        monkeypatch.setattr(ml_mod.time, "time", dong_ho_nhay)
        # PHẢI vá CẢ `monotonic`: bản đầu chỉ vá `time` ⇒ đột biến `_now_ms` sang `time.monotonic()`
        # vẫn XANH (đồng hồ thật, delta vài µs) — review độc lập 10-12 bắt đúng, và AGENTS §6 đã ghi
        # đúng bài học này ở đồng hồ giả của `train_verifier`.
        monkeypatch.setattr(ml_mod.time, "monotonic", dong_ho_nhay)

        # ts_ms phải đọc từ perf_counter: cho perf_counter tăng đều 10 ms mỗi lần đọc.
        pc = {"t": 1000.0}

        def perf_deu():
            pc["t"] += 0.01
            return pc["t"]

        monkeypatch.setattr(ml_mod.time, "perf_counter", perf_deu)

        # Gọi thẳng hàm ghi mốc (seam nhỏ, không cần cả vòng lặp) nếu có; nếu chưa có thì test này
        # ĐỎ vì `sd._now_ms` chưa tồn tại — đúng ý đồ TDD.
        from src.metrics_logger import now_ms as f
        a = f()
        b = f()
        assert b > a, "ts_ms phải tăng theo perf_counter"
        assert (b - a) < 1000.0, (
            f"ts_ms nhảy {b - a:.0f} ms ⇒ đang đọc `time.time()`/`monotonic()` thay vì `perf_counter`"
        )
        # Chốt thêm: hai đồng hồ "hỏng" kia không được ai đọc trong đường này. `monotonic` vá cùng
        # giá trị nhảy nên chỉ cần một trong hai bị dùng là assertion trên đã đỏ; đếm thêm số lần gọi
        # để đột biến "gọi cả perf_counter lẫn monotonic" cũng lộ.
        calls = {"n": 0}
        goc = ml_mod.time.monotonic

        def dem():
            calls["n"] += 1
            return goc()

        monkeypatch.setattr(ml_mod.time, "monotonic", dem)
        f()
        assert calls["n"] == 0, "`now_ms()` gọi `time.monotonic()` ⇒ mốc sẽ đổi khi epoch đổi"
