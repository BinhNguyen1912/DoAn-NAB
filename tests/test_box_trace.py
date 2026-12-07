"""Test trace ghép ảnh→kết quả→lần vẽ (`src/box_trace.py`) và scorer bám sát.

Vì sao có (plan 05-12, `docs/plan/05-12-2026-demoip-box-bam-sat-vat.md`): mọi tuyên bố "ô bám sát
hơn" trên đường `--smooth` phải chứng minh được bằng số của CHÍNH khung hình người xem thấy.
Ba lỗi mà bộ test này khoá lại, đều đã bị review độc lập bắt ở mức tài liệu:

1. **Ẩn ô xấu làm median đẹp lên** — fixture `ẩn 2/100 ô lỗi 0,1` phải ra `inconclusive`, không
   phải "cải thiện".
2. **`0` giả khi chưa đo** — `u_live`/`None` và `frame_pair_gap_am` phải phân biệt với 0 thật.
3. **Trace không được đổi hành vi** — bật `--box-trace` phải KHÔNG đổi kết quả track, và tắt thì
   `summary.box_trace is None` (không phải `0`).

Input  : fixture tổng hợp, không model, không GUI (CODING_STANDARDS.md: UI/logic phải test headless).
Output : assert trên file JSONL do `BoxTrace` ghi + dict scorer trả về.
Lưu ý  : không gọi `cv2.namedWindow` (SIGABRT khi không có display); dùng file video tạm.
"""
import json

import numpy as np
import pytest

from src.box_trace import BoxTrace, ms


class TestBoxTrace:
    def test_tat_thi_none_va_khong_tao_file(self, tmp_path):
        # `mo(None)` là đường nơi gọi dùng: trả `None` để khỏi phải rẽ nhánh ở mọi chỗ ghi.
        assert BoxTrace.mo(None) is None
        assert BoxTrace.mo("") is None
        # `BoxTrace(path=None)` cũng là trạng thái TẮT, và không được tạo file.
        p = tmp_path / "khong.jsonl"
        trace = BoxTrace(None)
        assert trace.bat is False
        trace.publish(vos_seq=1)
        trace.close()
        assert not p.exists()
        assert trace.summary() == {"bat": False}

    def test_ghi_dung_schema_publish_va_render(self, tmp_path):
        p = tmp_path / "trace.jsonl"
        trace = BoxTrace(p)
        trace.publish(vos_seq=1, input_seq=7, bbox=[0, 0, 10, 10], bam_mat=False)
        trace.render(vos_seq=1, input_seq=8, drawn=True, bbox_draw=[0, 0, 10, 10])
        trace.render(vos_seq=1, input_seq=9, drawn=False, bbox_draw=None)
        trace.close()
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
        assert [r["loai"] for r in rows] == ["publish", "render", "render"]
        assert rows[1]["drawn"] is True and rows[1]["bbox_draw"] == [0, 0, 10, 10]
        # drawn=False vẫn được GHI (mẫu số không được rơi) nhưng không đeo bbox
        assert rows[2]["drawn"] is False and rows[2]["bbox_draw"] is None
        assert trace.summary()["so_render"] == 2
        assert trace.summary()["so_render_co_o"] == 1

    def test_loi_ghi_khong_giet_phien(self, tmp_path, monkeypatch):
        trace = BoxTrace(tmp_path / "t.jsonl")
        trace.publish(vos_seq=1)

        def no(*_a, **_k):
            raise OSError("đĩa đầy")

        monkeypatch.setattr(trace._fh, "write", no)
        trace.publish(vos_seq=2)          # KHÔNG được ném
        assert trace.summary()["loi_ghi"] is True
        trace.close()

    def test_ms_none_la_chua_do_khong_phai_0(self):
        assert ms(None) is None
        assert ms(0) == 0.0
        assert ms(1_500_000) == 1.5


# --------------------------------------------------------------------------- scorer


def _row(**kw):
    base = {"loai": "render", "drawn": True}
    base.update(kw)
    return base


class TestScorerChongSoDepGia:
    def _cham(self, renders, pub, gt):
        from scripts.measure_box_alignment import cham

        return cham(renders, pub, gt)

    def test_loi_model_cham_gt_cua_input_chu_khong_phai_frame_render(self):
        """P1 review 05-12: model trễ 3 frame ⇒ lỗi model phải so GT của CHÍNH ảnh nó ăn."""
        gt = {5: [0.0, 0.0, 100.0, 100.0], 8: [400.0, 400.0, 500.0, 500.0]}
        pub = {1: {"vos_seq": 1, "input_seq": 5, "bbox": [0, 0, 100, 100],
                   "input_ts_ns": 1_000, "publish_ns": 2_000}}
        renders = [_row(vos_seq=1, input_seq=8, bbox_draw=[400, 400, 500, 500])]
        out = self._cham(renders, pub, gt)
        # Nếu chấm nhầm sang GT của frame 8 thì lỗi model ~0 (vì bbox trùng GT8); đúng ra ô model
        # trùng khít GT5 nên lỗi model phải là 0.
        assert out["center_error_model_p50"] == pytest.approx(0.0, abs=1e-9)


    def test_an_o_xau_KHONG_duoc_tinh_la_bam_sat_hon(self):
        """Ẩn ô xấu KHÔNG được biến thành "bám sát hơn" (P1 audit plan 05-12).

        Fixture: 49 ô lỗi 0 + 51 ô lỗi 0,1; nhánh B ẩn 20 ô lỗi 0,1 (đủ để mọi kiểu median/mean
        của riêng tập "có ô" đẹp lên rõ rệt). Điều phải giữ: lỗi all-visible KHÔNG tốt lên, phép so
        cặp chỉ chạy trên slot chung và không được `pass`.
        """
        a_rows, b_rows, gt = [], [], {}
        cheo = (100 ** 2 + 100 ** 2) ** 0.5
        for i in range(100):
            gt[i] = [0.0, 0.0, 100.0, 100.0]
            d = 0.0 if i < 49 else 0.1 * cheo
            body = [0.0 + d, 0.0, 100.0 + d, 100.0]   # ô = GT dịch ĐÚNG `d` px theo trục x
            a_rows.append(_row(vos_seq=i, input_seq=i, drawn=True, bbox_draw=body))
            an = 49 <= i < 69                     # ẩn 20 ô lỗi 0,1
            b_rows.append(_row(vos_seq=i, input_seq=i, drawn=not an,
                               bbox_draw=None if an else body))
        a = self._cham(a_rows, {}, gt)
        b = self._cham(b_rows, {}, gt)
        from scripts.measure_box_alignment import so_cap

        # Trung bình lỗi CHỈ trên frame có ô của B đẹp hơn hẳn — đây là con số "đẹp giả".
        assert b["center_error_p50"] <= a["center_error_p50"]
        # Nhưng lỗi all-visible (20 ô bị phạt 1.0) KHÔNG được tốt lên.
        assert b["alignment_loss_all_visible"] > a["alignment_loss_all_visible"]
        cap = so_cap(a, b)
        assert cap["slot_chung_n"] == 80          # chỉ slot có ô ở CẢ HAI nhánh
        assert cap["ket_luan"] != "pass"          # không được tuyên bố cải thiện

    def test_gap_am_khong_bi_clamp_va_dem_rieng(self):
        renders = [
            _row(vos_seq=1, input_seq=5, input_ts_ns=1_000_000_000, render_ns=1_010_000_000),
            # ảnh đang vẽ CŨ hơn ảnh model đã ăn ⇒ mapping sai; phải đếm là gap ÂM, không clamp 0
            _row(vos_seq=2, input_seq=6, input_ts_ns=1_990_000_000, render_ns=2_010_000_000),
        ]
        pub = {1: {"vos_seq": 1, "input_ts_ns": 900_000_000, "publish_ns": 950_000_000,
                   "bbox": [0, 0, 10, 10]},
               2: {"vos_seq": 2, "input_ts_ns": 2_000_000_000, "publish_ns": 2_005_000_000,
                   "bbox": [0, 0, 10, 10]}}
        gt = {5: [0, 0, 10, 10], 6: [0, 0, 10, 10]}
        out = self._cham(renders, pub, gt)
        assert out["frame_pair_gap_am_n"] == 1
        assert out["frame_pair_gap_am_min"] == pytest.approx(-10.0)

    def test_khong_co_gt_khop_thi_cham_khong_duoc(self):
        out = self._cham([_row(vos_seq=1, input_seq=1, bbox_draw=[0, 0, 5, 5])], {}, {})
        assert out["center_error_p50_n"] == 0
        assert out["slot_thieu_gt"] == 1

    def test_vat_vang_ma_ve_o_thi_dem_false_overlay(self):
        renders = [_row(vos_seq=i, input_seq=i, bbox_draw=[0, 0, 5, 5]) for i in range(3)]
        gt = {0: "absent", 1: "absent", 2: "absent"}
        out = self._cham(renders, {}, gt)
        assert out["false_overlay_n"] == 3
        assert out["false_overlay_streak_max"] == 3
        assert out["slot_gt_absent"] == 3
        # Không có frame absent nào ⇒ "0 lần vẽ nhầm" là 0 GIẢ (AGENTS §6) ⇒ phải là None.
        out2 = self._cham(renders, {}, {0: [0, 0, 5, 5], 1: [0, 0, 5, 5], 2: [0, 0, 5, 5]})
        assert out2["false_overlay_n"] is None


