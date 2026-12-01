import pytest
class TestLaNguonLive:
    """Ticket #44 — `--record` chỉ giữ nhịp THỜI GIAN THỰC cho nguồn LIVE, không cho file."""

    def test_webcam_va_url_la_live(self):
        from tools.run_live import _la_nguon_live

        assert _la_nguon_live(0) is True
        assert _la_nguon_live("0") is True
        assert _la_nguon_live("rtsp://cam/x") is True
        assert _la_nguon_live("http://172.19.176.1:8090/snapshot.jpg") is True
        assert _la_nguon_live("https://host/video") is True

    def test_file_va_thu_muc_khong_phai_live(self):
        from tools.run_live import _la_nguon_live

        assert _la_nguon_live("data/binh1.mp4") is False
        assert _la_nguon_live("clip.avi") is False

    def test_khong_co_source_thi_khong_live(self):
        """Stub `args` không khai `source` (test cũ) ⇒ mặc định KHÔNG live, không được ném."""
        from tools.run_live import _la_nguon_live

        assert _la_nguon_live(None) is False


class TestCuaCongNghiDaGhiThat:
    """Provenance của cổng nghi phải là biến ĐIỀU KHIỂN THẬT, không phải hằng số trông giống biến.

    Review độc lập 24-11 (P1): `run_info` ghi `settle_steps: 8` cho mọi phiên (84 file) trong khi
    **không tồn tại cờ nào** điều khiển nó ⇒ trường đó trông như knob nhưng là hằng số. Thêm nữa
    ngưỡng `max_jump_ratio = 0,25×đường chéo` phụ thuộc KÍCH THƯỚC KHUNG mà không file nào ghi
    khung ⇒ phiên 1280×720 bị replay bằng trần 200 px (đúng phải 367 px) trong im lặng.
    """

    def test_co_co_dong_lenh_settle_va_max_jump(self):
        from tools.run_live import build_parser

        a = build_parser().parse_args(["--source", "0", "--settle-steps", "3",
                                       "--max-jump-ratio", "0.3"])
        assert a.settle_steps == 3
        assert a.max_jump_ratio == 0.3
        mac_dinh = build_parser().parse_args(["--source", "0"])
        assert mac_dinh.settle_steps is None      # None = dùng mặc định của IdentityWatch
        assert mac_dinh.max_jump_ratio is None

    def test_settle_steps_doc_tu_args(self):
        from types import SimpleNamespace

        from src.identity_guard import DEFAULT_SETTLE_STEPS
        from tools.run_live import _settle_steps

        assert _settle_steps(SimpleNamespace(settle_steps=2)) == 2
        assert _settle_steps(SimpleNamespace(settle_steps=None)) == DEFAULT_SETTLE_STEPS
        assert _settle_steps(SimpleNamespace()) == DEFAULT_SETTLE_STEPS

    def test_settle_steps_0_va_am_khong_bi_nuot(self):
        """P1-1 của review: `0` là giá trị HỢP LỆ (TẮT cổng), `x or default` cũ nuốt thành 8."""
        from types import SimpleNamespace

        from tools.run_live import _settle_steps

        assert _settle_steps(SimpleNamespace(settle_steps=0)) == 0
        assert _settle_steps(SimpleNamespace(settle_steps=-3)) == 0

    def test_headless_KHONG_ghi_co_khi_nguoi_dung_truyen(self):
        """P2-A: `./run video --settle-steps 3` đi headless (không dựng cổng) ⇒ run_info phải là None."""
        from types import SimpleNamespace

        from tools.run_live import _max_jump_ratio, _settle_steps

        a = SimpleNamespace(settle_steps=3, max_jump_ratio=0.4, _co_cong_nghi=False)
        assert _settle_steps(a) is None
        assert _max_jump_ratio(a) is None

    def test_max_jump_ratio_ghi_dung_gia_tri_mac_dinh(self):
        from types import SimpleNamespace

        from src.identity_guard import DEFAULT_MAX_JUMP_RATIO
        from tools.run_live import _max_jump_ratio

        assert _max_jump_ratio(SimpleNamespace(max_jump_ratio=None)) == DEFAULT_MAX_JUMP_RATIO
        assert _max_jump_ratio(SimpleNamespace(max_jump_ratio=0.3)) == 0.3

    def test_watch_nhan_settle_va_max_jump_qua_kwarg(self):
        """Hai cờ phải ĐI ĐẾN cổng thật (không chỉ vào run_info)."""
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(settle_steps=2, max_jump_ratio=0.3)
        assert w.settle_steps == 2
        assert w.max_jump_ratio == 0.3


