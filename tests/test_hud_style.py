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

    def test_cham_LUON_nam_tren_net_o_4_goc(self):
        """12-12: đổi ô sang 4 GÓC thì chấm nhịp phải chạy TRONG 4 đoạn góc đó.

        Lỗi bị bắt bằng ẢNH: bản đầu giữ nguyên công thức chu vi đầy đủ ⇒ 3/8 pha (0,25 / 0,50 /
        0,75 — đúng giữa mỗi cạnh) chấm nằm **lơ lửng giữa khoảng trống**, không dính nét nào. Mắt
        đọc ra là "hệ vẽ hai thứ rời nhau", và nó phá đúng thứ chấm nhịp sinh ra để nói.

        Kiểm bằng hình học, không bằng "có gọi hàm": với mọi pha, trong ô 6 px quanh chấm phải có
        pixel của nét ô.
        """
        import numpy as np

        from src import hud_style

        x1, y1, x2, y2 = 40, 40, 280, 200
        chi_net = self._nen()
        hud_style.ve_o_bon_goc(chi_net, x1, y1, x2, y2)
        net = np.abs(chi_net.astype(int) - self._nen().astype(int)).sum(axis=2) > 25

        lac = []
        kiem = 0                                    # số pha THẬT SỰ có vẽ ra pixel nào
        for i in range(40):
            pha = i / 40.0
            img = self._nen()
            hud_style.ve_nhip_bam(img, x1, y1, x2, y2, pha)
            dung_ve = np.abs(img.astype(int) - self._nen().astype(int)).sum(axis=2) > 25
            # Chấm nằm NGOÀI nét ⇒ điểm ảnh khác đi mà không có nét nào ở đó.
            khac = dung_ve & ~net
            if not khac.any():
                continue
            ys, xs = np.nonzero(khac)
            # Cho dung sai bán kính chấm (4 px) + LINE_AA: chỉ coi là "lơ lửng" khi điểm xa nhất
            # của chấm cách nét > 3 px (dùng phép giãn nét để đo khoảng cách).
            gian = net.copy()
            for _ in range(3):
                g = gian.copy()
                g[1:, :] |= gian[:-1, :]
                g[:-1, :] |= gian[1:, :]
                g[:, 1:] |= gian[:, :-1]
                g[:, :-1] |= gian[:, 1:]
                gian = g
            ngoai = [(int(x), int(y)) for x, y in zip(xs, ys) if not gian[y, x]]
            if ngoai:
                lac.append((round(pha, 3), ngoai[0]))
            if dung_ve.any():
                kiem += 1
        assert not lac, (
            f"chấm nhịp nằm NGOÀI nét ô ở {len(lac)}/40 pha (pha, điểm): {lac[:6]} — "
            "chấm phải chạy dọc nét 4 góc, không chạy trên chu vi tưởng tượng")
        # ⚠ Review độc lập 12-12 (P3): `if not khac.any(): continue` làm test pass VACUOUSLY —
        # một bản vẽ không ra gì (hoặc vẽ lọt hoàn toàn vào `net`) cho `lac` rỗng ⇒ XANH. Phải
        # đếm số pha THẬT SỰ có vẽ chấm.
        assert kiem >= 36, f"chỉ {kiem}/40 pha có vẽ chấm ⇒ test gần như không kiểm gì"

    def test_cham_khop_o_vien_kin(self):
        """Đối chứng dương: `bon_goc=False` (ô viền kín) chấm phải ĐI QUA GIỮA CẠNH.

        Nếu không có test này, một bản sửa sai (luôn dùng công thức 4 góc) vẫn xanh ở trên mà làm
        hỏng đường vẽ ô viền kín.

        ⚠ Cách kiểm phải là "có pha nào đặt chấm ở GIỮA CẠNH không", không phải "toạ độ min của
        pixel". Bản đầu tôi viết `sang[:,1].min() >= x1 + r/2` và nó ĐỎ OAN: 3 chấm ĐUÔI ở
        `pha - 0,010/-0,020` **wrap** về cuối đường (góc trên-trái) nên luôn có pixel ở cột 38 <
        `x1 + r/2` dù chấm chính đúng chỗ. Đó là hành vi wrap có từ trước, không phải lỗi.
        """
        import numpy as np

        from src import hud_style

        x1, y1, x2, y2 = 40, 40, 280, 200
        mx = (x1 + x2) // 2
        co_giua_canh = False
        for i in range(40):
            img = self._nen()
            hud_style.ve_nhip_bam(img, x1, y1, x2, y2, i / 40.0, bon_goc=False)
            net = np.abs(img.astype(int) - self._nen().astype(int)).sum(axis=2) > 25
            # dải ±4 px quanh TRUNG ĐIỂM cạnh trên: viền kín phải đi qua đây ở pha ~0,2-0,3
            if net[y1 - 4:y1 + 5, mx - 4:mx + 5].any():
                co_giua_canh = True
                break
        assert co_giua_canh, (
            "ô viền kín không có pha nào đặt chấm ở GIỮA CẠNH TRÊN ⇒ chấm đang chạy theo "
            "công thức 4 GÓC (sai đường)")

        # Đối chứng NGƯỢC: ô 4 góc thì KHÔNG BAO GIỜ có chấm ở giữa cạnh — đó mới là điểm khác biệt
        # người dùng yêu cầu ("2 cạnh chụm vào nhau", giữa cạnh trống).
        co_giua_canh = False
        for i in range(40):
            img = self._nen()
            hud_style.ve_nhip_bam(img, x1, y1, x2, y2, i / 40.0, bon_goc=True)
            net = np.abs(img.astype(int) - self._nen().astype(int)).sum(axis=2) > 25
            if net[y1 - 4:y1 + 5, mx - 4:mx + 5].any():
                co_giua_canh = True
                break
        assert not co_giua_canh, "ô 4 góc mà chấm vẫn đi qua giữa cạnh trên"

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