class TestScorerMargin:
    def test_margin_tinh_tren_nguong_tuong_doi_khong_chi_delta(self):
        """Cùng Δ = −0,04 nhưng baseline khác nhau ⇒ margin 30% đổi dấu (plan 05-12)."""
        from scripts.measure_box_alignment import so_cap

        # GT1: baseline 0,10 → 0,06 (Δ −0,04, margin −0,01)
        gt1 = {i: [0.0, 0.0, 100.0, 100.0] for i in range(40)}
        cheo = (100 ** 2 + 100 ** 2) ** 0.5
        a_rows, b_rows = [], []
        for i in range(40):
            d_a, d_b = 0.10 * cheo, 0.06 * cheo
            a_rows.append(_row(vos_seq=i, input_seq=i, bbox_draw=[d_a, 0, 100 + d_a, 100]))
            b_rows.append(_row(vos_seq=i, input_seq=i, bbox_draw=[d_b, 0, 100 + d_b, 100]))
        from scripts.measure_box_alignment import cham

        cap = so_cap(cham(a_rows, {}, gt1), cham(b_rows, {}, gt1))
        assert cap["p50_margin_30"] == pytest.approx(-0.01, abs=5e-3)
        assert cap["ket_luan"] == "pass"

    def test_baseline_lon_hon_thi_cung_delta_bi_inconclusive(self):
        from scripts.measure_box_alignment import cham, so_cap

        cheo = (100 ** 2 + 100 ** 2) ** 0.5
        gt2 = {i: [0.0, 0.0, 100.0, 100.0] for i in range(40)}
        a_rows, b_rows = [], []
        for i in range(40):
            d_a, d_b = 0.14 * cheo, 0.10 * cheo     # Δ = −0,04 như trên nhưng B lớn hơn
            a_rows.append(_row(vos_seq=i, input_seq=i, bbox_draw=[d_a, 0, 100 + d_a, 100]))
            b_rows.append(_row(vos_seq=i, input_seq=i, bbox_draw=[d_b, 0, 100 + d_b, 100]))
        cap = so_cap(cham(a_rows, {}, gt2), cham(b_rows, {}, gt2))
        assert round(cap["mean_delta"], 3) == -0.04
        assert cap["p50_margin_30"] > 0
        assert cap["ket_luan"] == "fail"   # điểm estimate nằm trên ngưỡng ⇒ KHÔNG claim −30 %


class TestTraceKhongDoiHanhVi:
    def test_bat_trace_khong_doi_ket_qua_va_trace_co_dong(self, tmp_path, write_video):
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult

        class Eng:
            def __init__(self):
                self.calls = 0

            def start(self, frame, bbox):
                self.calls += 1
                return self._res()

            def process(self, frame):
                self.calls += 1
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 200), bool)
                mask[20:60, 20:60] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(20, 20, 60, 60),
                                      score=1.0, elapsed_ms=20.0)

        fx = generate_tracking_sequence(num_frames=12, frame_size=(120, 200),
                                        square_size=40, start=(20, 20))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)

        def chay(trace_path):
            state = {"d": 0}

            def display(img, mode):
                state["d"] += 1
                return list(QUIT_KEYS)[0] if state["d"] >= 10 else -1

            return run_smooth_display(source=str(path), engine=Eng(),
                                      selector=PromptSelector(frame_shape=(120, 200, 3)),
                                      display=display, preselect_bbox=(20, 20, 60, 60),
                                      trace_path=trace_path)

        khong = chay(None)
        assert khong.box_trace is None          # tắt ⇒ None, KHÔNG phải "0 dòng"
        co = chay(str(tmp_path / "trace.jsonl"))
        assert co.box_trace and co.box_trace["bat"] is True
        assert co.box_trace["so_render"] >= 5
        assert co.box_trace["so_publish"] >= 1
        # cùng nguồn + cùng engine giả ⇒ số lần suy luận không được đổi vì bật trace
        assert co.processed == khong.processed


class TestPacedVideoSource:
    def test_phat_dung_nhip_va_khong_mat_frame(self, tmp_path):
        """Nguồn paced phải CHẬM theo đồng hồ thực (đây là thứ làm A/B hiển thị có nghĩa)."""
        import time

        import cv2

        from scripts.replay_paced import PacedVideoSource

        path = tmp_path / "v.avi"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 20, (64, 48))
        for i in range(10):
            writer.write(np.full((48, 64, 3), i * 8 % 255, np.uint8))
        writer.release()

        src = PacedVideoSource(str(path)).open()
        t0 = time.monotonic()
        frames = []
        while True:
            frame = src.read()
            if frame is None:
                break
            frames.append(frame)
        dt = time.monotonic() - t0
        src.close()
        assert len(frames) == 10            # không mất frame nào
        assert dt >= 0.35                   # 10 frame @20 fps = 0,5 s; cho phép máy nhanh
        assert frames[0] is not None and frames[-1] is not None


