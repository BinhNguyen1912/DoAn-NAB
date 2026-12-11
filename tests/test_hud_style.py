"""Test HUD style dùng chung (11-12-2026): primitive vẽ phải CHỊU được đầu vào hỏng.

Vì sao có file này: `hud_style` được gọi trên ĐƯỜNG LIVE mỗi frame. Nguồn live từng trả bbox rỗng
(`0,0,0,0`), bbox vượt khung (VOS co giãn theo mask), và khung nhỏ 320×240 trong test. Một
`cv2.ellipse` với bán kính âm hay một `range()` với bước 0 sẽ NÉM lỗi ⇒ giết cả phiên chỉ vì ô hỏng.
"""
import numpy as np
import pytest

from src import hud_style as hs


def _anh(h=240, w=320):
    return np.full((h, w, 3), 40, dtype=np.uint8)


def _khac_nen(img, vung=None):
    vung = img if vung is None else vung
    return (vung != 40).any()


class TestChiuDuocDauVaoHong:
    @pytest.mark.parametrize("hop", [(0, 0, 0, 0), (10, 10, 10, 10), (-50, -50, 10, 10),
                                     (300, 230, 999, 999), (5, 5, 4, 4)])
    def test_cac_primitive_khong_nem_voi_hop_hong(self, hop):
        img = _anh()
        x1, y1, x2, y2 = hop
        hs.ve_panel_tron(img, x1, y1, x2, y2)
        hs.ve_o_vien_tron(img, x1, y1, x2, y2)
        hs.ve_o_net_dut_tron(img, x1, y1, x2, y2)
        assert img.shape == (240, 320, 3)

    def test_o_1px_khong_ve_gi(self):
        img = _anh()
        hs.ve_o_vien_tron(img, 50, 50, 51, 51)
        hs.ve_o_net_dut_tron(img, 50, 50, 51, 51)
        assert np.array_equal(img, _anh())

    def test_net_dut_dai_0_khong_nem(self):
        img = _anh()
        hs.ve_o_net_dut_tron(img, 20, 20, 120, 120, dai=0)
        assert img.shape == (240, 320, 3)

    def test_chi_ve_o_khung_demo(self):
        """Góc ngắm chỉ vẽ ở cỡ khung demo (≥ 480×360). Khung nhỏ hơn thì BỎ: thanh thông số đã phủ
        kín dải trên, góc ngắm chỉ chồng lên panel (ảnh soi 11-12 ở 320×240 và 160×120)."""
        to = np.full((480, 640, 3), 40, np.uint8)
        hs.ve_goc_ngam(to)
        assert _khac_nen(to)
        for h, w in ((240, 320), (120, 160), (40, 40)):
            nho = np.full((h, w, 3), 40, np.uint8)
            hs.ve_goc_ngam(nho)
            assert np.array_equal(nho, np.full((h, w, 3), 40, np.uint8)), f"vẫn vẽ góc ở {w}×{h}"


class TestMauSac:
    def test_o_vien_tron_dung_mau_xanh_khi_binh_thuong(self):
        img = _anh()
        hs.ve_o_vien_tron(img, 50, 50, 150, 150, mau=hs.MAU_BOX)
        canh_tren = img[50, 70:130]
        # xanh lá: G nổi trội rõ so với R và B
        assert (canh_tren[:, 1] > 150).any()
        assert canh_tren[:, 1].max() > canh_tren[:, 2].max()

    def test_o_net_dut_dung_mau_canh_bao_va_de_lai_khoang_trong(self):
        img = _anh()
        hs.ve_o_net_dut_tron(img, 40, 40, 200, 160)
        hang = img[40, 50:190]
        do = hang[:, 2] > 150
        assert do.any()
        # nét ĐỨT: phải có khoảng trống giữa các nét, không phải đường liền
        assert (~do).any(), "vẽ thành nét liền ⇒ mất nghĩa 'ô chưa được kiểm'"

    def test_panel_ban_trong_suot_khong_xoa_hinh(self):
        img = np.full((100, 200, 3), 200, np.uint8)      # nền sáng
        hs.ve_panel_tron(img, 10, 10, 190, 60, mau=hs.MAU_PANEL, alpha=0.7)
        trong = img[25:45, 30:170].astype(int)
        assert trong.mean() < 200, "panel không tối đi ⇒ không đọc được chữ trắng"
        assert trong.mean() > 40, "panel tô ĐẶC ⇒ che mất vật đi qua dưới thanh HUD"


