"""Cổng MẶT trên **đường web** (`src/live_tracking.LiveTrackingSession`, 28-11-2026).

Vì sao có file này: `src/face_guard.CongMat` mới chỉ được nối vào đường CLI (`--smooth`). Đường web
(`tools/live_worker.py` → API → UI) mới là đường chiếu trong buổi demo, và nó KHÔNG có cửa sổ đen nào
để phát hiện "cổng đặt sai nhịp": sai nhịp thì cổng im lặng (chấm 3,5 lần/frame ⇒ tốn 3,5 × 28,9 ms mà
không thêm thông tin) hoặc bắn sai (ẩn mask của vật đang bám đúng).

Bốn bất biến được khoá ở đây:
  1. cổng trả `True` ⇒ `_annotate` **không vẽ** mask/ô của vùng đó (pixel kiểm được, không cần model);
  2. cổng trả `False` ⇒ vẽ y như cũ (không được "ẩn cho an toàn");
  3. cổng chỉ được chấm **một lần cho mỗi bước VOS**, không phải mỗi frame phát;
  4. `bam_mat`/`bam_mat_n` phải có trong `status.json` — thiếu thì một phiên ẩn 40 % số frame TRÔNG
     Y HỆT phiên không ẩn (bẫy "trường số liệu mới chết trong adapter", 24-11).
"""
import json

import numpy as np
import pytest

from src.live_tracking import (
    BBOX_NAME,
    LiveTrackConfig,
    LiveTrackingSession,
    status_payload,
)

_KHUNG = (48, 64, 3)          # (h, w, c) của video fixture trong test này


class _Result:
    def __init__(self, frame_idx, bbox, mask, elapsed_ms=12.5, pre_ms=7.0):
        self.frame_idx = frame_idx
        self.bbox = bbox
        self.mask = mask
        self.elapsed_ms = elapsed_ms
        self.pre_ms = pre_ms


class _Engine:
    """Engine giả: mask là hình chữ nhật CỐ ĐỊNH (không trôi) để cổng có thứ ổn định để chấm."""

    def __init__(self):
        self.started_with = None
        self.processed = 0

    def start(self, frame, bbox):
        self.started_with = tuple(int(v) for v in bbox)
        self.processed = 1
        return self._result(0, frame.shape)

    def process(self, frame):
        self.processed += 1
        return self._result(self.processed, frame.shape)

    def _result(self, index, shape):
        bbox = self.started_with
        mask = np.zeros(shape[:2], bool)
        mask[bbox[1]:bbox[3], bbox[0]:bbox[2]] = True
        return _Result(index, bbox, mask)


class _CongMatGia:
    """Cổng MẶT giả — CÙNG giao diện `chon/kiem/reset` với `src.face_guard.CongMat`.

    Dùng cổng giả thay vì `CongMat()` thật vì cổng thật nạp YuNet từ `models/face/*.onnx` (CI không
    có file đó) và chi phí 28,9 ms/lần — cả hai đều không cần thiết để kiểm DÂY NỐI.
    """

    def __init__(self, tra_ve=True):
        self.tra_ve = tra_ve
        self.so_lan_kiem = 0
        self.so_lan_chon = 0
        self.bbox_chon = None
        # `gia_lap_ms` = chi phí giả của cổng (để chứng minh nó KHÔNG nằm trong `post_ms`);
        # `nem` = mô phỏng lỗi hình học (bbox xấu) để khoá tính fail-open.
        self.gia_lap_ms = 0.0
        self.nem = False

    def chon(self, frame, bbox_xyxy):
        self.so_lan_chon += 1
        self.bbox_chon = None if bbox_xyxy is None else tuple(int(v) for v in bbox_xyxy)
        return False

    def kiem(self, frame, bbox_xyxy):
        self.so_lan_kiem += 1
        if self.gia_lap_ms:
            import time as _time
            _time.sleep(self.gia_lap_ms / 1000.0)
        if self.nem:
            raise RuntimeError("bbox xấu: float(None)")
        return bool(self.tra_ve)

    def bo_qua(self):
        """Bước không có mask ⇒ xoá bộ đếm nhịp (cùng giao diện `CongMat.bo_qua`)."""

    def reset(self):
        self.so_lan_kiem = 0
        self.so_lan_chon = 0
        self.bbox_chon = None