class TestCoCongNghiDuocTruyenTuRunLive:
    """Khoá dây nối CUỐI: `run_live._run_display` phải truyền 2 cờ xuống runner.

    Review độc lập 24-11 (P1-3): đột biến "xoá dòng `settle_steps=_settle_steps(args)` /
    `max_jump_ratio=args.max_jump_ratio` trong `run_live.py`" vẫn xanh vì mọi test chỉ chạm hàm thuần.
    Cách bắt: gọi `_run_display` với runner bị stub và kiểm kwargs nhận được.
    """

    @pytest.mark.parametrize("smooth", [True, False])
    def test_hai_co_toi_runner(self, monkeypatch, smooth):
        import types

        import cv2

        from tools import run_live

        nhan = {}

        from src.live_pipeline import InteractiveSummary

        def fake_smooth(**kw):
            nhan.update(kw)
            return InteractiveSummary()

        def fake_interactive(**kw):
            nhan.update(kw)
            return InteractiveSummary()

        monkeypatch.setattr(run_live, "run_smooth_display", fake_smooth)
        monkeypatch.setattr(run_live, "run_interactive", fake_interactive)
        monkeypatch.setattr(cv2, "namedWindow", lambda *a, **k: None)
        monkeypatch.setattr(cv2, "setMouseCallback", lambda *a, **k: None)
        monkeypatch.setattr(run_live, "_window_closed", lambda *a, **k: False)
        monkeypatch.setattr(run_live, "_make_visualizer", lambda args: None)
        monkeypatch.setattr(run_live, "_make_metrics", lambda args: None)
        monkeypatch.setattr(run_live, "_make_reid_session", lambda engine, args: None)
        monkeypatch.setattr(run_live, "_load_bbox", lambda args, first_frame=None: None)

        args = run_live.build_parser().parse_args(
            ["--source", "x", "--settle-steps", "3", "--max-jump-ratio", "0.4",
             # ticket #58: `round_trip_steps` cũng phải xuống CẢ HAI runner. Trước đây nhánh
             # `--display` (không `--smooth`) nuốt cờ này im lặng trong khi `run_info` ghi 0.
             "--round-trip-steps", "0"])
        args.smooth = smooth
        args.metrics_csv = args.metrics_summary = None
        args._metrics = None
        run_live._run_display(engine=types.SimpleNamespace(), args=args)

        assert nhan.get("settle_steps") == 3
        assert nhan.get("max_jump_ratio") == 0.4
        assert nhan.get("round_trip_steps") == 0, (
            "gỡ `round_trip_steps` khỏi `_co_cho_run_interactive` (hoặc khỏi lời gọi runner) thì "
            "kwargs không còn khoá này ⇒ `--round-trip-steps 0` bị nuốt mà test khác vẫn xanh")


class TestForwardCoCongNghiChoRunInteractive:
    """Ticket #58 — hàm THUẦN `_co_cho_run_interactive` là chỗ canh dòng forward.

    Vì sao cần cả lớp này lẫn `TestCoCongNghiDuocTruyenTuRunLive`: lớp kia chứng minh **đường dây**
    (gọi thật `_run_display` với cv2 stub, nên nó bắt được cả việc xoá `**_co_cho_run_interactive`),
    còn lớp này chốt **giá trị** ở cả 3 trạng thái mà không phải stub OpenCV — nhanh và đọc được ý.
    """

    def _args(self, *extra):
        from tools.run_live import build_parser

        return build_parser().parse_args(["--source", "0", *extra])

    def test_mac_dinh_la_2(self):
        from tools.run_live import _co_cho_run_interactive

        assert _co_cho_run_interactive(self._args())["round_trip_steps"] == 2

    def test_so_0_khong_bi_nuot(self):
        from tools.run_live import _co_cho_run_interactive

        assert _co_cho_run_interactive(self._args("--round-trip-steps", "0"))[
            "round_trip_steps"] == 0

    def test_headless_tra_none_chu_khong_tra_2(self):
        """Đường KHÔNG dựng `IdentityWatch` ⇒ `None` (chưa có cổng), không phải "mặc định 2"."""
        from tools.run_live import _co_cho_run_interactive

        a = self._args()
        a._co_cong_nghi = False
        assert _co_cho_run_interactive(a)["round_trip_steps"] is None

    def test_ba_co_con_lai_van_di_cung(self):
        """Đừng để việc tách hàm làm rơi cờ khác (đây là lý do test gọi cả 4 khoá)."""
        from tools.run_live import _co_cho_run_interactive

        kw = _co_cho_run_interactive(self._args("--settle-steps", "5",
                                                "--lost-reset-streak", "0",
                                                "--max-jump-ratio", "0.3"))
        assert kw == {"settle_steps": 5, "lost_reset_streak": 0, "max_jump_ratio": 0.3,
                      "round_trip_steps": 2}


class TestCoModelOverride:
    """`--model-override k=v`: ép kiểu đúng, khoá lạ ⇒ SystemExit (không để hydra bỏ qua im lặng)."""

    def test_ep_kieu_va_lap_lai(self):
        from tools.run_live import _model_overrides, build_parser

        a = build_parser().parse_args([
            "--source", "x",
            "--model-override", "kf_score_weight=0.5",
            "--model-override", "samurai_mode=false",
            "--model-override", "stable_frames_threshold=8"])
        assert _model_overrides(a) == {"kf_score_weight": 0.5, "samurai_mode": False,
                                       "stable_frames_threshold": 8}

    def test_khoa_la_bi_chan(self):
        import pytest

        from tools.run_live import _model_overrides, build_parser

        a = build_parser().parse_args(["--source", "x", "--model-override", "kf_scor=0.5"])
        with pytest.raises(SystemExit, match="không hợp lệ"):
            _model_overrides(a)

    def test_sai_dinh_dang_bi_chan(self):
        import pytest

        from tools.run_live import _model_overrides, build_parser

        a = build_parser().parse_args(["--source", "x", "--model-override", "kf_score_weight"])
        with pytest.raises(SystemExit, match="KEY=VALUE"):
            _model_overrides(a)