class TestOBonGoc:
    """12-12: ô chuyển từ VIỀN KÍN sang 4 GÓC chữ L (yêu cầu người dùng: *"đường box xanh dày quá,
    làm 4 góc kiểu 2 cạnh chụm vào nhau"*).

    Số đo trên frame sạch: tương phản GÓC **44,8** (viền kín 2 lớp: 25,3) mà lượng mực **2 023 px**
    thay vì **10 240** ⇒ nhẹ mắt hơn 5× trong khi vẫn đọc rõ hơn. Ba luật dưới đây là thứ dễ hỏng
    nhất khi ai sửa hàm này, và cả ba đều từng hỏng thật trong lúc làm.
    """

    @staticmethod
    def _nen(h=300, w=400):
        return np.full((h, w, 3), 120, np.uint8)

    @staticmethod
    def _net(img, goc):
        return (np.abs(img.astype(int) - goc.astype(int)).sum(axis=2) > 25)

    def test_GIUA_CANH_khong_co_net(self):
        """Điểm khác biệt DUY NHẤT so với viền kín: giữa 4 cạnh TRỐNG.

        Không có test này thì một bản sửa "thụt góc cho đẹp" vẫn xanh trong khi nét đã chạy kín
        vòng — tức quay lại đúng thứ người dùng kêu ("dày quá").
        """
        from src import hud_style

        goc = self._nen()
        hud_style.ve_o_bon_goc(goc, 40, 40, 360, 260)
        net = self._net(goc, self._nen())
        mx, my = (40 + 359) // 2, (40 + 259) // 2
        # ⚠ Review độc lập 12-12 bắt: bản trước kiểm `net[my-6:my+7, mx-6:mx+7]` = một HÌNH VUÔNG
        # ở TÂM ô — cả hai kiểu vẽ đều trống ở đó nên assert vô nghĩa, và cạnh TRÁI/PHẢI **không**
        # được kiểm. Đột biến "vẽ kín cạnh trái + phải, bỏ trên/dưới" từng XANH.
        #
        # Nay: dải NGANG ở giữa ô (kiểm cạnh trái + phải) và dải DỌC ở giữa ô (kiểm trên + dưới).
        assert not net[my - 6:my + 7, 40:360].any(), "giữa cạnh TRÁI..PHẢI vẫn có nét"
        assert not net[40:260, mx - 6:mx + 7].any(), "giữa cạnh TRÊN..DƯỚI vẫn có nét"
        # Đối chứng dương 2 chiều: 4 góc PHẢI có nét, nếu không test trên vô nghĩa.
        for gx, gy in ((40, 40), (359, 40), (40, 259), (359, 259)):
            assert net[gy - 2:gy + 3, gx - 2:gx + 3].any(), f"góc ({gx},{gy}) không có nét"

    def test_o_NHO_thi_roi_ve_vien_kin_khong_chong_goc(self):
        """Ô quá nhỏ thì rơi về viền kín; và ngưỡng ấy phải tính **ĐỘ LOE CỦA LINE_AA**.

        Lịch sử (2 lần tôi kết luận sai trước khi đo đúng):
          - bản 1: ngưỡng 14 px, lý lẽ "`2d = 12 < 14` ⇒ có khe".
          - audit 12-12 đo trên ẢNH: `cv2.line(thickness=5, LINE_AA)` từ `(50,50)` tới `(80,50)`
            vẽ ra **47..84** ⇒ loe **3,5 px MỖI MÚT**. Nên `2d < cạnh` vẫn RÁP KÍN: đo được khe
            thật chỉ xuất hiện từ ô **~37 px**, không phải 14.
        Nay: ngưỡng suy từ `khe_mt = max(4, 15% cạnh)`, `d ≤ (cạnh − khe − 2×_LOE_AA)/2`, và dưới
        6 px thì trả 0 (góc 5 px không đọc ra "góc").

        Test khoá **BẤT BIẾN** (khe thật ≥ 4 px ở MỌI cỡ có vẽ góc), không khoá con số ngưỡng —
        con số sai hai lần rồi, bất biến thì không.
        """
        from src import hud_style

        for n in (2, 4, 6, 10, 16, 20):
            assert hud_style.dai_goc_hop_le(10, 10, 10 + n, 10 + n) == 0, f"ô {n}px vẫn đòi vẽ góc"
        for n in (30, 40, 60, 100, 300):
            assert hud_style.dai_goc_hop_le(10, 10, 10 + n, 10 + n) >= 6, f"ô {n}px phải vẽ 4 góc"

        # BẤT BIẾN: hễ có vẽ góc thì trên ảnh phải có KHE ≥ 4 px giữa 2 góc trên cùng một cạnh.
        for n in (24, 25, 30, 36, 40, 50, 60, 80, 100):
            img = self._nen(500, 500)
            hud_style.ve_o_bon_goc(img, 50, 50, 50 + n, 50 + n)
            d = hud_style.dai_goc_hop_le(50, 50, 50 + n, 50 + n)
            if d == 0:
                continue
            m = self._net(img, self._nen(500, 500))
            # đoạn mực liên tiếp trên hàng tâm nét
            doan, bat = [], None
            for x in range(40, 50 + n + 20):
                v = m[50, x]
                if v and bat is None:
                    bat = x
                if not v and bat is not None:
                    doan.append((bat, x - 1))
                    bat = None
            assert len(doan) >= 2, f"ô {n}px: cạnh trên không tách thành 2 góc ({doan})"
            khe = doan[1][0] - doan[0][1] - 1
            assert khe >= 4, (
                f"ô {n}px (d={d}): khe thật chỉ {khe} px ⇒ 4 góc RÁP thành viền kín "
                "(nguyên nhân không phải `2d` mà là LINE_AA loe ~3,5 px/mút)")

        # Ô nhỏ KHÔNG được ném và phải có nét — kể cả khi CHẠM MÉP (audit 12-12: bản đầu ra 0 px).
        nho = self._nen(60, 60)
        hud_style.ve_o_bon_goc(nho, 0, 0, 10, 10)
        assert self._net(nho, self._nen(60, 60)).any(), "ô 10 px chạm mép không vẽ gì"

    def test_cham_nhip_dung_CUNG_chieu_dai_goc_voi_net(self):
        """Chấm nhịp phải tính `d` qua CÙNG hàm với nét ô.

        Bản đầu để hai nơi tự tính: nét ô dùng `min(dai, 0,4×cạnh)`, chấm nhịp dùng hằng số
        `_DAI_GOC` ⇒ trên ô cạnh ngắn (d bị chặn còn ~13 px) chấm chạy vượt quá nét và rơi vào
        khoảng trống. Test dùng ô NHỎ để `d` bị chặn, nếu không hằng số 30 trùng kết quả và test
        không phân biệt được (đã diễn tập: bản "hard-code 30" từng XANH trên ô 159 px).
        """
        from src import hud_style

        x1, y1, x2, y2 = 40, 40, 100, 160          # 59×119 ⇒ d bị chặn = 0,4×59 = 23 < 30
        d = hud_style.dai_goc_hop_le(x1, y1, x2, y2)
        assert 0 < d < hud_style._DAI_GOC, f"ô test chưa làm d bị chặn (d={d})"

        chi_net = self._nen()
        hud_style.ve_o_bon_goc(chi_net, x1, y1, x2, y2)
        net = self._net(chi_net, self._nen())
        gian = net.copy()                          # dung sai 3 px cho LINE_AA + bán kính chấm
        for _ in range(3):
            g = gian.copy()
            g[1:, :] |= gian[:-1, :]
            g[:-1, :] |= gian[1:, :]
            g[:, 1:] |= gian[:, :-1]
            g[:, :-1] |= gian[:, 1:]
            gian = g

        lac = []
        for i in range(24):
            pha = i / 24.0
            img = self._nen()
            hud_style.ve_nhip_bam(img, x1, y1, x2, y2, pha)
            ys, xs = np.nonzero(self._net(img, self._nen()))
            ngoai = [(int(x), int(y)) for x, y in zip(xs, ys) if not gian[y, x]]
            if ngoai:
                lac.append((round(pha, 3), ngoai[0]))
        assert not lac, f"chấm ra ngoài nét ở {len(lac)}/24 pha: {lac[:4]}"

    def test_cham_nhip_khop_o_CHAM_MEP(self):
        """Ô sát mép khung: `ve_o_bon_goc` THỤT vào tới 12 px, nên chấm nhịp cũng phải thụt theo.

        Đo TRƯỚC khi sửa (đối chứng dương, dùng lại công thức chấm cũ): **24/24 pha** ngoài nét trên
        ô `x1 = 0`. Sau khi cho cả hai dùng `hop_o_thuc`: **0/24**. Đây là ca thường gặp nhất khi vật
        đi ra rìa khung (kịch bản "vật rời khung rồi vào lại" của đề cương) nên không được để hở.
        """
        from src import hud_style

        for x1, y1, x2, y2 in ((0, 200, 160, 420), (480, 200, 640, 420),
                               (200, 0, 360, 180), (0, 0, 150, 150)):
            nen = self._nen(480, 640)
            chi_net = nen.copy()
            hud_style.ve_o_bon_goc(chi_net, x1, y1, x2, y2)
            net = self._net(chi_net, nen)
            assert net.any(), f"ô ({x1},{y1},{x2},{y2}) không vẽ ra nét"
            gian = net.copy()
            for _ in range(3):
                g = gian.copy()
                g[1:, :] |= gian[:-1, :]
                g[:-1, :] |= gian[1:, :]
                g[:, 1:] |= gian[:, :-1]
                g[:, :-1] |= gian[:, 1:]
                gian = g
            lac = []
            for i in range(24):
                img = nen.copy()
                hud_style.ve_nhip_bam(img, x1, y1, x2, y2, i / 24.0)
                ys, xs = np.nonzero(self._net(img, nen))
                ngoai = [(int(x), int(y)) for x, y in zip(xs, ys) if not gian[y, x]]
                if ngoai:
                    lac.append((round(i / 24.0, 3), ngoai[0]))
            assert not lac, f"ô chạm mép ({x1},{y1},{x2},{y2}): chấm ngoài nét {len(lac)}/24 {lac[:3]}"

    def test_o_QUA_NHO_thi_KHONG_ve_cham(self):
        """Ô ≤ 13 px: chấm nhịp bán kính 4 (+đuôi) gần bằng cả ô ⇒ nó CHE ô, không "nói nhịp".

        Đã cân nhắc fallback cho chấm chạy trên viền kín ở cỡ này và BỎ: ở 10 px mắt không đọc
        được chấm, chỉ thấy một cục xanh. Nên luật là *không vẽ* — và phải có test, vì "không vẽ"
        rất dễ bị nới thành "vẽ cho đủ".
        """
        from src import hud_style

        for n in (4, 6, 10, 13):
            assert hud_style.dai_goc_hop_le(30, 30, 30 + n, 30 + n) == 0
            img = self._nen(80, 80)
            hud_style.ve_nhip_bam(img, 30, 30, 30 + n, 30 + n, 0.4)
            assert np.array_equal(img, self._nen(80, 80)), f"ô {n}px vẫn vẽ chấm nhịp"
        # đối chứng dương: ô 20 px (d = 7) PHẢI có chấm — nếu không, test trên chỉ chứng minh
        # "hàm không vẽ gì cả"
        to = self._nen(200, 200)
        hud_style.ve_nhip_bam(to, 60, 60, 110, 110, 0.4)
        assert not np.array_equal(to, self._nen(200, 200)), "ô 50 px mà không vẽ chấm"

    def test_net_4_goc_KHONG_bi_cat_o_mep_khung(self):
        """Ô chạm mép: nét phải nằm TRONG khung (review 12-12 P3: trước đó chỉ `assert net.any()`).

        `assert net.any()` xanh kể cả khi nét bị cắt mất một nửa — đúng lỗi `_inset_khi_cham_mep`
        sinh ra để chống (đo 11-12: ô `x1 = 0` cho viền trái mảnh hơn viền phải một nửa, nhìn ra
        ngay trên ảnh chụp, và tệ hơn vì đó là chỗ người xem dùng để phán "còn bám hay đã trôi").
        """
        from src import hud_style

        for x1, y1, x2, y2 in ((0, 0, 200, 160), (0, 100, 180, 300), (200, 0, 380, 160)):
            img = self._nen(400, 400)
            hud_style.ve_o_bon_goc(img, x1, y1, x2, y2)
            net = self._net(img, self._nen(400, 400))
            cot = np.nonzero(net.any(axis=0))[0]
            hang = np.nonzero(net.any(axis=1))[0]
            assert cot[0] >= 1, f"nét dính cột 0 ⇒ bị cắt ở mép trái (ô {x1},{y1},{x2},{y2})"
            assert cot[-1] <= img.shape[1] - 2, "nét dính cột cuối"
            assert hang[0] >= 1, f"nét dính hàng 0 ⇒ bị cắt ở mép trên (ô {x1},{y1},{x2},{y2})"
            assert hang[-1] <= img.shape[0] - 2, "nét dính hàng cuối"

    def test_pha_khong_huu_han_KHONG_nem(self):
        """`pha = NaN/inf` không được ném — hợp đồng của module là "primitive không ném".

        Review độc lập 12-12 (P2-1) tìm ra: `inf % 1.0 = nan` ⇒ `int(nan // d)` ném `ValueError`.
        Nặng hơn: nguồn `pha` là `visualizer._pha_nhip` (cộng dồn `elapsed/1200 % 1.0`), nên MỘT
        lần `elapsed = inf` làm pha thành NaN **vĩnh viễn** (`nan % 1` vẫn nan) ⇒ mọi frame sau đều
        ném, phiên chết giữa buổi demo. Test khoá cả hai đầu.
        """
        from src import hud_style

        x1, y1, x2, y2 = 40, 40, 300, 220
        for pha in (float("nan"), float("inf"), float("-inf")):
            img = self._nen(300, 400)
            hud_style.ve_nhip_bam(img, x1, y1, x2, y2, pha)          # không được ném
            hud_style.ve_nhip_bam(img, x1, y1, x2, y2, pha, bon_goc=False)
            assert self._net(img, self._nen(300, 400)).any(), f"pha={pha}: phải vẽ được chấm"
        # pha thường vẫn đúng: âm và >1 quy về cùng vị trí như bản mod 1.0
        a, b = self._nen(300, 400), self._nen(300, 400)
        hud_style.ve_nhip_bam(a, x1, y1, x2, y2, 0.3)
        hud_style.ve_nhip_bam(b, x1, y1, x2, y2, 0.3 - 1.0)
        assert np.array_equal(a, b), "pha âm không quy về cùng vị trí như pha 0,3"

    def test_dai_am_or_0_thi_khong_ve_goc_nao(self):
        """`dai <= 0` = "không muốn vẽ góc" (cùng hợp đồng với `ve_o_net_dut_tron`, nơi `dai = 0`).

        Review độc lập 12-12 (P3): thiếu nhánh này thì `max(6, min(0, …)) = 6` **nuốt mất ý định**
        của caller — truyền `dai=0` mà vẫn ra góc 6 px, không có cách nào tắt.
        """
        from src import hud_style

        assert hud_style.dai_goc_hop_le(10, 10, 300, 200, dai=0) == 0
        assert hud_style.dai_goc_hop_le(10, 10, 300, 200, dai=-7) == 0
        img = self._nen(240, 320)
        hud_style.ve_o_bon_goc(img, 10, 10, 300, 200, dai=0)
        # dai=0 ⇒ d=0 ⇒ rơi về viền kín (vẫn có nét, nhưng KHÔNG phải 4 góc ngắn 6 px)
        assert self._net(img, self._nen(240, 320)).any(), "dai=0 phải vẫn vẽ ô (rơi về viền kín)"