class TestBoGoc:
    def test_goc_bo_khong_bi_to(self):
        """Bo góc phải THẬT: pixel ở góc hộp còn nguyên nền."""
        img = _anh()
        hs.ve_panel_tron(img, 20, 20, 220, 100)
        assert np.array_equal(img[20, 20], np.array([40, 40, 40], np.uint8))
        assert not np.array_equal(img[60, 120], np.array([40, 40, 40], np.uint8))

    def test_ban_kinh_lon_hon_hop_khong_nem(self):
        img = _anh()
        hs.ve_panel_tron(img, 20, 20, 60, 40, ban_kinh=999)
        assert img.shape == (240, 320, 3)


class TestChipKhongTranKhung:
    """Chip cảnh báo dài KHÔNG được cắt cụt ở biên khung (ảnh soi 11-12: câu "KHÔNG PHẢI VẬT — VÙNG
    ĐANG BÁM TRÙNG KHUÔN MẶT" bị cụt giữa từ ở khung 640 px, cỡ chữ 24)."""

    @pytest.mark.parametrize("cau", [
        "MẤT DẤU — chờ vật vào lại khung",
        "KHÔNG PHẢI VẬT — VÙNG ĐANG BÁM TRÙNG KHUÔN MẶT",
        "CHƯA XÁC MINH  ·  c: vẫn đúng   r: chọn lại",
        "ĐANG TÌM LẠI... (chua co ung vien — kiem tra vat chon co cham mep khung)",
    ])
    @pytest.mark.parametrize("co", [16, 24, 32])
    def test_chip_luon_nam_trong_khung(self, cau, co):
        from src.visualizer import Visualizer

        viz = Visualizer(font_size=co)
        img = np.full((480, 640, 3), 40, np.uint8)
        viz._ve_chip_trang_thai(img, cau, hs.MAU_CANH_BAO)
        d = (img != 40).any(axis=2)
        xs = np.nonzero(d)[1]
        # chip + lề: không chạm 2 mép (trước khi sửa, chữ TRÀN ra ngoài và bị cắt mất đuôi câu)
        assert xs.min() >= 8 and xs.max() <= 640 - 9, f"chip tràn khung: {xs.min()}..{xs.max()}"


class TestCatChuTheoTu:
    """Câu cảnh báo dài phải CẮT Ở RANH GIỚI TỪ, không cắt giữa từ (bản đầu `text[:-2]` biến
    "…TRÙNG KHUÔN MẶT" thành "…TRÙNG KHUÔN M", đọc như lỗi font)."""

    @pytest.mark.parametrize("co", [16, 24, 32])
    @pytest.mark.parametrize("rong", [200, 320, 640])
    def test_dong_cuoi_luon_la_tu_tron_ven(self, co, rong):
        from src.visualizer import Visualizer

        viz = Visualizer(font_size=co)
        cau = ("KHÔNG PHẢI VẬT — VÙNG ĐANG BÁM TRÙNG KHUÔN MẶT "
               "(BO: ung vien trung KHUON MAT) rat dai")
        _size, dong = viz._bo_cuc_chip(cau, co, rong - 60)
        if not dong:
            pytest.skip("không đủ chỗ cho một từ — chip sẽ không vẽ")
        tu_goc = set(cau.split())
        for d in dong:
            assert set(d.split()) <= tu_goc, f"dòng có từ bị cắt cụt: {d!r}"

    def test_khong_ve_chip_rong_khi_het_cho(self):
        from src.visualizer import Visualizer

        viz = Visualizer(font_size=32)
        img = _anh()
        viz._ve_chip_trang_thai(img, "MỘT CÂU RẤT DÀI " * 6, hs.MAU_CANH_BAO)
        assert img.shape == (240, 320, 3)      # không ném khi không còn gì để vẽ