class TestLostResetStreak:
    """24-11: `--lost-reset-streak` (vắng >= N bước = vật rời khung) phải đi đủ đường như

    `--settle-steps` — có cờ THẬT (không ghi `run_info` một giá trị không cờ nào đổi được, đúng lỗi
    P1 review 24-11), `0` là giá trị hợp lệ (tái lập hành vi trước 24-11), headless ghi `None`.
    """

    def test_mac_dinh_va_co_cli(self):
        from tools.run_live import build_parser, _lost_reset_streak

        mac_dinh = build_parser().parse_args(["--source", "0"])
        assert mac_dinh.lost_reset_streak is None
        from src.identity_guard import DEFAULT_LOST_RESET_STREAK

        assert _lost_reset_streak(mac_dinh) == DEFAULT_LOST_RESET_STREAK
        a = build_parser().parse_args(["--source", "0", "--lost-reset-streak", "5"])
        assert _lost_reset_streak(a) == 5

    def test_0_va_am_khong_bi_nuot(self):
        from types import SimpleNamespace

        from tools.run_live import _lost_reset_streak

        assert _lost_reset_streak(SimpleNamespace(lost_reset_streak=0)) == 0
        assert _lost_reset_streak(SimpleNamespace(lost_reset_streak=-2)) == 0

    def test_headless_ghi_none(self):
        from types import SimpleNamespace

        from tools.run_live import _lost_reset_streak

        assert _lost_reset_streak(SimpleNamespace(lost_reset_streak=3, _co_cong_nghi=False)) is None


class TestBoxSmoothRunInfo:
    """25-11 (P2 review độc lập): `--box-smooth-tau-ms` ĐỔI thứ người xem thấy (ô vẽ ra mượt hơn)

    nhưng KHÔNG đổi `result.bbox` ⇒ thiếu trường trong `run_info` thì hai phiên trông khác nhau mà
    artifact y hệt, và video dự phòng không tái lập được đúng cấu hình hiển thị.
    """

    def test_co_cli_va_mac_dinh_none(self):
        from tools.run_live import build_parser

        mac_dinh = build_parser().parse_args(["--source", "0"])
        assert mac_dinh.box_smooth_tau_ms is None, "mặc định phải TẮT (artifact cũ tái lập được)"
        a = build_parser().parse_args(["--source", "0", "--box-smooth-tau-ms", "125"])
        assert a.box_smooth_tau_ms == 125.0

    def test_di_den_smooth_display(self, monkeypatch):
        """Cờ phải đi tới `run_smooth_display` (không chỉ nằm trong `run_info`)."""
        import inspect

        from src.smooth_display import run_smooth_display

        assert "box_smooth_tau_ms" in inspect.signature(run_smooth_display).parameters

    def test_headless_ghi_none(self):
        """Headless (không `--smooth`) ⇒ `None`: không có khái niệm "ô vẽ ra"."""
        from tools.run_live import build_parser

        a = build_parser().parse_args(["--source", "0", "--box-smooth-tau-ms", "125"])
        assert a.smooth is False
        # cùng biểu thức mà `_write_run_info` dùng
        assert (getattr(a, "box_smooth_tau_ms", None) if getattr(a, "smooth", False) else None) is None
        b = build_parser().parse_args(["--source", "0", "--smooth", "--box-smooth-tau-ms", "125"])
        assert (getattr(b, "box_smooth_tau_ms", None) if b.smooth else None) == 125.0


class TestRoundTripSteps:
    """28-11 (review độc lập, P2): `_round_trip_steps` thiếu guard `_co_cong_nghi` ⇒ phiên headless
    (`./run video`) ghi `run_info.round_trip_steps: 2` — khai một cổng CHƯA TỪNG CHẠY, đúng lớp lỗi
    `_settle_steps` đã sửa ngày 24-11. Đường `--display` (không `--smooth`) cũng từng không được
    forward cờ xuống `run_interactive` ⇒ `--round-trip-steps 0` bị nuốt im lặng.
    """

    def test_mac_dinh_va_0_khong_bi_nuot(self):
        from types import SimpleNamespace

        from src.identity_guard import DEFAULT_ROUND_TRIP_STEPS
        from tools.run_live import _round_trip_steps

        assert _round_trip_steps(SimpleNamespace()) == DEFAULT_ROUND_TRIP_STEPS == 2
        assert _round_trip_steps(SimpleNamespace(round_trip_steps=None)) == DEFAULT_ROUND_TRIP_STEPS
        assert _round_trip_steps(SimpleNamespace(round_trip_steps=0)) == 0
        assert _round_trip_steps(SimpleNamespace(round_trip_steps=-1)) == 0

    def test_headless_ghi_none(self):
        """Headless KHÔNG dựng `IdentityWatch` ⇒ `None` (chưa chạy), không phải 2 (đã chạy)."""
        from types import SimpleNamespace

        from tools.run_live import _round_trip_steps

        a = SimpleNamespace(round_trip_steps=0, _co_cong_nghi=False)
        assert _round_trip_steps(a) is None