@pytest.fixture
def video_source(write_video, tmp_path):
    frames = np.full((6, *_KHUNG), 90, np.uint8)
    return str(write_video(tmp_path / "live.mp4", frames, fps=10))


def _config(source, tmp_path, **kwargs):
    # vos_every=1 mặc định của test (chạy VOS mỗi frame); test nhịp cổng tự đặt 3.
    kwargs.setdefault("vos_every", 1)
    # `display_fps` phải đi qua `kwargs` (không hard-code) để test có thể hạ nhịp phát — test nhịp
    # cổng cần ≥ 2 bước VOS trước khi hết frame (review 28-11, P3: 9 frame @100 fps ⇒ 90 ms).
    kwargs.setdefault("display_fps", 100)
    return LiveTrackConfig(source=source, out_dir=tmp_path / "live", **kwargs)


def _dat_bbox(tmp_path, x=5, y=5, w=20, h=16):
    out = tmp_path / "live"
    out.mkdir(parents=True, exist_ok=True)
    (out / BBOX_NAME).write_text(json.dumps({"x": x, "y": y, "w": w, "h": h}), encoding="utf-8")
    return out


class TestCongMatDuongWeb:
    def test_cong_bao_mat_thi_an_that_su(self, tmp_path):
        """`bam_mat = True` ⇒ pixel trong vùng mask PHẢI y như frame gốc (không tô, không ô)."""
        session = LiveTrackingSession(_Engine(), _config("0", tmp_path), cong_mat=_CongMatGia())
        frame = np.full((240, 320, 3), 90, np.uint8)
        mask = np.zeros((240, 320), bool)
        mask[100:160, 200:280] = True
        result = _Result(0, (200, 100, 280, 160), mask)

        session._stats.bam_mat = True
        khi_an = session._annotate(frame, result)
        session._stats.bam_mat = False
        khi_ve = session._annotate(frame, result)

        assert np.all(khi_an[100:160, 200:280] == 90), "cổng bật mà vẫn tô mask (hoặc vẽ ô)"
        assert not np.all(khi_ve[100:160, 200:280] == 90), "cổng tắt mà không vẽ gì — test vô nghĩa"

    def test_cong_khong_bao_thi_khong_dem(self, video_source, tmp_path):
        _dat_bbox(tmp_path)
        cong = _CongMatGia(tra_ve=False)
        stats = LiveTrackingSession(_Engine(), _config(video_source, tmp_path, stop_after_frames=3),
                                    cong_mat=cong).run()

        assert cong.so_lan_kiem > 0, "cổng không được chấm lần nào ⇒ dây nối chết"
        assert stats.bam_mat is False
        assert stats.bam_mat_n == 0, "báo 0 frame bị ẩn khi cổng không báo mặt"

    def test_cong_bao_mat_thi_dem_theo_frame_phat(self, video_source, tmp_path):
        _dat_bbox(tmp_path)
        stats = LiveTrackingSession(_Engine(), _config(video_source, tmp_path, stop_after_frames=3),
                                    cong_mat=_CongMatGia(tra_ve=True)).run()

        assert stats.bam_mat is True
        assert stats.bam_mat_n == 3, f"3 frame phát mà đếm {stats.bam_mat_n} frame bị ẩn"

    def test_chi_cham_mot_lan_moi_buoc_vos(self, video_source, tmp_path):
        """`vos_every=3` ⇒ số lần chấm KHÔNG theo frame phát (3,5× đắt hơn, không thêm thông tin).

        Biên trên là `vos_runs` chứ không phải bằng: frame `engine.start()` đi qua cả `_after_vos`
        và `_store_vos`, mà `_cap_nhat_danh_tinh` chặn trùng theo `frame_idx` ⇒ bước đó dùng lại
        phán quyết vừa chấm (1 lần, không phải 2). Đây là lý do dùng `<=`: khoá điều QUAN TRỌNG là
        "không chấm mỗi frame phát", không phải một đẳng thức phụ thuộc đường VOS.
        """
        _dat_bbox(tmp_path)
        cong = _CongMatGia(tra_ve=True)
        stats = LiveTrackingSession(
            _Engine(),
            # `display_fps=30` (không phải 100) + 18 frame: 9 frame @100 fps chỉ 90 ms, trên máy tải
            # cao worker VOS chưa kịp chạy 2 bước ⇒ `vos_runs >= 2` đỏ NGẪU NHIÊN (review 28-11, P3).
            _config(video_source, tmp_path, vos_every=3, stop_after_frames=18, display_fps=30),
            cong_mat=cong).run()

        assert stats.vos_runs >= 2, "test cần ít nhất 2 bước VOS"
        assert cong.so_lan_kiem <= stats.vos_runs, (
            f"chấm {cong.so_lan_kiem} lần cho {stats.vos_runs} bước VOS ⇒ đang chấm mỗi frame phát")
        assert stats.frames > cong.so_lan_kiem, (
            f"{stats.frames} frame phát mà chỉ chấm {cong.so_lan_kiem} lần — test không chứng minh được gì")
        assert stats.bam_mat_n == stats.frames, "cờ MẶT phải giữ qua các frame nối tiếp của cùng bước VOS"

    def test_chon_o_thi_ghi_nho_o_chon(self, video_source, tmp_path):
        """Cổng phải biết ô CHỌN (để im khi người dùng cố ý bám mặt) — `bbox.json` là xywh."""
        _dat_bbox(tmp_path, x=5, y=5, w=20, h=16)
        cong = _CongMatGia(tra_ve=False)
        LiveTrackingSession(_Engine(), _config(video_source, tmp_path, stop_after_frames=1),
                            cong_mat=cong).run()

        assert cong.so_lan_chon == 1
        assert cong.bbox_chon == (5, 5, 25, 21), "ô chọn phải đổi xywh → xyxy trước khi chấm"

    def test_config_tat_cong_thi_khong_dung_toi_model(self, tmp_path):
        cfg = _config("0", tmp_path, cong_mat=False)
        session = LiveTrackingSession(_Engine(), cfg)
        assert session._cong_mat is None, "`cong_mat=False` vẫn dựng cổng (nạp YuNet vô ích)"

    def test_cong_mat_FALSE_la_TAT_chu_khong_phai_cong_gia(self, tmp_path):
        """`cong_mat=False` (tham số) từng thành `False.chon(...)` → `AttributeError` → `state=error`.

        Người viết đường mới rất dễ truyền `cong_mat=cfg.cong_mat` (review độc lập 28-11, P2).
        """
        session = LiveTrackingSession(_Engine(), _config("0", tmp_path), cong_mat=False)
        assert session._cong_mat is None, "`cong_mat=False` phải là TẮT, không phải đối tượng `False`"

    def test_cong_mat_TRUE_la_BAT_chu_khong_phai_doi_tuong_True(self, tmp_path):
        """`cong_mat=True` (bool) từng bị coi là "đối tượng cổng" ⇒ `True.chon(...)` →
        `AttributeError` → `state = error`, giết cả phiên (review độc lập 28-11, P2-1).

        `False` đã có test từ trước; nhánh `True` là nửa còn lại — và đúng kiểu người viết dễ truyền
        `cong_mat=cfg.cong_mat`, với `LiveTrackConfig.cong_mat` **có thể** là `True` ở đường web.
        """
        from src.face_guard import CongMat

        session = LiveTrackingSession(_Engine(), _config("0", tmp_path), cong_mat=True)
        assert isinstance(session._cong_mat, CongMat), "bool `True` phải DỊCH thành cổng thật"

    def test_buoc_bi_dedupe_khong_de_lai_chi_phi_cong(self, tmp_path):
        """Frame `start()` đi qua 2 đường ⇒ bước bị dedupe KHÔNG chạy cổng (P3 review 28-11).

        Để `_cong_mat_ms` còn giá trị cũ thì `_store_vos` trừ nhầm chi phí cổng khỏi một cửa sổ
        `post_ms` không hề chứa cổng ⇒ hạ `post_ms` của đúng mẫu đó. Cùng lớp lỗi đã sửa (khác dấu).
        """
        cong = _CongMatGia(tra_ve=False)
        cong.gia_lap_ms = 20.0
        session = LiveTrackingSession(_Engine(), _config("0", tmp_path), cong_mat=cong)
        frame = np.full((240, 320, 3), 90, np.uint8)
        res = _Result(7, (5, 5, 25, 21), np.ones((240, 320), bool))

        session._cap_nhat_danh_tinh(frame, res, frame_idx=7, mask=res.mask)
        assert session._cong_mat_ms is not None and session._cong_mat_ms >= 15, "cổng phải chạy thật"

        session._cap_nhat_danh_tinh(frame, res, frame_idx=7, mask=res.mask)   # dedupe, không chấm lại
        assert session._cong_mat_ms is None, "chi phí của bước TRƯỚC không được dùng cho bước này"
        assert session._stats.cong_mat_ms is None

    def test_ba_trang_thai_hieu_luc_cua_cong(self, video_source, tmp_path):
        """`cau_hinh.cong_mat_hieu_luc`: `None` = CHƯA KIỂM ĐƯỢC · `True` = nạp được model · `False` =
        cổng CÂM (thiếu/hỏng `models/face/*.onnx` — bị `.gitignore` nên **clone sạch rơi đúng ca này**).

        Ba trạng thái như `image_size_kiem_duoc` (15-11). Gộp `False` với `None` thì `bam_mat_n = 0` trên
        máy không có model đọc y như "cổng bật mà chưa gặp mặt" (review độc lập 28-11, P2-3c — câu doc
        khẳng định "có test" mà trước đó **không** có test nào chạm khoá này).
        """
        for hieu_luc, mong in ((None, None), (True, True), (False, False)):
            _dat_bbox(tmp_path)
            cong = _CongMatGia(tra_ve=False)
            cong.hieu_luc = hieu_luc
            stats = LiveTrackingSession(
                _Engine(),
                _config(video_source, tmp_path, stop_after_frames=2, cong_mat=True),
                cong_mat=cong).run()
            assert stats.cau_hinh["cong_mat_hieu_luc"] is mong, f"hieu_luc={hieu_luc!r}"

    def test_chon_o_phu_mat_thi_phai_echo_da_tat_cong(self, video_source, tmp_path):
        """Ô CHỌN phủ mặt ⇒ `CongMat.chon` tắt cổng cho CẢ PHIÊN.

        Không echo thì `cau_hinh.cong_mat = true` + `bam_mat_n = 0` đọc y như "cổng bật mà chưa
        gặp mặt", trong khi cổng đã bị tắt — và ca này VỚI TỚI ĐƯỢC vì ô chọn hay ôm bàn tay/mép
        mặt (review độc lập 28-11, P2).
        """
        _dat_bbox(tmp_path)
        cong = _CongMatGia(tra_ve=False)
        cong.cho_phep_bam_mat = True           # `chon()` "thấy mặt trong ô chọn"
        stats = LiveTrackingSession(
            _Engine(),
            _config(video_source, tmp_path, stop_after_frames=2, cong_mat=True),
            cong_mat=cong).run()

        assert stats.cau_hinh["cong_mat_tat_do_o_chon"] is True
        assert status_payload(stats)["cau_hinh"]["cong_mat_tat_do_o_chon"] is True
        # P2 review độc lập 28-11: khoá này trước chỉ sống trong `cau_hinh` (không có trong DTO HTTP)
        # ⇒ UI/API không phân biệt được với "cổng bật, chưa gặp mặt". Nay phơi ở cả hai tầng.
        assert stats.cong_mat_tat_do_o_chon is True
        assert status_payload(stats)["cong_mat_tat_do_o_chon"] is True

    def test_mac_dinh_TAT_o_worker_va_API_bat_tuong_minh(self, tmp_path):
        """Mặc định TẮT ở worker; đường WEB bật bằng `cong_mat=True` ⇒ `--cong-mat` trong lệnh chạy.

        Đổi từ mặc-định-BẬT (review độc lập 28-11, P2): 6 script đo spawn thẳng
        `tools/live_worker.py` nên bật ngầm làm artifact mới lệch khỏi bảng cũ mà không ai khai.
        """
        from src.worker import build_live_worker_command

        assert LiveTrackConfig(source="0", out_dir=tmp_path).cong_mat is False
        co = " ".join(build_live_worker_command("0", tmp_path, cong_mat=True, repo_root=tmp_path))
        khong = " ".join(build_live_worker_command("0", tmp_path, repo_root=tmp_path))
        assert "--cong-mat" in co, "đường web bật cổng mà lệnh chạy không khai"
        assert "--cong-mat" not in khong, "script đo spawn worker mà bị bật cổng ngầm"
        # `cong_mat=False` phải là KHÔNG bật — nhánh này trước 28-11 không có test nào (review P2).
        tat = " ".join(build_live_worker_command("0", tmp_path, cong_mat=False, repo_root=tmp_path))
        assert "--cong-mat" not in tat, "`cong_mat=False` mà lệnh chạy vẫn bật cổng"

    def test_status_json_co_khoa_bam_mat(self, video_source, tmp_path):
        out = _dat_bbox(tmp_path)
        stats = LiveTrackingSession(
            _Engine(),
            # `cong_mat=True` cả ở CONFIG: `cau_hinh.cong_mat` phải nói đúng cổng có chạy hay không
            # (đường web truyền `--cong-mat`; ở test thì tiêm cổng qua tham số).
            _config(video_source, tmp_path, stop_after_frames=3, cong_mat=True),
            cong_mat=_CongMatGia(tra_ve=True)).run()

        payload = status_payload(stats)
        assert payload["bam_mat"] is True
        assert payload["bam_mat_n"] == 3
        # Và phải có mặt trong file thật mà API đọc (không chỉ trong dict của test).
        ghi = json.loads((out / "status.json").read_text(encoding="utf-8"))
        assert ghi["bam_mat"] is True
        assert ghi["bam_mat_n"] == 3
        # Phiên phải TỰ KHAI cổng có bật hay không: cổng chỉ đổi cách vẽ, nên thiếu khoá này thì một
        # phiên ẩn 40 % frame và một phiên không ẩn đọc như cùng cấu hình.
        assert ghi["cau_hinh"]["cong_mat"] is True