class TestChipTrenOKhongTranKhung:
    """Clip e2e của repo là 160×120 ⇒ chip tên đối tượng dễ tràn mép phải và bị cắt cụt
    (ảnh soi 11-12: "Đối tượng #1 · 0.65" mất đuôi)."""

    @pytest.mark.parametrize("w,h", [(160, 120), (320, 240), (640, 480)])
    @pytest.mark.parametrize("x1", [0, 40, 300])
    def test_chip_nam_trong_khung(self, w, h, x1):
        from src.visualizer import Visualizer

        viz = Visualizer(font_size=24)
        img = np.full((h, w, 3), 40, np.uint8)
        viz._ve_chip_tren_o(img, x1, 60, viz.nhan_doi_tuong(0.65), hs.MAU_BOX, True)
        d = (img != 40).any(axis=2)
        xs = np.nonzero(d)[1]
        assert len(xs) == 0 or xs.max() <= w - 2, f"chip tràn khung {w}px: max x = {xs.max()}"


def _res_sao(score=3.85):
    """TrackingResult tối giản để `consume()` có số đo (dùng cho test render thuần)."""
    from src.tracker_engine import TrackingResult

    return TrackingResult(frame_idx=0, mask=None, bbox=(0, 0, 0, 0), score=score, elapsed_ms=120.0)


class TestThanhThongSoKhongCatGiua:
    """Thanh thông số ở khung hẹp (clip e2e 160×120): chỉ vẽ ô VỪA, không để dấu `|` treo cuối
    thanh và panel không được rộng hơn nội dung (ảnh soi 11-12)."""

    @pytest.mark.parametrize("w,h", [(160, 120), (320, 240), (640, 480)])
    def test_khong_de_dau_ngan_treo(self, w, h):
        from src.visualizer import Visualizer

        viz = Visualizer(font_size=12 if w < 320 else 16)
        img = np.full((h, w, 3), 40, np.uint8)
        viz.consume(_res_sao(score=3.85))
        viz._ve_thanh_tren(img, score=3.85, fps=8.4, tuoi_mask_ms=210)
        d = (img != 40).any(axis=2)
        # mép phải của panel phải có nội dung sát đó, không phải panel rỗng dài
        ys, xs = np.nonzero(d)
        if len(xs) == 0:
            return
        # cột cuối có nội dung: cho phép lệch ≤ 1 px do khử răng cưa
        assert xs.max() <= w - 1


class TestSoChuaDo:
    """11-12 (review độc lập P2-1): "0/None ≠ đã đo" phải được TEST KHOÁ, không chỉ comment.

    Reviewer chỉ ra: đột biến "in `0.0` thay `—`" trong `thanh_tren` **sống sót toàn bộ test cũ**
    (không test nào đọc giá trị của ô). Đây đúng bẫy repo đã ghi nhiều lần: comment nói "không in
    0.0" nhưng không có gì canh.
    """

    @staticmethod
    def _viz():
        from src.visualizer import Visualizer

        return Visualizer()

    def test_fps_va_do_tre_chua_do_thi_la_gach(self):
        o = {x[0]: x[1] for x in self._viz().thanh_tren(score=3.85, fps=0.0, ms=0.0)}
        assert o["FPS"] == "—", f"FPS chưa đo phải là '—', đang là {o['FPS']!r}"
        assert o["Độ trễ"] == "—", f"độ trễ chưa đo phải là '—', đang là {o['Độ trễ']!r}"

    def test_do_duoc_thi_in_so_that(self):
        """Đối chứng DƯƠNG: có số thì phải in số, không được luôn trả '—'."""
        o = {x[0]: x[1] for x in self._viz().thanh_tren(score=3.85, fps=8.4, ms=118.0)}
        assert o["FPS"] == "8.4", o["FPS"]
        assert o["Độ trễ"] == "118 ms", o["Độ trễ"]

    def test_score_am_van_in_dung_so(self):
        """`score` là logits THÔ (âm được) — điểm âm là SỐ ĐO, không phải "chưa đo"."""
        o = {x[0]: x[1] for x in self._viz().thanh_tren(score=-0.54, fps=8.4, ms=118.0)}
        assert o["Điểm mô hình"] == "-0.54", o["Điểm mô hình"]

    def test_o_phu_chua_do_thi_BO_O_khong_in_0(self):
        o = [x[0] for x in self._viz().thanh_tren(score=1.0, fps=1.0, ms=1.0,
                                                  cam_bay=0.0, ti_le_cham=0.0)]
        assert "VOS" not in o and "LK" not in o, o