class TestCanhBaoCoBiNuot:
    """Ô nghiệm thu plan 28-11 (Chọn 2): cờ cổng nghi mà đường đang chạy KHÔNG dùng phải được KHAI.

    `run_info` ghi `null` là provenance đúng, nhưng người chạy gõ `--tu-do 17` trên `--display`
    (không `--smooth`) rồi thấy nghi không tự hết mà không có dòng nào nói vì sao — đó là im lặng,
    đúng thứ đã đẻ ra 5 vòng đính chính số của cổng. Mẫu câu đã có sẵn cho `--cong-mat`.
    """

    def test_tu_do_tren_display_bi_bo_VA_co_canh_bao(self, capsys):
        from tools.run_live import _canh_bao_co_bi_nuot, _tu_ve_do_steps, build_parser

        a = build_parser().parse_args(["--source", "0", "--display", "--tu-do", "17"])
        assert a.smooth is False
        # `run_info` phải ghi None (KHÔNG phải 0): đường `--display` không dựng luật tự về.
        assert _tu_ve_do_steps(a) is None
        _canh_bao_co_bi_nuot(a, "display")
        out = capsys.readouterr().out
        assert "CẢNH BÁO" in out
        assert "--tu-do 17" in out
        assert "--smooth" in out

    def test_tu_do_tren_smooth_khong_canh_bao(self, capsys):
        from tools.run_live import _canh_bao_co_bi_nuot, _tu_ve_do_steps, build_parser

        a = build_parser().parse_args(["--source", "0", "--smooth", "--tu-do", "17"])
        assert _tu_ve_do_steps(a) == 17
        _canh_bao_co_bi_nuot(a, "smooth")
        assert capsys.readouterr().out == "", "đường dùng cờ thì không được cảnh báo"

    def test_headless_canh_bao_tung_co_cong(self, capsys):
        from tools.run_live import _canh_bao_co_bi_nuot, build_parser

        a = build_parser().parse_args(["--source", "0", "--settle-steps", "0",
                                       "--lost-reset-streak", "0", "--round-trip-steps", "0"])
        _canh_bao_co_bi_nuot(a, "headless")
        out = capsys.readouterr().out
        for ten in ("--settle-steps 0", "--lost-reset-streak 0", "--round-trip-steps 0"):
            assert ten in out, ten
        assert "headless" in out

    def test_tu_do_tren_headless_khuyen_dung_duong(self, capsys):
        """`smooth_display: true` từ YAML + headless ⇒ câu khuyên phải nói HEADLESS, không phải `--smooth`.

        Review độc lập 28-11 (P2): trong đúng ca đó `args.smooth` ĐÃ True ⇒ khuyên "thêm --smooth" là
        khuyên điều không cứu được; thứ đang thiếu là `--display`.
        """
        from tools.run_live import _canh_bao_co_bi_nuot, build_parser

        a = build_parser().parse_args(["--source", "0", "--smooth", "--tu-do", "17"])
        assert a.smooth is True
        _canh_bao_co_bi_nuot(a, "headless")
        out = capsys.readouterr().out
        assert "headless" in out
        assert "chỉ có tác dụng khi có --smooth" not in out

    def test_cong_mat_va_box_smooth_cung_duoc_khai_tren_headless(self, capsys):
        """`--cong-mat` là cờ của chính việc 28-11 mà trước đó vẫn bị nuốt im lặng (review độc lập, P2)."""
        from tools.run_live import _canh_bao_co_bi_nuot, build_parser

        a = build_parser().parse_args(["--source", "0", "--cong-mat",
                                       "--box-smooth-tau-ms", "125"])
        _canh_bao_co_bi_nuot(a, "headless")
        out = capsys.readouterr().out
        assert "--cong-mat" in out
        assert "--box-smooth-tau-ms" in out
        # Cờ boolean KHÔNG in kèm giá trị: copy `--cong-mat True` vào lệnh là argparse báo lỗi
        # "unrecognized arguments: True" (review vòng 4, P3).
        assert "--cong-mat True" not in out

    def test_box_smooth_tren_display_cung_duoc_khai(self, capsys):
        """`--box-smooth-tau-ms` trên `--display` (không `--smooth`) cũng bị nuốt (review vòng 4, P2)."""
        from tools.run_live import _canh_bao_co_bi_nuot, build_parser

        a = build_parser().parse_args(["--source", "0", "--display",
                                       "--box-smooth-tau-ms", "125"])
        assert a.smooth is False
        _canh_bao_co_bi_nuot(a, "display")
        out = capsys.readouterr().out
        assert "--box-smooth-tau-ms 125.0" in out
        assert "--smooth" in out

    def test_khong_co_metrics_thi_khong_hua_run_info(self, capsys):
        """Không `--metrics*` ⇒ KHÔNG có `run_info` để ghi: đuôi "(run_info sẽ ghi null)" là hứa suông."""
        from tools.run_live import _canh_bao_co_bi_nuot, build_parser

        a = build_parser().parse_args(["--source", "0", "--settle-steps", "0"])
        _canh_bao_co_bi_nuot(a, "headless")
        out = capsys.readouterr().out
        assert "CẢNH BÁO" in out
        assert "run_info" not in out

    def test_cong_mat_bam_mat_box_smooth_qua_co_cong_nghi(self, tmp_path):
        """P1 review vòng 4: `cong_mat`/`bam_mat_n`/`box_smooth_tau_ms` cũng phải qua `_co_cong_nghi`.

        `--smooth` mà KHÔNG `--display` đi đường headless ⇒ không dựng `CongMat`/box smoother, nhưng
        biểu thức cũ chỉ kiểm `args.smooth` ⇒ `run_info` khai "cổng đang bật" + `bam_mat_n: 0`.
        """
        import json
        from types import SimpleNamespace

        from tools.run_live import _write_run_info

        csv = str(tmp_path / "p_metrics.csv")
        _write_run_info(SimpleNamespace(metrics_csv=csv, source="0", smooth=True, cong_mat=True,
                                        _bam_mat_n=5, box_smooth_tau_ms=125.0,
                                        _co_cong_nghi=False))
        d = json.loads((tmp_path / "p_run_info.json").read_text(encoding="utf-8"))
        assert d["cong_mat"] is None
        assert d["bam_mat_n"] is None
        assert d["box_smooth_tau_ms"] is None

    def test_run_info_tu_khai_cong_mat_cam(self, tmp_path):
        """P2-C review 30-11: `cong_mat: true` + `bam_mat_n: 0` KHÔNG nói được "YuNet không nạp".

        Ba trạng thái phải phân biệt được trong artifact: `True` có model · `False` cổng CÂM (bật mà
        không chấm được bước nào) · `None` cổng không bật / đường không khai. Đường headless không
        dựng `CongMat` nên cũng phải ra `None`, không phải `False`.
        """
        import json
        from types import SimpleNamespace

        from tools.run_live import _write_run_info

        csv = str(tmp_path / "p_metrics.csv")
        for co_model in (True, False, None):
            _write_run_info(SimpleNamespace(metrics_csv=csv, source="0", smooth=True, cong_mat=True,
                                            _bam_mat_n=0, _cong_mat_hieu_luc=co_model))
            d = json.loads((tmp_path / "p_run_info.json").read_text(encoding="utf-8"))
            assert d["cong_mat_hieu_luc"] is co_model
            assert d["cong_mat"] is True, "cổng vẫn BẬT — chỉ model mặt là có/không"
        _write_run_info(SimpleNamespace(metrics_csv=csv, source="0", smooth=True, cong_mat=True,
                                        _bam_mat_n=None, _cong_mat_hieu_luc=False,
                                        _co_cong_nghi=False))
        d = json.loads((tmp_path / "p_run_info.json").read_text(encoding="utf-8"))
        assert d["cong_mat_hieu_luc"] is None

    def test_run_info_khai_cham_n_va_tat_do_o_chon(self, tmp_path):
        """Hai ticket P3 cuối (30-11): `hieu_luc = null` hai nghĩa + cổng tắt do ô CHỌN phủ mặt.

        - `cong_mat_cham_n` = số bước **worker** đã HỎI cổng (`InferenceWorker.cham_cong_n()`, cùng nguồn
          với `hieu_luc`) ⇒ `hieu_luc = null` + `cham_n = 0` nghĩa là phiên thoát trước khi chọn ô,
          KHÔNG phải "cổng câm".
        - `cong_mat_tat_do_o_chon = true` ⇒ `bam_mat_n: 0` KHÔNG phải "cổng bật mà chưa gặp mặt".

        Cả hai khoá phải đi qua CÙNG guard `_co_cong_nghi` như 5 cờ cổng kia (đường headless không
        dựng `CongMat` ⇒ `None`, không phải `0`/`False`).
        """
        import json
        from types import SimpleNamespace

        from tools.run_live import _write_run_info

        csv = str(tmp_path / "p_metrics.csv")
        _write_run_info(SimpleNamespace(metrics_csv=csv, source="0", smooth=True, cong_mat=True,
                                        _bam_mat_n=0, _cong_mat_hieu_luc=None,
                                        _cong_mat_cham_n=0, _cong_mat_tat_do_o_chon=False))
        d = json.loads((tmp_path / "p_run_info.json").read_text(encoding="utf-8"))
        assert d["cong_mat_cham_n"] == 0
        assert d["cong_mat_tat_do_o_chon"] is False

        # Cổng bị tắt vì ô CHỌN phủ mặt: `bam_mat_n = 0` sống CẠNH `hieu_luc = true`.
        _write_run_info(SimpleNamespace(metrics_csv=csv, source="0", smooth=True, cong_mat=True,
                                        _bam_mat_n=0, _cong_mat_hieu_luc=True,
                                        _cong_mat_cham_n=0, _cong_mat_tat_do_o_chon=True))
        d = json.loads((tmp_path / "p_run_info.json").read_text(encoding="utf-8"))
        assert d["cong_mat_tat_do_o_chon"] is True
        assert d["bam_mat_n"] == 0

        _write_run_info(SimpleNamespace(metrics_csv=csv, source="0", smooth=True, cong_mat=True,
                                        _bam_mat_n=9, _cong_mat_cham_n=42,
                                        _cong_mat_tat_do_o_chon=True, _co_cong_nghi=False))
        d = json.loads((tmp_path / "p_run_info.json").read_text(encoding="utf-8"))
        assert d["cong_mat_cham_n"] is None
        assert d["cong_mat_tat_do_o_chon"] is None

        # P3-3 (review `task` vòng 12): phiên ném TRƯỚC khi đo ⇒ khoá VẮNG MẶT, không được hoá thành
        # `0` = "đo được 0 bước" (cùng bẫy "0/None ≠ đã đo").
        _write_run_info(SimpleNamespace(metrics_csv=csv, source="0", smooth=True, cong_mat=True,
                                        _bam_mat_n=0, _cong_mat_hieu_luc=True))
        d = json.loads((tmp_path / "p_run_info.json").read_text(encoding="utf-8"))
        assert d["cong_mat_cham_n"] is None, "chưa đo KHÔNG được ghi thành `0`"

    def test_khong_truyen_co_thi_im_lang(self, capsys):
        from tools.run_live import _canh_bao_co_bi_nuot, build_parser

        a = build_parser().parse_args(["--source", "0"])
        for duong in ("smooth", "display", "headless"):
            _canh_bao_co_bi_nuot(a, duong)
        assert capsys.readouterr().out == "", "cảnh báo mặc định là nhiễu"

    def test_run_info_ghi_dung_ba_trang_thai(self, tmp_path):
        """`17` (bật) · `0` (smooth, tắt luật) · `None` (đường không dùng cờ) — BA chuyện khác nhau.

        Đây là ô nghiệm thu của plan: không ghi được ba trạng thái này thì phiên `--tu-do 17` và phiên
        `--tu-do 0` trông y hệt nhau trong artifact.
        """
        import json
        from types import SimpleNamespace

        from tools.run_live import _write_run_info

        csv = str(tmp_path / "p_metrics.csv")

        def ghi(**kw):
            _write_run_info(SimpleNamespace(metrics_csv=csv, source="0", **kw))
            return json.loads((tmp_path / "p_run_info.json").read_text(encoding="utf-8"))

        assert ghi(smooth=True, nghi_tu_ve_do_steps=17)["tu_ve_do_steps"] == 17
        assert ghi(smooth=True, nghi_tu_ve_do_steps=None)["tu_ve_do_steps"] == 0
        assert ghi(smooth=False, nghi_tu_ve_do_steps=17)["tu_ve_do_steps"] is None
        # `round_trip_steps` cùng luật: headless ⇒ None (không dựng cổng), smooth ⇒ 2.
        assert ghi(smooth=True)["round_trip_steps"] == 2
        assert ghi(smooth=True, _co_cong_nghi=False)["round_trip_steps"] is None
        # Lỗi cùng lớp tìm được 28-11 khi làm ô này: `smooth` bật từ YAML mà phiên đi đường HEADLESS
        # ⇒ `tu_ve_do_steps` **sẽ** ghi 17 cho một luật CHƯA TỪNG chạy. (Lỗ hổng tiềm ẩn, KHÔNG phải
        # lỗi đã xảy ra: `configs/default.yaml` đang `smooth_display: false` và `--tu-do 17` chỉ có ở
        # `run:351` = đường `--display --smooth` — review độc lập 28-11, P3.)
        assert ghi(smooth=True, _co_cong_nghi=False)["tu_ve_do_steps"] is None

    def test_canh_bao_in_TRUOC_khi_mo_nguon(self, tmp_path, capsys):
        """P3 review vòng 4: dời cảnh báo lên trước `open_video_source` phải có test canh.

        Không có test thì ai chuyển lời gọi xuống dưới sẽ không ai bắt — mà nguồn hỏng là đúng ca
        người chạy cần đọc lời giải thích nhất (phiên chết ngay, không có dòng nào khác).
        """
        import pytest

        from tools.run_live import _run_headless, build_parser

        a = build_parser().parse_args(["--source", str(tmp_path / "khong_co.mp4"),
                                       "--settle-steps", "0",
                                       "--metrics-csv", str(tmp_path / "x_metrics.csv")])
        with pytest.raises((SystemExit, OSError, RuntimeError, ValueError)):
            _run_headless(None, a)
        out = capsys.readouterr().out
        assert "CẢNH BÁO" in out
        assert "--settle-steps 0" in out