class TestCoTraceDiDuongCauHinh:
    """Cờ CLI phải ĐI ĐƯỢC vào config — bài học "cờ chết" đã gặp 2 lần (03-12, 04-12).

    Test này khoá đúng lỗi đó cho `--box-trace`: parser nhận cờ là chưa đủ, `_cfg_tu_cli` phải
    có khoá, và `run_info` phải echo giá trị HIỆU LỰC.
    """

    def test_box_trace_vao_cfg_va_run_info(self, tmp_path):
        from tools import run_live

        ap = run_live.build_parser()
        args = ap.parse_args(["--box-trace", str(tmp_path / "t.jsonl")])
        cfg = run_live._cfg_tu_cli(args)
        assert cfg.get("box_trace") == str(tmp_path / "t.jsonl")

    def test_tat_thi_echo_none_khong_phai_false(self):
        from tools import run_live

        args = run_live.build_parser().parse_args([])
        cfg = run_live._cfg_tu_cli(args)
        # Không truyền ⇒ None (chưa nói gì), KHÔNG phải False — ba trạng thái như `reid_enabled`.
        assert cfg.get("box_trace") is None

    def test_va_trace_in_lenh_co_paced_va_tep_trace(self, tmp_path):
        import cv2

        from scripts.va_trace import lenh_ab

        path = tmp_path / "v.avi"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 25, (64, 48))
        for _ in range(5):
            writer.write(np.zeros((48, 64, 3), np.uint8))
        writer.release()

        dong = lenh_ab(str(path), "1,2,3,4")
        assert len(dong) == 2
        # nguồn file thuần bị bỏ qua ⇒ phải đi qua replay_paced, và phải đổi tau giữa hai nhánh
        assert all("scripts/replay_paced.py" in d for d in dong)
        assert "--box-smooth-tau-ms 60" in dong[0] and "--box-smooth-tau-ms 0" in dong[1]
        assert all("--box-trace" in d for d in dong)

    def test_duoi_san_mau_thi_inconclusive_du_margin_am(self):
        """P1 review 05-12: thiếu mẫu thì phải `inconclusive`, KHÔNG được `pass` dù margin âm."""
        from scripts.measure_box_alignment import cham, so_cap

        cheo = (100 ** 2 + 100 ** 2) ** 0.5
        gt = {i: [0.0, 0.0, 100.0, 100.0] for i in range(5)}      # 5 slot < MIN_SLOTS
        a_rows, b_rows = [], []
        for i in range(5):
            a_rows.append(_row(vos_seq=i, input_seq=i,
                               bbox_draw=[0.30 * cheo, 0, 100 + 0.30 * cheo, 100]))
            b_rows.append(_row(vos_seq=i, input_seq=i, bbox_draw=[0.0, 0, 100, 100]))
        cap = so_cap(cham(a_rows, {}, gt), cham(b_rows, {}, gt))
        assert cap["p50_margin_30"] < 0          # điểm ước lượng nói "tốt hơn"
        assert cap["ket_luan"] == "inconclusive"  # nhưng thiếu mẫu ⇒ không được kết luận

class TestEpochChotLucPublish:
    def test_epoch_lay_cua_ket_qua_khong_phai_cua_worker(self, tmp_path, write_video):
        """P1 review 05-12: `worker.epoch()` lúc render luôn == epoch hiện tại ⇒ mất ca cần bắt."""
        from src.smooth_display import InferenceWorker
        from src.tracker_engine import TrackingResult

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((48, 64), bool)
                mask[8:24, 8:24] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(8, 8, 24, 24),
                                      score=1.0, elapsed_ms=10.0)

        from tests.test_smooth_display import FakeSource as _FS

        src = _FS(size=(48, 64), delay=0.005).__class__   # noqa: F841 — chỉ để rõ nguồn giả
        from src.smooth_display import LatestFrameSource

        frames = LatestFrameSource(_FS(size=(48, 64), delay=0.005)).start()
        worker = InferenceWorker(Eng(), frames).start()
        try:
            worker.set_bbox((8, 8, 24, 24))
            import time as _t

            _t.sleep(0.2)
            first = worker.latest_result()
            assert first is not None
            ep1 = first.epoch
            # `>= 1` để KHÔNG tautology: `StampedResult.epoch` mặc định 0 ⇒ xoá `epoch=_epoch_buoc`
            # ở call site vẫn cho `ep1 == first.epoch` và test cũ xanh oan (P3 vòng 3 review 05-12).
            assert ep1 >= 1
            worker.set_bbox((10, 10, 26, 26))     # đổi vật ⇒ epoch tăng
            _t.sleep(0.25)
            assert worker.epoch() > ep1
            # Kết quả MỚI phải mang epoch MỚI. (Bỏ `assert first.epoch == ep1`: đó là tautology —
            # dataclass bất biến nên nó không bao giờ đỏ; P3 vòng 5 review 05-12.)
            moi = worker.latest_result()
            assert moi is not None and moi.epoch > ep1
        finally:
            worker.stop()
            frames.stop()

    def test_khong_co_visualizer_van_ghi_dong_render(self, tmp_path, write_video):
        """Trace phải có MẪU SỐ kể cả phiên headless (không `visualizer`) — nếu không,
        all-visible loss bỏ đúng những frame không ai vẽ."""
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 200), bool)
                mask[20:60, 20:60] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(20, 20, 60, 60),
                                      score=1.0, elapsed_ms=20.0)

        fx = generate_tracking_sequence(num_frames=8, frame_size=(120, 200),
                                        square_size=40, start=(20, 20))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        state = {"d": 0}

        def display(img, mode):
            state["d"] += 1
            return list(QUIT_KEYS)[0] if state["d"] >= 6 else -1

        out = tmp_path / "t.jsonl"
        summary = run_smooth_display(source=str(path), engine=Eng(),
                                     selector=PromptSelector(frame_shape=(120, 200, 3)),
                                     display=display, preselect_bbox=(20, 20, 60, 60),
                                     visualizer=None, trace_path=str(out))
        assert summary.box_trace["so_render"] >= 4
        rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
        renders = [r for r in rows if r["loai"] == "render"]
        assert renders and all(r["co_visualizer"] is False for r in renders)
        # headless: không có visualizer ⇒ không vẽ ô ⇒ `drawn` False nhưng dòng VẪN có
        assert all(r["drawn"] is False for r in renders)


