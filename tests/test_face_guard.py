"""Test cảnh báo "ô chọn phủ khuôn mặt" (đo 21-11-2026).

Ca thật sinh ra module này: người dùng chọn ô `(258,241,212,201)` trên frame webcam, YuNet báo mặt
`(256,208,197,228)` ⇒ **IoU 0,768**, tức ô chọn CHÍNH LÀ khuôn mặt. Hệ bám đúng thứ được chọn, nhưng
người dùng tưởng "bám nhầm". Phiên trước đó, đặc trưng tông da làm re-ID "nhận lại" vào mặt với cosine
0,974 / ncc 0,545 (không ngưỡng nào chặn được).
"""
import numpy as np
import pytest

from src.face_guard import (BoDoMat, CongMat, canh_bao_chon_o, iou_xywh, mat_bi_phu,
                             phan_bi_phu)


class TestIou:
    def test_ca_that_o_chon_trung_mat(self):
        # số đo từ data/demoip_1121-075227_web.mp4 (frame đầu) — phải khớp ~0,768
        assert iou_xywh((258, 241, 212, 201), (256, 208, 197, 228)) == pytest.approx(0.768, abs=0.01)

    def test_o_suy_bien_tra_0(self):
        assert iou_xywh((0, 0, 0, 10), (0, 0, 10, 10)) == 0.0
        assert iou_xywh((100, 100, 10, 10), (0, 0, 10, 10)) == 0.0


class TestMatBiPhu:
    def test_bat_o_phu_mat(self):
        r = mat_bi_phu((258, 241, 212, 201), [(256, 208, 197, 228)])
        assert r is not None and r[1] == pytest.approx(0.768, abs=0.01)

    def test_khong_bat_khi_o_o_xa_mat(self):
        assert mat_bi_phu((0, 0, 40, 40), [(256, 208, 197, 228)]) is None

    def test_o_to_hon_mat_van_bi_bat(self):
        """Ô bao cả NGƯỜI: IoU thấp nhưng mặt nằm trọn trong ô ⇒ vẫn cảnh báo (ngưỡng 0,35)."""
        ca_nguoi = (200, 150, 250, 320)
        mat = (250, 170, 120, 140)
        iou = iou_xywh(ca_nguoi, mat)
        assert iou < 0.35, f"ca này IoU {iou:.2f} — nếu ≥ ngưỡng thì test không kiểm đúng điều định kiểm"

    def test_khong_co_mat_tra_None(self):
        assert mat_bi_phu((0, 0, 10, 10), []) is None


class TestFailOpen:
    def test_thieu_model_thi_im_lang(self, tmp_path):
        bo = BoDoMat(model=str(tmp_path / "khong_ton_tai.onnx"))
        assert bo.detect(np.zeros((64, 64, 3), np.uint8)) == []

    def test_frame_None_khong_nem(self):
        assert BoDoMat(model="x").detect(None) == []

    def test_canh_bao_None_khi_khong_co_o(self):
        assert canh_bao_chon_o(np.zeros((64, 64, 3), np.uint8), None) is None

    def test_cau_canh_bao_la_ASCII(self):
        """Console Windows (cp1258/cp437) làm hỏng dấu ⇒ câu cảnh báo phải là ASCII (quy ước HUD)."""
        class _Bo:
            def detect(self, _f):
                return [(256.0, 208.0, 197.0, 228.0)]

        cau = canh_bao_chon_o(np.zeros((480, 640, 3), np.uint8), (258, 241, 212, 201), bo_do=_Bo())
        assert cau is not None
        assert cau.isascii(), cau
        assert "KHUON MAT" in cau and "r'" in cau


class _BoCoDinh:
    """Bộ dò GIẢ: luôn trả cùng danh sách mặt, đếm số lần `detect` được gọi."""

    def __init__(self, faces):
        self.faces = list(faces)
        self.n_goi = 0

    def detect(self, _frame):
        self.n_goi += 1
        return list(self.faces)