class _CongMatNem(_CongMatGia):
    """Cổng NÉM lỗi ở tầng hình học (không phải lỗi model) — `BoDoMat` không nuốt loại này."""

    def kiem(self, frame, bbox_xyxy):
        raise RuntimeError("ô suy biến")


class TestBatBienCuaCongMat:
    """Các bất biến review độc lập 28-11 bắt được thiếu (P1/P2 trên đường web)."""

    def test_cong_nem_loi_thi_phien_van_song(self, video_source, tmp_path):
        """Fail-open THẬT: cổng ném lỗi KHÔNG được biến thành `state = error`."""
        _dat_bbox(tmp_path)
        stats = LiveTrackingSession(_Engine(), _config(video_source, tmp_path, stop_after_frames=3),
                                    cong_mat=_CongMatNem()).run()

        assert stats.frames >= 3, "cổng ném lỗi làm chết phiên (đáng lẽ chỉ bỏ qua bước đó)"
        assert stats.bam_mat is False

    def test_bam_mat_thi_shown_rong(self, video_source, tmp_path):
        """Cổng ẩn sạch ⇒ `shown` phải TRỐNG, nếu không `shown.csv` nói ngược ảnh (P1 24-11)."""
        import csv

        _dat_bbox(tmp_path)
        csv_path = tmp_path / "shown.csv"
        session = LiveTrackingSession(_Engine(),
                                      _config(video_source, tmp_path, stop_after_frames=3,
                                              dump_shown_csv=str(csv_path)),
                                      cong_mat=_CongMatGia(tra_ve=True))
        session.run()

        rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
        assert rows, "không ghi được dòng nào ⇒ test vô nghĩa"
        assert all(r["x1"] == "" and r["x2"] == "" for r in rows), (
            f"ẩn mask/ô mà CSV vẫn ghi ô ({rows[0]})")

    def test_bam_mat_thi_chua_xac_minh_phai_false(self, tmp_path):
        """Bất biến đã công bố: `chua_xac_minh` ⇒ frame ĐANG vẽ kiểu chưa-xác-minh.

        Cổng MẶT ẩn sạch nên hai trạng thái này không được cùng True — nếu không, `chua_xac_minh_n`
        của các bảng 24-11 (4,24 % / 11,33 %) đổi nghĩa mà không ai thấy (review 28-11, P1).
        """
        # `IdentityWatch.chua_xac_minh` là property chỉ-đọc và cần cả chuỗi bước mới tới trạng thái
        # đó ⇒ kiểm bất biến ngay tại hàm quyết định, với cổng theo dõi giả.
        class _WatchChuaXacMinh:
            nghi = False
            chua_xac_minh = True

        session = LiveTrackingSession(_Engine(), _config("0", tmp_path), cong_mat=_CongMatGia())
        session._watch = _WatchChuaXacMinh()
        session._stats.bam_mat = True

        session._cap_nhat_bang_chung(lost=False)

        assert session._stats.chua_xac_minh is False, "vừa ẩn sạch vừa báo `chua_xac_minh`"

    def test_hai_cong_cung_bat_thi_khong_ve_o_net_dut(self, tmp_path):
        """`bam_mat` ∧ `nghi_doi_tuong` (ca 21-11) ⇒ KHÔNG vẽ ô nét đứt trên mặt."""
        session = LiveTrackingSession(_Engine(), _config("0", tmp_path), cong_mat=_CongMatGia())
        frame = np.full((240, 320, 3), 90, np.uint8)
        mask = np.zeros((240, 320), bool)
        mask[100:160, 200:280] = True
        result = _Result(0, (200, 100, 280, 160), mask)

        session._stats.bam_mat = True
        session._stats.bam = "nghi_doi_tuong"
        anh = session._annotate(frame, result)

        assert np.all(anh[100:160, 200:280] == 90), "ô nét đứt (hoặc mask) vẫn vẽ trên vùng mặt"

    def test_confirm_la_duong_thoat_khoi_cong(self, tmp_path):
        """Web không có phím `r`/`c`: nút "Vẫn đúng" phải mở lại được cổng."""
        from src.live_tracking import CONFIRM_NAME

        out = _dat_bbox(tmp_path)
        cong = _CongMatGia(tra_ve=True)
        session = LiveTrackingSession(_Engine(), _config("0", tmp_path), cong_mat=cong)
        session._stats.bam_mat = True
        (out / CONFIRM_NAME).write_text("{}", encoding="utf-8")

        session._check_confirm(out)

        assert cong.cho_phep_bam_mat is True, "bấm xác nhận mà cổng vẫn ẩn tới hết phiên"
        assert session._stats.bam_mat is False
        assert not (out / CONFIRM_NAME).exists(), "confirm.json phải được xoá sau khi xử lý"