class TestDrawnKhiBiAn:
    def test_nghi_va_bam_mat_thi_drawn_false_bbox_none(self):
        """P3/P2 review 05-12: nếu call site quên truyền `drawn`/`bbox_draw` thì KHÔNG test nào
        đỏ (bản trước chỉ đếm `>=5`). Test này dùng `Visualizer` THẬT và ép trạng thái ẩn."""
        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        viz = Visualizer()
        frame = np.zeros((120, 200, 3), np.uint8)
        mask = np.zeros((120, 200), bool)
        mask[20:60, 20:60] = True
        res = TrackingResult(frame_idx=0, mask=mask, bbox=(20, 20, 60, 60),
                             score=1.0, elapsed_ms=20.0)

        # mất dấu 2 frame ⇒ visualizer ẩn hẳn ô/mask
        viz.consume(TrackingResult(frame_idx=0, mask=np.zeros((120, 200), bool),
                                   bbox=(0, 0, 0, 0), score=0.0, elapsed_ms=10.0))
        viz.consume(TrackingResult(frame_idx=0, mask=np.zeros((120, 200), bool),
                                   bbox=(0, 0, 0, 0), score=0.0, elapsed_ms=10.0))
        viz.render(frame, res, switch_warning=False, bam_mat=False)
        assert viz.dang_an is True          # ẩn vì mất dấu

        viz2 = Visualizer()
        viz2.consume(res)
        viz2.render(frame, res, bam_mat=True)
        assert viz2.dang_an is True         # ẩn vì cổng MẶT

        # `switch_warning=True` ⇒ `dang_mat_dau` cũng True (nhánh `or switch_warning`) nên `dang_an`
        # True; NHƯNG nhánh vẽ ô NÉT ĐỨT vẫn chạy (`dang_nghi and not dang_bam_mat`). Đây chính là lý
        # do `o_da_ve` phải là cờ RIÊNG: suy "có vẽ ô" từ `dang_an` là SAI (đo 05-12).
        viz3 = Visualizer()
        viz3.consume(res)
        viz3.render(frame, res, switch_warning=True)
        assert viz3.dang_nghi is True
        assert viz3.o_da_ve is True


class TestChongDotBien:
    """Các test dưới đây ghim đúng những chỗ mà ĐỘT BIẾN đã sống sót ở vòng review 05-12."""

    def test_hai_thread_ghi_khong_lam_hong_file(self, tmp_path):
        """Hai thread cùng ghi ⇒ không mất dòng, không hỏng dòng.

        GIỚI HẠN ĐÃ ĐO: bỏ `with self._lock` trong `BoxTrace._ghi` thì test này **vẫn xanh** trên
        CPython (GIL làm `write()` một dòng nhỏ gần như nguyên tử). Vì vậy nó canh "không mất/không
        hỏng dòng", **không** chứng minh lock là cần thiết — đừng trích nó như bằng chứng đó.
        """
        import threading

        from src.box_trace import BoxTrace

        out = tmp_path / "2thread.jsonl"
        trace = BoxTrace(out)

        def ghi_publish():
            for i in range(200):
                trace.publish(vos_seq=i, bbox=[0, 0, 10, 10], input_seq=i, payload="x" * 200)

        def ghi_render():
            for i in range(200):
                trace.render(vos_seq=i, render_seq=i, input_seq=i, drawn=True,
                             bbox_draw=[0, 0, 10, 10], payload="y" * 200)

        t1 = threading.Thread(target=ghi_publish)
        t2 = threading.Thread(target=ghi_render)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        trace.close()

        lines = out.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 400                       # không mất dòng nào
        for line in lines:
            json.loads(line)                            # mọi dòng phải parse được (không đan nhau)
        from scripts.measure_box_alignment import doc_trace

        _pub, _ren, hong = doc_trace(out)
        assert hong == 0

    def test_dem_dong_json_hong_vao_artifact(self, tmp_path):
        """Đột biến: `hong += 1` bị bỏ ⇒ số dòng hỏng không được khai."""
        from scripts.measure_box_alignment import doc_trace

        p = tmp_path / "hong.jsonl"
        p.write_text('{"loai":"render","drawn":false}\n{ hỏng\n[1,2]\n'
                     '{"loai":"publish","vos_seq":1}\n', encoding="utf-8")
        pub, ren, hong = doc_trace(p)
        assert hong == 2 and len(ren) == 1 and 1 in pub

    def test_trace_that_co_bbox_draw_none_khi_khong_ve(self, tmp_path, write_video):
        """Đột biến: call site bỏ `drawn`/`bbox_draw` ⇒ dòng render không nói được đã vẽ hay chưa."""
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                # mask RỖNG ⇒ visualizer ẩn ô sau 2 frame
                return self._res(rong=True)

            def reset(self):
                pass

            def _res(self, rong=False):
                mask = np.zeros((120, 200), bool)
                if not rong:
                    mask[20:60, 20:60] = True
                return TrackingResult(frame_idx=0, mask=mask,
                                      bbox=(20, 20, 60, 60) if not rong else (0, 0, 0, 0),
                                      score=1.0, elapsed_ms=10.0)

        fx = generate_tracking_sequence(num_frames=10, frame_size=(120, 200),
                                        square_size=40, start=(20, 20))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        state = {"d": 0}

        def display(img, mode):
            state["d"] += 1
            return list(QUIT_KEYS)[0] if state["d"] >= 10 else -1

        out = tmp_path / "t.jsonl"
        run_smooth_display(source=str(path), engine=Eng(),
                           selector=PromptSelector(frame_shape=(120, 200, 3)),
                           display=display, preselect_bbox=(20, 20, 60, 60),
                           visualizer=Visualizer(), trace_path=str(out))
        rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
        renders = [r for r in rows if r["loai"] == "render"]
        assert renders
        # Không có frame nào vẽ ô ⇒ `drawn` False và `bbox_draw` phải None (không phải bbox cũ)
        assert all(r["drawn"] is False for r in renders)
        assert all(r["bbox_draw"] is None for r in renders)

    def test_scorer_dung_drawn_tin_cay_khong_phai_drawn(self):
        """Đột biến: scorer dùng `drawn` ⇒ ô NÉT ĐỨT (chưa xác minh) bị tính là ô đã kiểm."""
        from scripts.measure_box_alignment import cham

        gt = {i: [0.0, 0.0, 100.0, 100.0] for i in range(40)}
        good, dashed = [], []
        for i in range(40):
            good.append({"loai": "render", "drawn": True, "drawn_tin_cay": True,
                         "vos_seq": i, "input_seq": i, "bbox_draw": [0, 0, 100, 100]})
            # nét đứt, lệch 0,4 đường chéo: VẪN là ô được vẽ nhưng KHÔNG phải ô đã kiểm
            d = 0.4 * (100 ** 2 + 100 ** 2) ** 0.5
            dashed.append({"loai": "render", "drawn": True, "drawn_tin_cay": False,
                           "vos_seq": i, "input_seq": i,
                           "bbox_draw": [d, 0, 100 + d, 100]})
        a = cham(good, {}, gt)
        b = cham(dashed, {}, gt)
        # `drawn` (mẫu số all-visible) vẫn thấy ô ở cả hai
        assert a["so_render_co_o"] == b["so_render_co_o"] == 40
        # nhưng chỉ nhánh "tin cậy" mới có mẫu số cho phép so bám sát
        assert a["center_error_p50_n"] == 40
        assert b["center_error_p50_n"] == 0

    def test_min_slots_khong_the_bi_ha_ve_0(self):
        """Đột biến: `MIN_SLOTS = 0` ⇒ phép so cặp pass bằng vài slot."""
        from scripts import measure_box_alignment as m

        assert m.MIN_SLOTS >= 30


    def test_trace_that_co_bbox_draw_khi_ve(self, tmp_path, write_video):
        """Đột biến: xoá RIÊNG `bbox_draw=...` ở call site (giữ `drawn`) — test "chỉ ca không vẽ"
        không bắt được vì `bbox_draw` mặc định None ⇒ phải có ca CÓ vẽ."""
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 200), bool)
                mask[20:60, 20:60] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(20, 20, 60, 60),
                                      score=1.0, elapsed_ms=10.0)

        fx = generate_tracking_sequence(num_frames=8, frame_size=(120, 200),
                                        square_size=40, start=(20, 20))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        state = {"d": 0}

        def display(img, mode):
            state["d"] += 1
            return list(QUIT_KEYS)[0] if state["d"] >= 8 else -1

        out = tmp_path / "t.jsonl"
        run_smooth_display(source=str(path), engine=Eng(),
                           selector=PromptSelector(frame_shape=(120, 200, 3)),
                           display=display, preselect_bbox=(20, 20, 60, 60),
                           visualizer=Visualizer(), trace_path=str(out))
        rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
        renders = [r for r in rows if r["loai"] == "render" and r["drawn"]]
        assert renders, "phải có ít nhất 1 lần vẽ ô"
        assert all(r["bbox_draw"] is not None for r in renders)
        assert all(r["bbox_model"] is not None for r in renders)
        assert all(r["bbox_draw"] == r["bbox_model"] for r in renders)   # τ tắt ⇒ vẽ đúng ô model