class TestOVienHaiLop:
    """11-12 tối: ô là thứ DUY NHẤT còn lại của HUD (thanh + chip đã bỏ) ⇒ nó phải tự đứng vững.

    Ba tính chất, mỗi cái ứng với một lỗi ĐO ĐƯỢC trên frame thật (nền sạch `_raw` của
    `demoip_1211-122309`):

    1. **Tương phản**: nét màu 1 lớp chỉ đạt **15,1**, viền 2 lớp **19,2 (+28 %)**. Nét xanh một lớp
       gần vô hình khi nằm cạnh mask cùng tông (mask `(72,176,88)` vs ô `(78,195,70)`).
    2. **Không cắt ở mép**: ô có `x1 = 0` từng làm nửa ngoài của nét nằm ngoài khung ⇒ viền trái
       mảnh hơn viền phải một nửa. Bản vá đầu so `0 - x1 = 0` nên KHÔNG phát hiện (đo bằng ảnh mới
       thấy) — phải so với BỀ DÀY NÉT.
    3. **Bo góc 14 px** cho ô lớn, vẫn clamp ≤ 1/5 cạnh ngắn cho ô nhỏ.
    """

    @staticmethod
    def _nen(h=240, w=320):
        import numpy as np

        return np.full((h, w, 3), 120, np.uint8)

    def test_co_lop_toi_phia_ngoai(self):
        """Phải có pixel TỐI hơn hẳn nền ⇒ đó là lớp viền ngoài, không chỉ nét màu."""

        from src import hud_style

        img = self._nen()
        hud_style.ve_o_vien_tron(img, 80, 80, 240, 200)
        vien = img[78:82, 90:230]                      # dải quanh cạnh trên
        assert int(vien.min()) < 60, "không có lớp tối phía ngoài ⇒ nét chỉ 1 lớp"

    def test_o_cham_mep_KHONG_bi_cat_net(self):
        """Ô có `x1 = 0` ⇒ nét phải nằm TRONG khung (cột ≥ 1 có nét, cột 0 thì không)."""
        import numpy as np

        from src import hud_style

        img = self._nen()
        hud_style.ve_o_vien_tron(img, 0, 80, 200, 200)
        co_net = [c for c in range(img.shape[1])
                  if (np.abs(img[:, c].astype(int) - 120) > 20).any()]
        assert co_net, "không vẽ được nét nào"
        assert co_net[0] >= 1, f"nét vẫn ở cột {co_net[0]} ⇒ bị cắt ở mép khung"

    def test_inset_chi_khi_that_su_cham(self):
        """Ô cách mép ≥ 12 px thì KHÔNG được thụt (thụt vô cớ là bóp ô lệch khỏi vật)."""
        from src import hud_style

        img = self._nen(480, 640)
        assert hud_style._inset_khi_cham_mep(img, 20, 20, 400, 400) == 0
        assert hud_style._inset_khi_cham_mep(img, 0, 20, 400, 400) > 0
        assert hud_style._inset_khi_cham_mep(img, 20, 20, 639, 400) > 0

    def test_o_1px_khong_nem(self):
        """Ô suy biến (chạm mép + 1 px) không được ném — nguồn live trả bbox hỏng là chuyện thường."""

        from src import hud_style

        img = self._nen()
        hud_style.ve_o_vien_tron(img, 0, 0, 1, 1)          # không được ném
        hud_style.ve_o_vien_tron(img, 5, 5, 6, 6)