class TestChiPhiVaLoiCuaCong:
    """Review độc lập 28-11 (vòng 1, P1/P2): `post_ms` hai định nghĩa, fail-open, bộ đếm khi mask rỗng."""

    def test_chi_phi_cong_khong_lot_vao_post_ms(self, video_source, tmp_path):
        """Đường CÓ luồng gọi cổng TRONG cửa sổ `post_ms`; không trừ thì `post_ms` ≥ chi phí cổng.

        Đường đơn luồng (`_after_vos`) đo `post_ms` TRƯỚC khi gọi cổng ⇒ nếu không trừ, hai đường có
        HAI định nghĩa `post_ms` và `mask_age_p95` của artifact trước/sau 28-11 lệch ~14,5 ms/bước mà
        không ai khai (AGENTS §6: cấm trộn định nghĩa).
        """
        _dat_bbox(tmp_path)
        cong = _CongMatGia(tra_ve=False)
        cong.gia_lap_ms = 25.0
        session = LiveTrackingSession(
            _Engine(),
            _config(video_source, tmp_path, vos_every=3, stop_after_frames=12, display_fps=30),
            cong_mat=cong)
        stats = session.run()

        # Chứng minh cổng THẬT SỰ chạy trong cửa sổ đó — nếu không thì "post_ms nhỏ" không nói gì.
        assert cong.so_lan_kiem >= 2, "cổng không được chấm bước nào ⇒ test vô nghĩa"
        assert session._cong_mat_ms is not None and session._cong_mat_ms >= 20.0, (
            f"chi phí cổng đo được {session._cong_mat_ms} ms, phải ~25 ms")
        assert stats.post_ms is not None
        assert stats.post_ms < 15.0, (
            f"post_ms = {stats.post_ms} ms ⇒ {cong.gia_lap_ms} ms chi phí cổng vẫn nằm trong `post_ms` "
            "(hai định nghĩa `post_ms` giữa đường có luồng và đường đơn luồng)"
        )

    def test_cong_nem_loi_thi_khong_giet_phien(self, video_source, tmp_path):
        """`kiem()` ném (bbox xấu / lỗi hình học) phải fail-open, không được thành `state = error`."""
        _dat_bbox(tmp_path)
        cong = _CongMatGia(tra_ve=False)
        cong.nem = True
        stats = LiveTrackingSession(_Engine(), _config(video_source, tmp_path, stop_after_frames=3),
                                    cong_mat=cong).run()

        assert stats.state != "error", f"cổng ném làm chết phiên: {stats.message}"
        assert stats.bam_mat is False