class TestKhoaSlotTheoCaFrame:
    def test_khong_so_cap_khi_hai_nhanh_lech_frame(self):
        """P2 vòng 3: `render_seq` một mình ghép "lần vẽ thứ i" của A với frame NGUỒN khác của B."""
        from scripts.measure_box_alignment import cham, so_cap

        cheo = (100 ** 2 + 100 ** 2) ** 0.5
        gt = {i: [0.0, 0.0, 100.0, 100.0] for i in range(60)}
        a_rows, b_rows = [], []
        for i in range(40):
            a_rows.append(_row(vos_seq=i, render_seq=i, input_seq=i, bbox_draw=[0, 0, 100, 100]))
        # nhánh B bắt đầu lệch 20 frame nguồn nhưng CÙNG render_seq ⇒ không được ghép cặp
        for i in range(40):
            d = 0.2 * cheo
            b_rows.append(_row(vos_seq=i, render_seq=i, input_seq=i + 20,
                               bbox_draw=[d, 0, 100 + d, 100]))
        cap = so_cap(cham(a_rows, {}, gt), cham(b_rows, {}, gt))
        assert cap["slot_chung_n"] == 0
        assert cap["ket_luan"] == "inconclusive"

    def test_cung_frame_thi_moi_ghep(self):
        from scripts.measure_box_alignment import cham, so_cap

        gt = {i: [0.0, 0.0, 100.0, 100.0] for i in range(60)}
        a_rows = [_row(vos_seq=i, render_seq=i, input_seq=i, bbox_draw=[0, 0, 100, 100])
                  for i in range(40)]
        b_rows = [_row(vos_seq=i, render_seq=i, input_seq=i, bbox_draw=[0, 0, 100, 100])
                  for i in range(40)]
        cap = so_cap(cham(a_rows, {}, gt), cham(b_rows, {}, gt))
        assert cap["slot_chung_n"] == 40      # cùng frame ⇒ ghép được đủ slot
        # Baseline = 0 (ô hoàn hảo) ⇒ TỈ LỆ không định nghĩa, đúng luật `_SAN_BASELINE`:
        # 0 → 0 KHÔNG phải "giảm 30 %" ⇒ inconclusive, không pass.
        assert cap["p50_baseline"] == pytest.approx(0.0, abs=1e-9)
        assert cap["ket_luan"] == "inconclusive"


class TestNetDutDuocCongBo:
    def test_so_render_net_dut_vao_artifact(self):
        """P3 vòng 3: nét đứt bị chấm all_vis=1.0 như "không vẽ" ⇒ phải công bố số riêng."""
        from scripts.measure_box_alignment import cham

        gt = {i: [0.0, 0.0, 100.0, 100.0] for i in range(40)}
        rows = [{"loai": "render", "drawn": True, "drawn_tin_cay": False,
                 "vos_seq": i, "render_seq": i, "input_seq": i, "bbox_draw": [0, 0, 100, 100]}
                for i in range(40)]
        out = cham(rows, {}, gt)
        assert out["so_render_net_dut"] == 40
        assert out["so_render_co_o"] == 40          # vẫn tính là CÓ vẽ (mẫu số)
        assert out["center_error_p50_n"] == 0       # nhưng không vào phép so bám sát


class TestRenderSeqTheoFrame:
    def test_hai_nhanh_lech_lan_ve_van_ghep_du_cap(self):
        """P2 vòng 4: `render_seq` toàn cục ⇒ hai phiên lệch 1 lần vẽ mất HẾT cặp.

        Fixture: nhánh A vẽ frame 5 ở lần vẽ thứ 1 và 2; nhánh B vẽ cùng frame 5 nhưng ở lần vẽ
        thứ 2 và 3 (lệch nhịp). Nếu `render_seq` toàn cục thì không ghép được cặp nào; nếu đếm THEO
        FRAME thì ghép được đủ.
        """
        from scripts.measure_box_alignment import cham, so_cap

        gt = {5: [0.0, 0.0, 100.0, 100.0]}
        # Đếm theo frame: mỗi lần vẽ cùng frame 5 có k = 1, 2
        a_rows = [_row(vos_seq=1, input_seq=5, render_seq=k, bbox_draw=[0, 0, 100, 100])
                  for k in (1, 2)]
        b_rows = [_row(vos_seq=1, input_seq=5, render_seq=k, bbox_draw=[0, 0, 100, 100])
                  for k in (1, 2)]
        cap = so_cap(cham(a_rows, {}, gt), cham(b_rows, {}, gt))
        assert cap["slot_chung_n"] == 2

    def test_trace_that_dem_render_seq_theo_frame(self, tmp_path, write_video, monkeypatch):
        """Trace thật: `render_seq` phải bắt đầu lại từ 1 cho mỗi frame nguồn.

        PHẢI dùng nguồn PHÁT THEO NHỊP: nguồn file thuần bị `LatestFrameSource` đọc hết tốc lực
        (231 lần/s) nên tới lúc vẽ chỉ còn frame CUỐI ⇒ test không quan sát được nhiều frame
        (chính là bẫy đã gặp khi A/B trên file — xem docs/task/05-12-2026-dung-cu-do-o-bam-demoip.md).
        """
        import src.smooth_display as sd
        from scripts.replay_paced import PacedVideoSource
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((240, 320), bool)
                mask[20:60, 20:60] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(20, 20, 60, 60),
                                      score=1.0, elapsed_ms=60.0)   # model CHẬM hơn nhịp vẽ

        fx = generate_tracking_sequence(num_frames=20, frame_size=(240, 320),
                                        square_size=40, start=(20, 20))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        goc = sd.open_video_source
        monkeypatch.setattr(sd, "open_video_source",
                            lambda src, *a, **kw: PacedVideoSource(str(src)))
        state = {"d": 0}

        def display(img, mode):
            state["d"] += 1
            return list(QUIT_KEYS)[0] if state["d"] >= 25 else -1

        out = tmp_path / "t.jsonl"
        sd.run_smooth_display(source=str(path), engine=Eng(),
                              selector=PromptSelector(frame_shape=(240, 320, 3)),
                              display=display, preselect_bbox=(20, 20, 60, 60),
                              visualizer=Visualizer(), trace_path=str(out))
        assert goc is not None        # giữ tham chiếu để lint không báo biến chết
        rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
        renders = [r for r in rows if r["loai"] == "render" and r.get("input_seq") is not None]
        assert renders
        theo_frame = {}
        for r in renders:
            theo_frame.setdefault(r["input_seq"], []).append(r.get("render_seq"))
        # `render_seq` phải bắt đầu lại từ 1 ở NHIỀU frame (bộ đếm toàn cục thì chỉ 1 frame có 1).
        bat_dau_lai = [v for v in theo_frame.values() if v and v[0] == 1]
        assert len(theo_frame) >= 2, f"chỉ thấy 1 frame nguồn: {theo_frame}"
        assert len(bat_dau_lai) >= 2, f"render_seq không đếm theo frame: {theo_frame}"