class TestGitDirtyBoQuaScratch:
    """.scratch/ là vùng nháp (AGENTS §8) ⇒ KHÔNG được làm `git_dirty_code` bẩn.

    Đo 29-11 trên clip chai tím: cả 6 lần chạy ra `git_dirty_code: true` chỉ vì `.scratch/` có script
    nháp, trong khi cây mã y hệt `c4a5063` ⇒ số đo bị đọc là "không tái lập được" một cách vô nghĩa.
    Cùng lỗi đã sửa ở `scripts/` (`b4d57a2`), `tools/run_live.py` còn sót.
    """

    @staticmethod
    def _status(monkeypatch, lines):
        import subprocess

        from tools import run_live

        class X:
            stdout = "\n".join(lines)

        monkeypatch.setattr(subprocess, "run", lambda *a, **k: X())
        return run_live._git_dirty()

    def test_scratch_khong_lam_ban_code(self, monkeypatch):
        assert self._status(monkeypatch, ["?? .scratch/cham_chai.py"]) == (True, False)

    def test_data_khong_lam_ban_code(self, monkeypatch):
        assert self._status(monkeypatch, ["?? data/x_metrics.csv"]) == (True, False)

    def test_sua_file_that_thi_van_ban(self, monkeypatch):
        assert self._status(monkeypatch, [" M src/reid.py"]) == (True, True)

    def test_cay_sach(self, monkeypatch):
        assert self._status(monkeypatch, []) == (False, False)

    def test_tran_thoi_gian_git_status_rong_hon_so_do(self, monkeypatch):
        """02-12: trần `timeout=10` sát số đo 9,7 s ⇒ `git_dirty` ra `null` NGẪU NHIÊN.

        Hai lần chạy liền nhau trên CÙNG một cây cho `git_dirty_code: null` rồi `false` — provenance
        "khi có khi không" đúng lớp lỗi `run_info` sinh ra để chống. Trần phải rộng hơn số đo nhiều.
        """
        import subprocess

        from tools import run_live

        da_dung = {}

        class X:
            stdout = ""

        def gia(*a, **k):
            da_dung.update(k)
            return X()

        monkeypatch.setattr(subprocess, "run", gia)
        run_live._git_dirty()
        assert da_dung.get("timeout") is not None, "phải có trần (không được chờ vô hạn)"
        assert da_dung["timeout"] >= 30, f"trần {da_dung['timeout']} s quá sát số đo 9,7 s"

    def test_git_status_het_gio_van_tra_none_chu_khong_nem(self, monkeypatch):
        """Hết giờ ⇒ `(None, None)` (CHƯA BIẾT), KHÔNG được ném: provenance không làm chết phiên đo."""
        import subprocess

        from tools import run_live

        def het_gio(*a, **k):
            raise subprocess.TimeoutExpired(cmd="git", timeout=1)

        monkeypatch.setattr(subprocess, "run", het_gio)
        assert run_live._git_dirty() == (None, None)