class TestPhanBiPhu:
    """Ba đại lượng dùng cho cổng 28-11: `phu` (ô bị mặt phủ), `chua` (mặt nằm trong ô), `tam`."""

    MAT = (100, 100, 80, 100)          # x, y, w, h

    def test_o_chinh_la_mat(self):
        phu, chua, tam = phan_bi_phu((100, 100, 80, 100), [self.MAT])
        assert (phu, chua) == pytest.approx((1.0, 1.0))
        assert tam is True

    def test_vat_dat_canh_mat_chi_cham_cam(self):
        """Ca thật `demoip_1128-074451` f460: ô bám chai dầu chỉ CHẠM cằm ⇒ phu ~0,3 nhưng tâm KHÔNG
        trong mặt và mặt KHÔNG nằm trong ô ⇒ cổng phải im."""
        phu, chua, tam = phan_bi_phu((95, 190, 45, 140), [self.MAT])
        assert tam is False
        assert chua < 0.6

    def test_o_nho_nam_trong_mat_to_thi_chua_nho(self):
        """Ô NHỎ nằm trong mặt TO: ô bị phủ 100 % nhưng mặt chỉ bị ô phủ ~2 % ⇒ `chua` giữ cổng im."""
        mat_lon = (100, 100, 300, 300)
        phu, chua, tam = phan_bi_phu((150, 150, 40, 40), [mat_lon])
        assert phu == 1.0 and tam is True and chua < 0.1

    def test_khong_co_mat_tra_0(self):
        assert phan_bi_phu((0, 0, 50, 50), []) == (0.0, 0.0, False)
        assert phan_bi_phu((0, 0, 50, 50), [(500, 500, 40, 40)]) == (0.0, 0.0, False)

    def test_o_suy_bien_khong_nem(self):
        assert phan_bi_phu((10, 10, 0, 30), [self.MAT]) == (0.0, 0.0, False)


class TestCongMat:
    """Cổng 28-11: vùng đang bám là KHUÔN MẶT mà ô CHỌN không phải mặt ⇒ ẩn mask/ô."""

    FRAME = np.zeros((480, 640, 3), np.uint8)
    MAT = (200, 100, 100, 120)                 # (x, y, w, h)
    O_TREN_MAT = (200, 100, 300, 220)          # (x1, y1, x2, y2) trùm mặt
    O_CHAI = (80, 300, 180, 460)               # vật ở dưới, xa mặt

    def _cong(self, **kw):
        return CongMat(bo_do=_BoCoDinh([self.MAT]), **kw)

    def test_can_HAI_buoc_lien_tiep_moi_an(self):
        cong = self._cong()
        assert cong.kiem(self.FRAME, self.O_TREN_MAT) is False     # bước 1: chưa ẩn
        assert cong.kiem(self.FRAME, self.O_TREN_MAT) is True      # bước 2: ẩn

    def test_mat_ra_khoi_vung_bam_thi_HIEN_lai_ngay(self):
        cong = self._cong()
        cong.kiem(self.FRAME, self.O_TREN_MAT)
        assert cong.kiem(self.FRAME, self.O_TREN_MAT) is True
        assert cong.kiem(self.FRAME, self.O_CHAI) is False          # không latch

    def test_mot_buoc_chop_khong_du(self):
        cong = self._cong()
        assert cong.kiem(self.FRAME, self.O_TREN_MAT) is False
        assert cong.kiem(self.FRAME, self.O_CHAI) is False
        assert cong.kiem(self.FRAME, self.O_TREN_MAT) is False      # đếm lại từ 0

    def test_o_CHON_phu_mat_thi_cong_TU_TAT(self):
        """Người dùng muốn bám MẶT là hợp lệ (`face_guard`): ô chọn trùm mặt ⇒ cổng im."""
        cong = self._cong()
        assert cong.chon(self.FRAME, self.O_TREN_MAT) is True
        for _ in range(5):
            assert cong.kiem(self.FRAME, self.O_TREN_MAT) is False

    def test_o_chon_khong_phai_mat_thi_cho_ap(self):
        cong = self._cong()
        assert cong.chon(self.FRAME, self.O_CHAI) is False
        cong.kiem(self.FRAME, self.O_TREN_MAT)
        assert cong.kiem(self.FRAME, self.O_TREN_MAT) is True

    def test_detector_chi_goi_moi_moi_buoc(self):
        """YuNet 28,9 ms/lần ⇒ không được dò mỗi bước (`moi_buoc=2`)."""
        bo = _BoCoDinh([self.MAT])
        cong = CongMat(bo_do=bo, moi_buoc=2)
        for _ in range(6):
            cong.kiem(self.FRAME, self.O_CHAI)
        assert bo.n_goi == 3

    def test_reset_xoa_trang_thai(self):
        cong = self._cong()
        cong.chon(self.FRAME, self.O_TREN_MAT)
        cong.reset()
        assert cong.cho_phep_bam_mat is False
        cong.kiem(self.FRAME, self.O_TREN_MAT)
        assert cong.kiem(self.FRAME, self.O_TREN_MAT) is True

    def test_bbox_None_khong_nem(self):
        cong = self._cong()
        assert cong.kiem(self.FRAME, None) is False
        assert cong.chon(self.FRAME, None) is False