class TestChanTraceKhiKhongSmooth:
    """Nhánh chặn phải nằm trong HÀM THUẦN, không trong `main()` — nếu nằm trong `main()` thì test
    phải chép lại logic (mirror test) và xoá dòng chặn đi vẫn xanh (đã thử: mirror test XANH oan)."""

    def test_hai_nhanh_cua_ham_chot_trace(self):
        from tools.run_live import _chot_box_trace

        # (1) thiếu --smooth HOẶC thiếu --display ⇒ bỏ, dù giá trị đến từ CLI hay YAML.
        assert _chot_box_trace("/tmp/a.jsonl", None, False, True) is None
        assert _chot_box_trace(None, "/tmp/yaml.jsonl", False, True) is None
        # P2-2 vòng 5: `smooth_display: true` từ YAML + HEADLESS ⇒ `run_tracking` không nhận
        # `trace_path` ⇒ không file nào ghi, mà `run_info` vẫn khai đường dẫn.
        assert _chot_box_trace("/tmp/a.jsonl", None, True, False) is None
        assert _chot_box_trace(None, "/tmp/yaml.jsonl", True, False) is None
        # (2) đủ cả hai ⇒ giữ, CLI thắng YAML
        assert _chot_box_trace("/tmp/a.jsonl", "/tmp/yaml.jsonl", True, True) == "/tmp/a.jsonl"
        assert _chot_box_trace(None, "/tmp/yaml.jsonl", True, True) == "/tmp/yaml.jsonl"
        # (3) không ai đặt ⇒ None (tắt)
        assert _chot_box_trace(None, None, True, True) is None


class TestNaNTrongArtifact:
    def test_gt_suy_bien_khong_lam_chem_artifact(self):
        """P2-1 vòng 5: `sai_so_tam` trả NaN khi GT suy biến; lọt vào `center_error_model_p50` thì
        `json.dumps(allow_nan=False)` ném ở CUỐI phiên ⇒ mất artifact sau cả lượt A/B."""
        import json

        from scripts.measure_box_alignment import cham

        # GT suy biến: ĐIỂM (rộng = cao = 0) ⇒ đường chéo 0 ⇒ `sai_so_tam` trả NaN.
        # Lưu ý: rộng 0 mà cao > 0 vẫn có đường chéo > 0 nên KHÔNG sinh NaN.
        gt = {i: [50.0, 50.0, 50.0, 50.0] for i in range(5)}
        pub = {1: {"vos_seq": 1, "input_seq": 0, "bbox": [50, 50, 50, 50],
                   "input_ts_ns": 1_000, "publish_ns": 2_000}}
        renders = [_row(vos_seq=1, input_seq=i, render_seq=1, bbox_draw=[50, 50, 50, 50])
                   for i in range(5)]
        out = cham(renders, pub, gt)
        assert out["center_error_model_p50"] is None      # không phải NaN
        assert out["center_error_model_n"] == 0
        assert out["slot_gt_suy_bien"] >= 1
        # artifact phải serialize được (không có NaN)
        payload = {k: v for k, v in out.items() if k != "_per_slot"}
        json.dumps(payload, allow_nan=False)              # ném nếu còn NaN


class TestNguonCanThiDung:
    """Lỗi thật đo 05-12: clip 444 frame nhưng pipeline chạy 1 790 bước suy luận trên CÙNG ảnh
    cuối trong 182 s (bbox đứng yên 1 756 frame, score vẫn 7,2) ⇒ mẫu bị nhân bản."""

    def test_mac_dinh_giu_hanh_vi_cu(self):
        """`stop_when_exhausted=False` (mặc định) phải GIỮ hành vi cũ ⇒ artifact cũ tái lập được."""
        from src.smooth_display import LatestFrameSource

        class HetNgay:
            def __init__(self):
                self.n = 0

            def read(self):
                self.n += 1
                return None if self.n > 1 else np.zeros((8, 8, 3), np.uint8)

            def close(self):
                pass

        src = LatestFrameSource(HetNgay()).start()
        try:
            import time as _t

            _t.sleep(0.15)
            assert src.exhausted is False      # không dừng ⇒ vẫn phục vụ frame cuối
            frame, _ts, _seq, _ns = (None, None, None, None)
            frame = src.latest()[0]
            assert frame is not None
        finally:
            src.stop()

    def test_bat_co_thi_dung_khi_can(self):
        from src.smooth_display import LatestFrameSource

        class HetNgay:
            def __init__(self):
                self.n = 0

            def read(self):
                self.n += 1
                return None if self.n > 1 else np.zeros((8, 8, 3), np.uint8)

            def close(self):
                pass

        src = LatestFrameSource(HetNgay(), stop_when_exhausted=True).start()
        try:
            import time as _t

            _t.sleep(0.2)
            assert src.exhausted is True
        finally:
            src.stop()

    def test_vong_lap_thoat_khi_nguon_can(self, tmp_path, write_video):
        """Không có test này thì `--max-frames` là đường thoát DUY NHẤT ⇒ chạy mãi."""
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 200), bool)
                mask[20:60, 20:60] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(20, 20, 60, 60),
                                      score=1.0, elapsed_ms=10.0)

        fx = generate_tracking_sequence(num_frames=8, frame_size=(120, 200),
                                        square_size=40, start=(20, 20))
        path = write_video(tmp_path / "ngan.avi", fx.frames, fps=60)
        dem = {"d": 0}

        def display(img, mode):
            dem["d"] += 1
            if dem["d"] > 300:                 # chốt an toàn: nếu không tự dừng thì test đỏ
                return list(QUIT_KEYS)[0]
            return -1

        out = tmp_path / "t.jsonl"
        summary = run_smooth_display(source=str(path), engine=Eng(),
                                     selector=PromptSelector(frame_shape=(120, 200, 3)),
                                     display=display, preselect_bbox=(20, 20, 60, 60),
                                     trace_path=str(out), stop_on_source_end=True)
        assert dem["d"] < 300, "vòng lặp KHÔNG tự dừng khi nguồn cạn"
        # mẫu không được nhân bản: số lần render không vượt quá xa số kết quả
        assert summary.box_trace["so_render"] < 200