class TestGoiLaiNghiBuoc:
    """02-12: cổng nghỉ dò lại phải có CỜ (`0` = tái lập số trước 02-12) và phải tự khai trong

    `run_info` — thiếu thì hai phiên khác cấu hình TRÔNG Y HỆT NHAU, còn "bị cổng nhận loại bao
    nhiêu lần" chỉ đọc được bằng CSV (P2 review vòng 3).
    """

    def _args(self, *extra):
        from src import reid as _r
        from tools.run_live import build_parser

        a = build_parser().parse_args(["--source", "0", "--reid", "--reid-cue", "object",
                                       "--no-reid-face-veto", *extra])
        # `main()` gán các trường dưới từ config (KHÔNG phải `parse_args`) ⇒ test đường dựng session
        # phải tự đặt; thiếu thì test gãy vì `AttributeError`/`TypeError` chứ không phải vì cổng nghỉ.
        for khoa, mac_dinh in {
            "reid_detector_model": _r.DEFAULT_DETECTOR_PATH,
            "reid_recognizer_model": _r.DEFAULT_RECOGNIZER_PATH,
            "reid_threshold": _r.DEFAULT_REID_THRESHOLD,
            "lost_after_frames": _r.DEFAULT_LOST_AFTER_FRAMES,
            "reid_min_face_px": _r.DEFAULT_MIN_FACE_PX,
            "reid_min_detect_score": _r.DEFAULT_MIN_DETECT_SCORE,
            "reid_ref_max": _r.DEFAULT_REF_MAX,
            "reid_obj_threshold": _r.DEFAULT_OBJ_THRESHOLD,
            "reid_obj_ncc_min": _r.DEFAULT_OBJ_NCC_MIN,
            "lost_score_threshold": _r.DEFAULT_LOST_SCORE_THRESHOLD,
            "reid_confirm": _r.DEFAULT_REACQUIRE_CONFIRM,
            "reid_verify": _r.DEFAULT_VERIFY_FRAMES,
        }.items():
            if getattr(a, khoa, None) is None:
                setattr(a, khoa, mac_dinh)
        return a

    def test_mac_dinh_none_va_0_khong_bi_nuot(self):
        assert self._args().reid_goi_lai_nghi_buoc is None, "None = dùng mặc định của src/reid.py"
        assert self._args("--reid-goi-lai-nghi-buoc", "0").reid_goi_lai_nghi_buoc == 0
        assert self._args("--reid-goi-lai-nghi-buoc", "12").reid_goi_lai_nghi_buoc == 12

    def test_di_den_session_va_ghi_gia_tri_hieu_luc(self):
        from src.reid import DEFAULT_GOI_LAI_NGHI_BUOC
        from tools.run_live import _make_reid_session

        a = self._args()
        s = _make_reid_session(None, a)
        assert s.goi_lai_nghi_buoc == DEFAULT_GOI_LAI_NGHI_BUOC
        assert a._reid_goi_lai_nghi_buoc == DEFAULT_GOI_LAI_NGHI_BUOC, "run_info sẽ không thấy"
        assert a._reid_session is s, "`run_info` cần session để đọc `ly_do_dem`"
        assert _make_reid_session(None, self._args("--reid-goi-lai-nghi-buoc", "0")
                                  ).goi_lai_nghi_buoc == 0

    @staticmethod
    def _khong_goi_git(monkeypatch):
        """ + `git status` mất ~18 s trên `/mnt/d` của WSL ⇒ test phải GIẢ.

        Không giả thì hai test này chiếm 37 s của làn nhanh và phụ thuộc tải đĩa (đo 02-12).
        """
        from tools import run_live

        monkeypatch.setattr(run_live, "_git_rev", lambda: "deadbee")
        monkeypatch.setattr(run_live, "_git_dirty", lambda: (False, False))

    def test_reid_tat_thi_run_info_ghi_none(self, tmp_path, monkeypatch):
        """Re-ID tắt ⇒ `None` (CHƯA ĐO), không phải `0`/`{}` — bẫy "0/None ≠ đã đo"."""
        import json

        from tools.run_live import build_parser, _write_run_info

        self._khong_goi_git(monkeypatch)

        a = build_parser().parse_args(["--source", "0",
                                       "--metrics-csv", str(tmp_path / "n_metrics.csv")])
        _write_run_info(a)
        d = json.loads((tmp_path / "n_run_info.json").read_text(encoding="utf-8"))
        assert d["reid_goi_lai_nghi_buoc"] is None
        assert d["reid_ly_do_dem"] is None

    def test_reid_bat_thi_khai_gia_tri_va_dem(self, tmp_path, monkeypatch):
        import json

        from tools.run_live import _make_reid_session, _write_run_info

        self._khong_goi_git(monkeypatch)
        a = self._args("--metrics-csv", str(tmp_path / "c_metrics.csv"))
        session = _make_reid_session(None, a)
        _write_run_info(a, metrics=None)
        d = json.loads((tmp_path / "c_run_info.json").read_text(encoding="utf-8"))
        assert d["reid_goi_lai_nghi_buoc"] == session.goi_lai_nghi_buoc
        assert d["reid_ly_do_dem"] == {}, "session có mà chưa bước nào ⇒ {} (đo được 0), không phải None"