class TestHieuLuc:
    """`hieu_luc` ba trạng thái — clone sạch (không có `models/face/*.onnx`) phải đọc được là CÂM.

    Thiếu phân biệt này thì `bam_mat_n = 0` trên máy không có model đọc y như "chưa bắt lần nào"
    (review độc lập 28-11, P1) — cùng lớp lỗi ba trạng thái của `image_size_kiem_duoc` (15-11).
    """

    def test_chua_do_lan_nao_la_None(self):
        assert BoDoMat(model="/khong/co/mat.onnx").hieu_luc is None

    def test_thieu_model_la_False(self):
        bo = BoDoMat(model="/khong/co/mat.onnx")
        assert bo.detect(np.zeros((16, 16, 3), np.uint8)) == []
        assert bo.hieu_luc is False

    def test_cong_mat_uy_thac_xuong_bo_do(self):
        cong = CongMat()
        assert cong.hieu_luc is None
        cong._bo_do._hong = True
        assert cong.hieu_luc is False


class TestNguyenLieuChoArtifact:
    """29-11: `do_gan_day()` phơi đúng bộ ba mà `kiem()` dùng ⇒ ngưỡng cổng chấm lại được OFFLINE.

    Vì sao phải có: `bam_mat` chỉ là KẾT LUẬN (`1`/trống) nên trên artifact đã commit **không ai**
    kiểm được "cổng bắt đúng bao nhiêu %" (trước 29-11: **0/93** CSV có cột này); còn dò lại mặt trên
    video HUD thì **sai dần theo ngày** (sau khi cổng ship, mask không đè mặt ⇒ YuNet dò tốt hơn ⇒ số
    phủ mặt tăng GIẢ TẠO).
    """

    FRAME = np.zeros((480, 640, 3), np.uint8)
    MAT = (200, 100, 100, 120)                 # (x, y, w, h)
    O_TREN_MAT = (200, 100, 300, 220)          # (x1, y1, x2, y2) trùm mặt
    O_CHAI = (80, 300, 180, 460)               # vật ở dưới, xa mặt

    def _cong(self, **kw):
        return CongMat(bo_do=_BoCoDinh([self.MAT]), **kw)

    def test_chua_cham_thi_None_chu_khong_phai_khong(self):
        assert self._cong().do_gan_day() == {"phu": None, "chua": None, "tam": None, "n_mat": 0}

    def test_ghi_dung_bo_ba_ma_cong_dung(self):
        cong = self._cong()
        cong.kiem(self.FRAME, self.O_TREN_MAT)
        gd = cong.do_gan_day()
        phu, chua, tam = phan_bi_phu((200, 100, 100, 120), [self.MAT])
        assert (gd["phu"], gd["chua"], gd["tam"]) == (phu, chua, tam)
        assert gd["n_mat"] == 1

    def test_bo_qua_xoa_nguyen_lieu_nhung_giu_quyen_bam_mat(self):
        cong = self._cong()
        cong.kiem(self.FRAME, self.O_TREN_MAT)
        assert cong.do_gan_day()["tam"] is True
        cong.bo_qua()                      # bước không có mask ⇒ không chấm
        assert cong.do_gan_day()["phu"] is None
        assert cong.cho_phep_bam_mat is False

    def test_cong_tat_vi_o_chon_phu_mat_thi_khong_cham(self):
        cong = self._cong()
        assert cong.chon(self.FRAME, self.O_TREN_MAT) is True      # người dùng CỐ Ý chọn mặt
        assert cong.kiem(self.FRAME, self.O_TREN_MAT) is False
        assert cong.do_gan_day()["phu"] is None, "cổng bị tắt ⇒ không chấm ⇒ None (không phải 0.0)"

    def test_replay_offline_tai_lap_dung_chuoi_bam_mat(self):
        """Nghiệm thu chính: từ nguyên liệu đã ghi, chấm lại bằng ngưỡng ⇒ khớp `bam_mat` 0 sai lệch."""
        cong = self._cong()
        chuoi_an, nguyen_lieu = [], []
        for o in (self.O_TREN_MAT, self.O_CHAI, self.O_TREN_MAT, self.O_TREN_MAT, self.O_CHAI):
            chuoi_an.append(cong.kiem(self.FRAME, o))
            nguyen_lieu.append(cong.do_gan_day())

        dem, lai = 0, []
        for gd in nguyen_lieu:
            if gd["tam"] is None:          # bước không chấm ⇒ cổng cũng xoá bộ đếm
                dem = 0
                lai.append(False)
                continue
            dat = (bool(gd["tam"]) and gd["phu"] >= cong.nguong_phu
                   and gd["chua"] >= cong.nguong_phu_mat)
            dem = dem + 1 if dat else 0
            lai.append(dem >= cong.so_buoc)
        assert lai == chuoi_an