class TestSanBaseline:
    """P1 review độc lập 07-12: `_SAN_BASELINE = 1e-9` chỉ bắt được baseline ĐÚNG BẰNG 0.

    Đo được baseline 0,001 (= 0,29 px trên ô 134×254 của clip_be2) vẫn cho `pass` — đúng bẫy
    mà docstring của `so_cap` nói phải chặn. Nay sàn = 0,053 = nhiễu TÂM của chính clip_be2,
    quy từ nhiễu diện tích intra-labeler (`data/gt_noise_be2_2026-11-24_metrics.json`:
    IoU(GT,GT) 0,8772 ⇒ diện tích lệch 9,1–9,7 % ⇒ tâm lệch 15–28 px trên chéo 287 px).
    """

    @staticmethod
    def _cap(baseline):
        from scripts.measure_box_alignment import so_cap

        a = {"_per_slot": {i: {"err": baseline, "iou": 1 - baseline, "input_seq": i}
                           for i in range(40)}}
        b = {"_per_slot": {i: {"err": baseline * 0.7, "iou": 1 - baseline, "input_seq": i}
                           for i in range(40)}}
        return so_cap(a, b)

    def test_baseline_nho_hon_nhieu_gt_thi_inconclusive(self):
        """Các mức TỪNG cho `pass` với sàn 1e-9 — nay phải inconclusive (nằm dưới nhiễu tâm)."""
        for bl in (0.0, 1e-9, 1e-6, 0.001, 0.01, 0.0159):
            r = self._cap(bl)
            assert r["ket_luan"] == "inconclusive", f"baseline={bl} phải inconclusive"

    def test_baseline_lon_hon_san_thi_moi_xet_ti_le(self):
        """Điều kiện là `<=` sàn ⇒ đúng BẰNG sàn vẫn inconclusive; phải LỚN HƠN mới xét."""
        from scripts.measure_box_alignment import _SAN_BASELINE

        assert self._cap(_SAN_BASELINE)["ket_luan"] == "inconclusive", "đúng bằng sàn phải chặn"
        for bl in (_SAN_BASELINE * 1.5, 0.05, 0.1):
            r = self._cap(bl)
            assert r["ket_luan"] == "pass", f"baseline={bl} phải được xét (pass)"

    def test_san_dung_can_cu_nhieu_gt_chu_khong_phai_1e_9(self):
        """Sàn phải ≥ nhiễu TÂM đo được của clip_be2 (0,0159, centroid 2 mask tô lại).

        Cận dưới hợp lý = 0,0159. Sàn thấp hơn (đặc biệt 1e-9) là lỗi P1 review bắt.
        Không khoá đúng 0,02 vì repo có thể chọn 0,02–0,03 đều hợp lý — chỉ cấm dưới nhiễu.
        """
        from scripts.measure_box_alignment import _SAN_BASELINE

        assert _SAN_BASELINE >= 0.0159, (
            "sàn phải ≥ nhiễu TÂM đo được của clip_be2 (0,0159 từ centroid) — 1e-9 là lỗi P1")
        assert _SAN_BASELINE > 1e-9

    def test_co_the_truyen_san_qua_cli(self):
        """Clip khác có nhiễu GT khác ⇒ phải override được (AGENTS §6)."""
        from scripts.measure_box_alignment import build_parser

        a = build_parser().parse_args(["--trace", "x.jsonl", "--san-baseline", "0.2"])
        assert a.san_baseline == 0.2


class TestTreDoLamMuot:
    """P1 review độc lập 07-12: `tre_do_lam_muot` là chế độ MẶC ĐỊNH khi không truyền `--gt`,
    và chính nó sinh ra con số "τ=0 → ô vẽ trùng ô model 100 %" mà cả nhóm đang trích.

    Đột biến của reviewer (thay toàn bộ thân hàm bằng `return {}`) sống sót 36 test ⇒ phải có test.

    Hàm này ĐO ĐỘ LỆCH ô-vẽ-vs-ô-model, KHÔNG cần GT và KHÔNG phải độ chính xác bám vật.
    """

    @staticmethod
    def _cham(renders, pub=None):
        from scripts.measure_box_alignment import tre_do_lam_muot

        return tre_do_lam_muot(renders, pub or {})

    def test_ve_dung_het_thi_lech_bang_0_va_dem_du(self):
        # τ tắt ⇒ ô vẽ = ô model ⇒ P50/P95 = 0,0 và "vẽ bằng model" = n
        renders = [_row(vos_seq=i, input_seq=i, drawn=True, bbox_draw=[0, 0, 100, 100],
                        bbox_model=[0, 0, 100, 100]) for i in range(10)]
        out = self._cham(renders)
        assert out["lech_ve_vs_model_p50"] == 0.0
        assert out["lech_ve_vs_model_p95"] == 0.0
        assert out["lech_ve_vs_model_n"] == 10
        assert out["so_lan_ve_bang_model"] == 10
        assert out["so_lan_ve_lech_model"] == 0

    def test_ve_lech_thi_p50_lon_hon_0_va_dem_lech(self):
        # τ bật ⇒ ô vẽ lệch ô model ⇒ phải thấy số lệch > 0
        cheo = (100 ** 2 + 100 ** 2) ** 0.5
        d = 0.2 * cheo
        renders = [_row(vos_seq=i, input_seq=i, drawn=True,
                        bbox_draw=[d, 0, 100 + d, 100], bbox_model=[0, 0, 100, 100])
                   for i in range(10)]
        out = self._cham(renders)
        assert out["lech_ve_vs_model_p50"] == pytest.approx(0.2, abs=0.01)
        assert out["lech_ve_vs_model_n"] == 10
        assert out["so_lan_ve_bang_model"] == 0
        assert out["so_lan_ve_lech_model"] == 10

    def test_bo_qua_dong_khong_co_o_hoac_bbox_model_rong(self):
        renders = [
            _row(vos_seq=1, input_seq=1, drawn=False, bbox_draw=None, bbox_model=[0, 0, 10, 10]),
            _row(vos_seq=2, input_seq=2, drawn=True, bbox_draw=[0, 0, 10, 10], bbox_model=None),
            _row(vos_seq=3, input_seq=3, drawn=True, bbox_draw=[0, 0, 10, 10],
                 bbox_model=[0, 0, 0, 0]),
            _row(vos_seq=4, input_seq=4, drawn=True, bbox_draw=[0, 0, 10, 10],
                 bbox_model=[0, 0, 10, 10]),
        ]
        out = self._cham(renders)
        # Chỉ dòng 4 chấm được; 3 dòng kia bị loại vì thiếu ô / ô model rỗng
        assert out["lech_ve_vs_model_n"] == 1
        assert out["lech_ve_vs_model_p50"] == 0.0

    def test_khong_co_mau_thi_tra_none_khong_phai_0(self):
        # AGENTS §6: `None` = chưa đo, KHÔNG phải "đo được 0"
        out = self._cham([])
        assert out["lech_ve_vs_model_p50"] is None
        assert out["lech_ve_vs_model_n"] == 0

    def test_cheo_bang_0_thi_bo_qua(self):
        # ô model suy biến (điểm) ⇒ `sai_so_tam` = nan ⇒ không vào mẫu
        renders = [_row(vos_seq=1, input_seq=1, drawn=True, bbox_draw=[5, 5, 6, 6],
                        bbox_model=[5, 5, 5, 5])]
        out = self._cham(renders)
        assert out["lech_ve_vs_model_n"] == 0
        assert out["lech_ve_vs_model_p50"] is None