class TestWriteRunInfoGitDirty:
    """P1 review vòng 4: `_write_run_info` gọi `_git_dirty()` **hai lần** ⇒ trần 60 s thành **120 s**.

    Cửa sổ đó nằm trên đường `finally`, TRƯỚC khi đóng file ghi — đúng ca 21-11 đã làm mất cả
    `run_info` lẫn H.264 (moov box chưa ghi). Hai lần gọi còn có thể ra cặp KHÔNG NHẤT QUÁN
    `(True, None)`, trạng thái không có trong hợp đồng `(None, None)`.
    """

    def _args(self, tmp_path):
        return type("A", (), {"metrics_csv": str(tmp_path / "w_metrics.csv"),
                              "metrics_summary": str(tmp_path / "w_summary.json"),
                              "source": "0"})()

    def test_chi_goi_git_status_mot_lan(self, tmp_path, monkeypatch):
        from tools import run_live

        dem = {"n": 0}

        def dirty():
            dem["n"] += 1
            return (True, False)

        monkeypatch.setattr(run_live, "_git_dirty", dirty)
        monkeypatch.setattr(run_live, "_git_rev", lambda: "deadbee")
        run_live._write_run_info(self._args(tmp_path))
        assert dem["n"] == 1, f"gọi `git status` {dem['n']} lần ⇒ cửa sổ rủi ro nhân {dem['n']}"

    def test_khong_dao_hai_gia_tri_dirty(self, tmp_path, monkeypatch):
        """Monkeypatch BẤT ĐỐI XỨNG `(True, False)`: đảo 2 khoá là JSON ra `code=true, dirty=false`."""
        import json

        from tools import run_live

        monkeypatch.setattr(run_live, "_git_dirty", lambda: (True, False))
        monkeypatch.setattr(run_live, "_git_rev", lambda: "deadbee")
        run_live._write_run_info(self._args(tmp_path))
        d = json.loads((tmp_path / "w_run_info.json").read_text(encoding="utf-8"))
        assert d["git_dirty"] is True and d["git_dirty_code"] is False