class TestBoQuaKhiMaskRong:
    """AGENTS §6: cấm đếm bước "ổn định" khi mask rỗng ⇒ `CongMat.bo_qua` phải xoá `_dem`."""

    def test_bo_qua_xoa_bo_dem_nhung_giu_cho_phep_bam_mat(self):
        from src import face_guard

        class _Do:
            hieu_luc = True

            def detect(self, _frame):
                return [(10.0, 10.0, 30.0, 30.0)]

        cong = face_guard.CongMat(bo_do=_Do(), so_buoc=2)
        frame = np.zeros((48, 64, 3), np.uint8)
        o = (5, 5, 50, 45)                     # ô phủ kín mặt ⇒ mỗi bước (có mask) đều "đạt"

        assert cong.kiem(frame, o) is False, "bước 1: chưa đủ 2 bước"
        cong.bo_qua()                          # bước 2 KHÔNG có mask ⇒ không được tính
        assert cong.kiem(frame, o) is False, (
            "bộ đếm không bị xoá ⇒ '2 bước LIÊN TIẾP' thoả qua một bước mask rỗng")
        assert cong.kiem(frame, o) is True     # bước 3: đủ 2 bước liên tiếp THẬT

        cong.cho_phep_bam_mat = True
        cong.bo_qua()
        assert cong.cho_phep_bam_mat is True, (
            "`bo_qua` xoá cả 'được phép bám mặt' ⇒ cổng bật lại sau mỗi bước mask rỗng")