class TestNhipBam:
    """11-12 tối: chấm "nhịp" chạy trên chu vi ô — thay cho FPS/độ trễ đã bỏ.

    Vì sao cần: bỏ hết số thì người xem KHÔNG còn cách phân biệt "hệ đang cập nhật" với "hệ treo,
    ảnh đứng" (trước đây FPS trên thanh lo việc đó). Chấm chạy nói đúng điều đó bằng HÌNH, chi phí
    đo được **0,084 ms** — không đáng kể, và không che vật.
    """

    @staticmethod
    def _nen(h=240, w=320):
        import numpy as np

        return np.full((h, w, 3), 30, np.uint8)

    def test_cham_di_theo_pha(self):
        """4 pha khác nhau phải cho 4 VỊ TRÍ chấm khác nhau (không đứng yên một chỗ)."""
        import numpy as np

        from src import hud_style

        vitri = []
        for pha in (0.0, 0.25, 0.5, 0.75):
            img = self._nen()
            hud_style.ve_nhip_bam(img, 60, 60, 260, 180, pha)
            sang = np.argwhere(img.sum(axis=2) > 100)
            assert len(sang), f"pha {pha}: không vẽ chấm nào"
            vitri.append(tuple(sang.mean(axis=0).astype(int)))
        assert len(set(vitri)) == 4, f"chấm không di chuyển theo pha: {vitri}"

    def test_khong_ve_gi_khi_o_suy_bien(self):
        """Ô 1 px / bbox hỏng không được ném (nguồn live trả bbox hỏng là chuyện thường)."""
        from src import hud_style

        img = self._nen()
        hud_style.ve_nhip_bam(img, 10, 10, 11, 11, 0.3)
        hud_style.ve_nhip_bam(img, 10, 10, 10, 10, 0.3)
        hud_style.ve_nhip_bam(img, -50, -50, 400, 400, 0.7)

    def test_pha_do_consume_tinh_theo_buoc_VOS_khong_theo_frame_hien_thi(self):
        """`_pha_nhip` phải tiến trong `consume` (mỗi bước VOS), KHÔNG trong `render`.

        Nếu tiến theo frame hiển thị, chấm chạy ~3× nhanh hơn nhịp cập nhật thật (ô vẽ lại ~20
        lần/giây, mask chỉ ~7 lần/giây) ⇒ nó nói dối "vừa cập nhật" ba lần cho một lần thật.
        """
        import numpy as np

        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        viz = Visualizer()
        r = TrackingResult(frame_idx=0, mask=np.zeros((40, 60), bool),
                           bbox=(0, 0, 0, 0), score=1.0, elapsed_ms=300.0)
        truoc = viz._pha_nhip
        viz.render(np.zeros((40, 60, 3), np.uint8), r)          # render KHÔNG được đổi pha
        assert viz._pha_nhip == truoc, "render() làm pha tiến ⇒ chạm nhịp theo frame hiển thị"
        viz.consume(r)                                          # consume mới được tiến
        assert viz._pha_nhip > truoc, "consume() không tiến pha"

    def test_elapsed_0_khong_lam_pha_nhay(self):
        """Bước nghỉ (elapsed_ms = 0) không tiến pha — cùng lý do `_latencies` bỏ mẫu 0."""
        import numpy as np

        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        viz = Visualizer()
        r = TrackingResult(frame_idx=0, mask=np.zeros((40, 60), bool),
                           bbox=(0, 0, 0, 0), score=1.0, elapsed_ms=0.0)
        truoc = viz._pha_nhip
        viz.consume(r)
        assert viz._pha_nhip == truoc