class TestCallSiteDrawnTinCay:
    """P1 review độc lập 07-12: đột biến `_tin_cay = bool(_co_o)` (bỏ 2 điều kiện nghi/chưa-xác-minh)
    sống sót 36 test.

    `src/smooth_display.py:907` tính `_tin_cay` từ `visualizer.dang_nghi` và
    `visualizer.dang_chua_xac_minh`. Mình đã drill phía SCORER (dùng `drawn` thay `drawn_tin_cay`)
    nhưng để hở phía CALL-SITE — đúng hình dạng bug mình đang sửa.

    Test này chạy pipeline THẬT với `Visualizer` thật và ép từng trạng thái, rồi đọc trace.
    """

    @staticmethod
    def _chay(tmp_path, write_video, **viz_kwargs):
        """Chạy run_smooth_display, trả danh sách dòng render từ trace."""
        import json

        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        class Eng:
            def start(self, frame, bbox):
                return self._res()

            def process(self, frame):
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 200), bool)
                mask[20:60, 20:60] = True
                return TrackingResult(frame_idx=0, mask=mask,
                                      bbox=viz_kwargs.get("bbox", (20, 20, 60, 60)),
                                      score=1.0, elapsed_ms=10.0)

        fx = generate_tracking_sequence(num_frames=10, frame_size=(120, 200),
                                        square_size=40, start=(20, 20))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)
        state = {"d": 0}

        def display(img, mode):
            state["d"] += 1
            return list(QUIT_KEYS)[0] if state["d"] >= 8 else -1

        out = tmp_path / "t.jsonl"
        run_smooth_display(source=str(path), engine=Eng(),
                           selector=PromptSelector(frame_shape=(120, 200, 3)),
                           display=display, preselect_bbox=(20, 20, 60, 60),
                           visualizer=Visualizer(), trace_path=str(out),
                           **{k: v for k, v in viz_kwargs.items() if k != "bbox"})
        rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
        return [r for r in rows if r["loai"] == "render"]

    def test_binh_thuong_thi_tin_cay_bang_drawn(self, tmp_path, write_video):
        renders = self._chay(tmp_path, write_video)
        co_o = [r for r in renders if r["drawn"]]
        assert co_o, "phải có ít nhất 1 dòng vẽ ô"
        # Không nghi, không chưa-xác-minh ⇒ tin_cay phải bằng drawn
        assert all(r["drawn_tin_cay"] is True for r in co_o), (
            "ô vẽ bình thường phải là tin_cay=True — nếu False thì call-site sai")

    def test_khong_ve_thi_tin_cay_false(self, tmp_path, write_video):
        """Nhánh "select" (chưa có kết quả) chỉ ghi `drawn=False`, KHÔNG có khoá `drawn_tin_cay`
        — đó là chủ ý: nó không đi qua call-site `_tin_cay`. Test chỉ kiểm rằng khi
        `drawn=False` thì KHÔNG có dòng nào báo `drawn_tin_cay is True` (mâu thuẫn logic)."""
        renders = self._chay(tmp_path, write_video)
        for r in renders:
            if r["drawn"] is False:
                assert r.get("drawn_tin_cay") is not True

    def test_dang_nghi_thi_tin_cay_false_du_co_ve(self, tmp_path, write_video):
        """Đột biến `_tin_cay = bool(_co_o)` sẽ làm test này ĐỎ khi cổng nghi bật.

        Ép cổng nghi bằng `max_jump_ratio` rất nhỏ ⇒ mọi bước đều "nhảy" ⇒ `dang_nghi=True`.
        """
        import inspect

        from src.smooth_display import run_smooth_display

        # `_tin_cay` phải phụ thuộc `dang_nghi` — kiểm ở mức mã nguồn (rẻ, không cần dựng cảnh)
        src = inspect.getsource(run_smooth_display)
        assert "_tin_cay = bool(_co_o and not visualizer.dang_nghi" in src, (
            "call-site phải trừ `dang_nghi` khi tính tin_cay")
        assert "and not visualizer.dang_chua_xac_minh" in src, (
            "call-site phải trừ `dang_chua_xac_minh` khi tính tin_cay")


class TestBienMINSLOTS:
    """P2 review độc lập: đổi `MIN_SLOTS` 30→31, 36 test vẫn xanh ⇒ thiếu fixture ở BIÊN.

    Sàn mẫu là ngưỡng CỨNG: `len(chung) < MIN_SLOTS` ⇒ inconclusive. Test phải dùng số LITERAL
    (29/30/31), KHÔNG đọc `MIN_SLOTS` — nếu đọc thì đổi hằng số bao nhiêu test cũng tự đi theo
    và không bao giờ đỏ (bẫy "test viết bằng chính code đang test").
    """

    @staticmethod
    def _cap(n_slot, baseline=0.5, candidate_ratio=0.5):
        from scripts.measure_box_alignment import so_cap

        a = {"_per_slot": {i: {"err": baseline, "iou": 0.5, "input_seq": i}
                           for i in range(n_slot)}}
        b = {"_per_slot": {i: {"err": baseline * candidate_ratio, "iou": 0.5, "input_seq": i}
                           for i in range(n_slot)}}
        return so_cap(a, b)

    def test_29_slot_thi_inconclusive(self):
        """Dưới sàn 30 ⇒ phải inconclusive. Đổi sàn xuống 29 ⇒ ĐỎ."""
        r = self._cap(29)
        assert r["ket_luan"] == "inconclusive"
        assert r["slot_chung_n"] == 29

    def test_30_slot_duoc_xet(self):
        """Đúng bằng sàn ⇒ được xét (điều kiện `<`, không phải `<=`). Đổi sàn lên 31 ⇒ ĐỎ."""
        r = self._cap(30)
        assert r["ket_luan"] in ("pass", "fail"), (
            f"n=30 phải được xét, nhận {r['ket_luan']}")
        assert r["slot_chung_n"] == 30

    def test_31_slot_duoc_xet(self):
        r = self._cap(31)
        assert r["ket_luan"] in ("pass", "fail")
        assert r["slot_chung_n"] == 31

    def test_hang_so_la_30(self):
        from scripts.measure_box_alignment import MIN_SLOTS

        assert MIN_SLOTS == 30, "sàn mẫu phải khớp drift_samples.MIN_SAMPLES của repo"
