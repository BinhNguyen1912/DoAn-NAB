"""Test phát hiện "đổi danh tính" — chọn mặt A, A trốn thì nó nhảy sang mặt B.

Nguyên nhân: SAM 2 bám *vật thể* bằng bộ nhớ; khi A bị che, bộ nhớ mơ hồ và mô hình có thể
bắt sang vật thể giống nhất (B). Đây là giới hạn "re-identification" (ngoài phạm vi spec),
nhưng hệ thống phải **cảnh báo** thay vì âm thầm bám sai.
"""

from src.identity_guard import is_suspect_switch


class TestIsSuspectSwitch:
    def test_dung_yen_khong_canh_bao(self):
        assert is_suspect_switch((100, 100, 160, 160), (102, 101, 162, 161), (480, 640)) is False

    def test_nhay_sang_goc_khung_khac_la_nghi_ngo(self):
        # người A ở trái, bỗng "bám" sang người B ở phải
        assert is_suspect_switch((40, 100, 120, 200), (500, 100, 600, 200), (480, 640)) is True

    def test_nhay_vua_phai_trong_nguong_khong_canh_bao(self):
        # di chuyển 60 px trên khung rộng 640 (~9% chiều ngang) — người đi bộ bình thường
        assert is_suspect_switch((100, 100, 160, 160), (160, 110, 220, 170), (480, 640)) is False

    def test_bbox_rong_khong_xet(self):
        assert is_suspect_switch((0, 0, 0, 0), (500, 100, 600, 200), (480, 640)) is False
        assert is_suspect_switch((100, 100, 160, 160), (0, 0, 0, 0), (480, 640)) is False

    def test_vat_the_bay_ngang_nhanh_bi_nghi_ngo_dung(self):
        """Chim/bóng bay nhanh thật cũng bị cảnh báo — chấp nhận: cảnh báo chỉ là 'nghi ngờ'."""
        assert is_suspect_switch((10, 10, 40, 40), (600, 10, 630, 40), (480, 640)) is True

    def test_nguong_tuy_chinh(self):
        prev, cur = (100, 100, 160, 160), (200, 100, 260, 160)   # nhảy 100 px
        assert is_suspect_switch(prev, cur, (480, 640), max_jump_ratio=0.5) is False
        assert is_suspect_switch(prev, cur, (480, 640), max_jump_ratio=0.05) is True


class TestIdentityWatch:
    """Cổng "nghi đổi đối tượng" **CÓ NHỚ** (21-11).

    Vì sao có latch: đo trên phiên thật `demoip_1121-121732`, cổng nhảy báo ĐÚNG ở f178 khi hệ bám
    sang cửa/tường be cùng tông, nhưng sau cú nhảy chuyển động lại mượt nên cổng KHÔNG báo lại —
    hệ vẫn vẽ mask sai thêm 65 frame. Cảnh báo 1 lần mà không nhớ là cảnh báo vô dụng.
    """

    def test_bao_mot_lan_roi_giu_trang_thai(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch()
        a, b, c = (100, 100, 200, 200), (105, 102, 205, 202), (500, 400, 600, 480)
        assert w.update(a, b, (480, 640)) is False        # đi tiếp bình thường
        assert w.nghi is False
        assert w.update(b, c, (480, 640)) is True         # nhảy > 200 px ⇒ nghi
        assert w.nghi is True
        # Frame sau KHÔNG nhảy nữa nhưng vẫn phải báo nghi (đúng ca f179 của phiên thật)
        assert w.update(c, (502, 402, 602, 478), (480, 640)) is True
        assert w.nghi is True

    def test_reset_xoa_trang_thai(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch()
        w.update((100, 100, 200, 200), (600, 400, 620, 480), (480, 640))
        assert w.nghi is True
        w.reset()
        assert w.nghi is False
        assert w.update((100, 100, 200, 200), (103, 103, 203, 203), (480, 640)) is False

    def test_o_rong_khong_bi_coi_la_doi_doi_tuong(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch()
        # mất dấu → hiện lại ở chỗ khác: KHÔNG phải "đổi danh tính" (luật của is_suspect_switch)
        assert w.update((100, 100, 200, 200), (0, 0, 0, 0), (480, 640)) is False
        assert w.update((0, 0, 0, 0), (600, 400, 620, 480), (480, 640)) is False
        assert w.nghi is False


class TestSearchWindowMotionGate:
    """Ticket 02: Ràng buộc không gian chuyển động dựa trên kích thước & LK velocity."""

    def test_search_window_radius_vat_nho_chat_hon_vat_to(self):
        from src.identity_guard import search_window_radius

        frame_shape = (480, 640)  # diagonal = 800
        small_box = (100, 100, 140, 140)  # size = 40
        big_box = (100, 100, 300, 300)    # size = 200

        r_small = search_window_radius(small_box, frame_shape)
        r_big = search_window_radius(big_box, frame_shape)

        assert r_small < r_big
        assert r_small < 120.0  # chặt hơn ngưỡng 200 px (25%) cũ rất nhiều
        assert r_big <= 200.0   # không vượt trần 25% đường chéo

    def test_search_window_mo_rong_theo_lk_velocity(self):
        from src.identity_guard import search_window_radius

        box = (100, 100, 150, 150)
        frame_shape = (480, 640)
        r_tinh = search_window_radius(box, frame_shape, lk_velocity=None)
        r_dong = search_window_radius(box, frame_shape, lk_velocity=(30.0, 40.0))  # mag = 50

        assert r_dong > r_tinh
        assert abs((r_dong - r_tinh) - 50.0) < 1e-3

    def test_ca_remote_nhay_114px_bi_chan_boi_search_window(self):
        """Ca remote trắng máy lạnh (f109->f110 trong track_identity.py): nhảy 114 px phải bị chặn."""
        from src.identity_guard import is_suspect_switch

        prev_remote = (200, 200, 250, 250)  # size = 50 px
        jumped_wall = (314, 200, 364, 250)  # nhảy 114 px sang tường/máy lạnh
        frame_shape = (480, 640)

        assert is_suspect_switch(prev_remote, jumped_wall, frame_shape) is True

    def test_di_chuyen_theo_huong_lk_khong_bi_nghi_oan(self):
        """Vật di chuyển 60 px nhưng có LK xác nhận cùng hướng thì KHÔNG bị báo oan."""
        from src.identity_guard import is_suspect_switch

        prev = (100, 100, 150, 150)
        cur = (160, 100, 210, 150)  # dịch 60 px theo trục x
        frame_shape = (480, 640)
        lk_vel = (58.0, 0.0)

        assert is_suspect_switch(prev, cur, frame_shape, lk_velocity=lk_vel) is False



class TestIdentityWatchTuHaMuc:
    """Trạng thái THỨ BA (24-11): `nghi` → `chua_xac_minh` sau `settle_steps` bước ổn định.

    Vì sao phải có (đo phiên `demoip_1124-125109`, 246 frame): cổng báo đúng ở f137 (ô nhảy sang
    tóc), rồi hệ **tự bám lại đúng vật** ở t≈40 s, nhưng latch chỉ xoá được bằng `r`/`c`/reacquire
    (re-ID đang TẮT) ⇒ **109/246 = 44,3 % phiên** chỉ có ô nét đứt. Replay **22 phiên ĐO ĐƯỢC /
    4 346 frame**: ẩn 32,67 % → 4,16 % (còn mask 29,71 % → 3,38 %); 28,51 % frame chuyển sang "chưa
    xác minh" (`data/replay_latch_settle_2026-11-24_metrics.json`). ĐỪNG trích "20,17 % → 2,57 %":
    số đó trộn 17 phiên thiếu cột `mask_area` (AGENTS §6).
    """

    A = (100, 100, 200, 200)
    B = (600, 400, 620, 480)      # nhảy vô lý

    def _nghi(self, settle=8):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(settle_steps=settle)
        w.update(self.A, (105, 102, 205, 202), (480, 640))
        assert w.update((105, 102, 205, 202), self.B, (480, 640)) is True
        return w

    def test_du_so_buoc_on_dinh_thi_ha_muc(self):
        from src.identity_guard import TRANG_THAI_CHUA_XAC_MINH, TRANG_THAI_NGHI

        w = self._nghi(settle=3)
        assert w.trang_thai == TRANG_THAI_NGHI
        b2 = (601, 401, 621, 479)
        assert w.update(self.B, b2, (480, 640)) is True          # bước 1
        assert w.update(b2, (602, 402, 620, 478), (480, 640)) is True   # bước 2
        assert w.update((602, 402, 620, 478), (603, 403, 619, 477), (480, 640)) is False
        assert w.trang_thai == TRANG_THAI_CHUA_XAC_MINH
        assert w.nghi is False and w.chua_xac_minh is True

    def test_mask_rong_khong_tinh_la_on_dinh(self):
        from src.identity_guard import TRANG_THAI_NGHI

        w = self._nghi(settle=2)
        # Không có mask = không có gì để tin ⇒ KHÔNG được hạ mức (nếu hạ, hệ vẽ một vùng không tồn tại)
        for _ in range(10):
            assert w.update(self.B, (0, 0, 0, 0), (480, 640), co_mask=False) is True
        assert w.trang_thai == TRANG_THAI_NGHI

    def test_nhay_lai_trong_luc_chua_xac_minh_quay_ve_nghi(self):
        from src.identity_guard import TRANG_THAI_NGHI

        w = self._nghi(settle=1)
        assert w.update(self.B, (601, 401, 621, 479), (480, 640)) is False   # hạ mức
        assert w.chua_xac_minh is True
        assert w.update((601, 401, 621, 479), (100, 60, 140, 200), (480, 640)) is True
        assert w.trang_thai == TRANG_THAI_NGHI

    def test_settle_0_la_hanh_vi_cu_an_toi_het_phien(self):
        from src.identity_guard import TRANG_THAI_NGHI

        w = self._nghi(settle=0)
        for i in range(20):
            w.update((600 + i, 400, 620, 480), (601 + i, 401, 621, 479), (480, 640))
        assert w.trang_thai == TRANG_THAI_NGHI     # tái lập được số của phiên trước 24-11
        assert w.chua_xac_minh is False

    def test_reset_ve_ok_tu_ca_hai_trang_thai(self):
        from src.identity_guard import TRANG_THAI_OK

        for buoc in (0, 1):
            w = self._nghi(settle=1)
            for i in range(buoc):
                w.update((600, 400, 620, 480), (601, 401, 621, 479), (480, 640))
            w.reset()
            assert w.trang_thai == TRANG_THAI_OK
            assert w.nghi is False and w.chua_xac_minh is False

    def test_settle_am_bi_kep_ve_0_khong_crash(self):
        """`settle_steps` âm ⇒ kẹp về 0 (= hành vi cũ), KHÔNG ném và KHÔNG hạ mức ngầm."""
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(settle_steps=-5)
        assert w.settle_steps == 0
        w.update(self.A, (105, 102, 205, 202), (480, 640))
        assert w.update((105, 102, 205, 202), self.B, (480, 640)) is True
        for i in range(20):
            w.update((600 + i, 400, 620, 480), (601 + i, 401, 621, 479), (480, 640))
        assert w.chua_xac_minh is False


class TestTaiBamSauKhiVatRoiKhung:
    """24-11 (người dùng báo, phiên `demoip_1124-193026`): *"ra khung khoảng 10 s, đưa vào khung lại

    thì bị nghi, từ đó không nhận diện lại nữa"*. Đọc CSV phiên đó: 15 frame `mask_area = 0` liền
    (f248–262), rồi f263 model trả một **mẩu rác 559 px** (0,346× tham chiếu), rồi f264 trả mask thật
    24 100 px ở chỗ khác ⇒ cổng chấm "nhảy" giữa MẨU RÁC và VẬT ⇒ báo nghi ⇒ latch giữ tới hết phiên
    (**132/404 frame = 32,7 %** chỉ còn ô nét đứt "chưa xác minh").
    Luật: vật rời khung rồi vào lại là **phiên bám mới** — không có cú nhảy nào để chấm.
    """

    A = (100, 100, 200, 200)       # vật lúc đầu
    B = (500, 300, 600, 480)       # chỗ khác hẳn (> 200 px) — nếu chấm sẽ bị coi là "nhảy"
    M = (300, 200, 380, 260)       # mẩu rác của lần dò lại (như f263)

    def test_vang_dai_roi_vao_lai_khong_bao(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(lost_reset_streak=3, reacq_grace_steps=2)
        w.update(self.A, self.A, (480, 640))
        for _ in range(5):                                   # 5 bước vắng (như f248–262)
            w.update(self.A, (0, 0, 0, 0), (480, 640), co_mask=False)
        assert w.nghi is False
        assert w.update((0, 0, 0, 0), self.M, (480, 640)) is False     # mẩu rác: miễn chấm
        assert w.vua_bao is False
        assert w.update(self.M, self.B, (480, 640)) is False           # bước 2 của phiên mới: miễn
        assert w.vua_bao is False
        assert w.nghi is False      # KHÔNG được bật latch — đây là điều người dùng thấy

    def test_het_grace_thi_cham_lai_nhu_cu(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(lost_reset_streak=3, reacq_grace_steps=2)
        for _ in range(4):
            w.update(self.A, (0, 0, 0, 0), (480, 640), co_mask=False)
        w.update((0, 0, 0, 0), self.B, (480, 640))           # bước 1 (miễn)
        w.update(self.B, (502, 302, 602, 478), (480, 640))   # bước 2 (miễn)
        # Sau grace: cú nhảy THẬT vẫn phải bị bắt (đừng "sửa" bằng cách tắt cổng)
        assert w.update((502, 302, 602, 478), self.A, (480, 640)) is True
        assert w.vua_bao is True

    def test_nhap_nhay_1_2_frame_van_cham(self):
        """Ngưỡng 3 frame vắng là ranh giới với NHẤP NHÁY: ca báo đúng `125109#137` chỉ vắng **1** frame."""
        from src.identity_guard import IdentityWatch

        for so_vang in (1, 2):
            w = IdentityWatch(lost_reset_streak=3, reacq_grace_steps=2)
            w.update(self.A, self.A, (480, 640))
            for _ in range(so_vang):
                w.update(self.A, (0, 0, 0, 0), (480, 640), co_mask=False)
            w.update((0, 0, 0, 0), self.M, (480, 640))       # mask trở lại
            assert w.update(self.M, self.B, (480, 640)) is True, \
                f"vắng {so_vang} frame là nhấp nháy ⇒ cú nhảy sau đó vẫn phải bị chấm"

    def test_tai_bam_xoa_latch_nghi(self):
        """Đường lui duy nhất khi re-ID TẮT: vật rời khung rồi vào lại ⇒ hết nghi (không kẹt vĩnh viễn)."""
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(lost_reset_streak=3, reacq_grace_steps=2)
        w.update(self.A, self.B, (480, 640))
        assert w.nghi is True
        for _ in range(6):
            w.update(self.B, (0, 0, 0, 0), (480, 640), co_mask=False)
        w.update((0, 0, 0, 0), self.A, (480, 640))
        assert w.nghi is False and w.trang_thai == "ok"

    def test_tat_bang_0_la_hanh_vi_truoc_24_11(self):
        """`lost_reset_streak=0` phải tái lập được số cũ (báo oan ngay sau khi vắng)."""
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(lost_reset_streak=0)
        for _ in range(5):
            w.update(self.A, (0, 0, 0, 0), (480, 640), co_mask=False)
        w.update((0, 0, 0, 0), self.M, (480, 640))
        assert w.update(self.M, self.B, (480, 640)) is True


class TestBannerDiTheoTrangThaiLatch:
    """24-11: banner "đổi đối tượng" phải tắt khi latch được xoá TỪ BÊN TRONG `watch.update`

    (tái bám sau khi vật rời khung). Bản cũ gán `switch = watch.nghi or switch` (sticky) ⇒ sau khi
    latch tự xoá, banner treo trên màn hình trong khi mask đã vẽ lại bình thường.
    """

    def test_source_khong_dinh_sticky(self):
        import inspect

        from src import live_pipeline as lp
        from src import smooth_display as sd

        for mod in (sd, lp):
            src = inspect.getsource(mod)
            assert "switch = watch.nghi or switch" not in src, \
                f"{mod.__name__}: `switch` còn dính sticky ⇒ banner không tắt khi latch tự xoá"


class TestBienCuaNguongVang:
    """Biên của `lost_reset_streak` — **TỔNG HỢP**, lấy ô của ca thật làm nguyên liệu.

    Vì sao tổng hợp: phiên `demoip_1121-121732` (cú báo đúng f178) **không tái lập được** bằng replay
    hiện tại — CSV không có cột `nghi_doi_tuong` và f178 là `reacquired=1` (re-ID bật) nên đường CLI đi
    nhánh `watch.reset()`; `data/eval_gate_rules_*` cho phiên đó `fire = 0` với **mọi** luật. Vì thế
    đây KHÔNG phải "chứng minh ngưỡng 3 giữ ca 121732" — nó chỉ khoá **biên**: `>= 3` (không phải
    `> 3`) và `1–2` bước vắng vẫn phải bị chấm. Test đỏ nếu ai đổi `>=` thành `>` hoặc hạ ngưỡng.
    """

    MOC = (566, 130, 656, 383)     # ô của ô-chai trước khi vắng (tâm ~611,256)
    NHay = (376, 42, 476, 121)     # f178: ô nhảy sang vùng khác hẳn

    def test_vua_bao_doc_duoc_truoc_lan_update_dau(self):
        """Property công khai ⇒ phải đọc được trên instance MỚI (không `AttributeError`).

        Review vòng 4: xoá `self._vua_bao = False` trong `__init__` thì không test nào đỏ.
        """
        from src.identity_guard import IdentityWatch

        assert IdentityWatch().vua_bao is False

    def test_vang_dung_2_frame_van_bi_cham(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(lost_reset_streak=3)
        w.update(self.MOC, self.MOC, (480, 640))
        for _ in range(2):                                    # f176–177: 2 frame rỗng
            w.update(self.MOC, (0, 0, 0, 0), (480, 640), co_mask=False)
        w.update((0, 0, 0, 0), self.NHay, (480, 640))          # f178
        assert w.update(self.NHay, self.MOC, (480, 640)) is True, (
            "vắng 2 frame < ngưỡng 3 ⇒ cú nhảy vẫn phải bị chấm "
            "(VÍ DỤ BIÊN — test tổng hợp; ca thật 121732 KHÔNG tái lập được bằng replay)")

    def test_bien_dung_3_frame_la_tai_bam(self):
        """`>= 3` (không phải `> 3`): đúng 3 frame vắng đã là phiên bám mới."""
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(lost_reset_streak=3, reacq_grace_steps=2)
        w.update(self.MOC, self.MOC, (480, 640))
        for _ in range(3):
            w.update(self.MOC, (0, 0, 0, 0), (480, 640), co_mask=False)
        w.update((0, 0, 0, 0), self.NHay, (480, 640))
        assert w.update(self.NHay, self.MOC, (480, 640)) is False
        assert w.vua_bao is False


class TestBuocVosKhongPhaiFrameHienThi:
    """24-11 (review độc lập P1): đường web gọi `update()` mỗi frame PHÁT, mà `vos_every>1` ⇒ cùng một

    kết quả VOS lặp ~3,5 lần ⇒ `lost_reset_streak`/`reacq_grace_steps`/`settle_steps` co lại 3,5 lần
    (một VOS rỗng là reset; grace hết hạn trước bước VOS kế nên cú "mẩu rác → vật" vẫn bị chấm).
    """

    A = (100, 100, 200, 200)
    M = (300, 200, 380, 260)
    B = (500, 300, 600, 480)

    def test_lap_lai_cung_ket_qua_VOS_khong_dem_buoc(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(lost_reset_streak=3, reacq_grace_steps=2)
        w.update(self.A, self.A, (480, 640))
        # MỘT kết quả VOS rỗng, phát 3 lần (vos_every=3): 1 bước + 2 frame hiển thị lặp lại
        w.update(self.A, (0, 0, 0, 0), (480, 640), co_mask=False, buoc_moi=True)
        for _lap in range(2):
            w.update(self.A, (0, 0, 0, 0), (480, 640), co_mask=False, buoc_moi=False)
        # `_lost` phải là 1, KHÔNG phải 3 ⇒ chưa đủ ngưỡng ⇒ không reset
        assert w.update((0, 0, 0, 0), self.M, (480, 640), buoc_moi=False) is False
        # bước VOS mới đầu tiên sau khi vắng: vẫn chưa đủ 3 bước ⇒ KHÔNG phải phiên bám mới
        w.update((0, 0, 0, 0), self.M, (480, 640), buoc_moi=True)
        assert w.update(self.M, self.B, (480, 640), buoc_moi=True) is True, \
            "vắng 1 bước VOS (dù 3 frame hiển thị) là NHẤP NHÁY ⇒ cú nhảy vẫn phải bị chấm"

    def test_grace_khong_het_han_truoc_buoc_vos_ke(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(lost_reset_streak=3, reacq_grace_steps=2)
        for _ in range(4):
            w.update(self.A, (0, 0, 0, 0), (480, 640), co_mask=False, buoc_moi=True)
        # bước VOS 1 của phiên mới = mẩu rác, phát 4 frame hiển thị
        w.update((0, 0, 0, 0), self.M, (480, 640), buoc_moi=True)
        for _lap in range(3):
            w.update((0, 0, 0, 0), self.M, (480, 640), buoc_moi=False)
        # bước VOS 2 = mask thật 24k px ⇒ phải vẫn được MIỄN (grace tính theo BƯỚC VOS)
        assert w.update(self.M, self.B, (480, 640), buoc_moi=True) is False
        assert w.vua_bao is False

    def test_buoc_moi_false_khong_doi_trang_thai(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch()
        w.update(self.A, self.B, (480, 640))
        assert w.nghi is True
        truoc = (w._lost, w._grace, w._settle, w.trang_thai)
        for _ in range(5):
            assert w.update(self.B, self.A, (480, 640), buoc_moi=False) is True
        assert (w._lost, w._grace, w._settle, w.trang_thai) == truoc, \
            "`buoc_moi=False` là NO-OP: không được đổi bộ đếm nào (review vòng 2, P3)"
        assert w.vua_bao is False, "`vua_bao` là cờ của LẦN GỌI NÀY (không phải của bước trước)"


class TestBuocVosDaiBatThuong:
    """25-11 (phiên `demoip_1125-084425`): máy bị chiếm ⇒ **2004 ms/bước** (bình thường 137 ms).

    Cổng báo oan ở f3: tâm nhảy **239 px** > trần **200 px**, nhưng 239 px trong **851 ms** chỉ là
    **281 px/s** — tay cầm vật đi bình thường. Ngưỡng hiện tại tính **px/BƯỚC** nên máy càng chậm càng
    dễ báo oan. Luật: bước > 0,5 s ⇒ nới theo THỜI GIAN (`1500 px/s × dt`, trần 0,35·đường chéo).
    **KHÔNG** phải nới trần vô điều kiện (đo 24-11: 0,25→0,30 làm MẤT ca báo đúng).
    """

    PREV = (368, 153, 469, 405)      # f2 của phiên 25-11
    CUR = (115, 201, 259, 479)       # f3 — tâm nhảy 239 px
    SHAPE = (480, 640)

    def test_buoc_ngan_van_bao_nhu_cu(self):
        from src.identity_guard import is_suspect_switch

        assert is_suspect_switch(self.PREV, self.CUR, self.SHAPE, step_seconds=0.14) is True

    def test_buoc_dai_bat_thuong_thi_khong_bao(self):
        from src.identity_guard import is_suspect_switch

        # 851 ms: 239 px / 0,851 s = 281 px/s — chậm hơn nhiều so với 1500 px/s
        assert is_suspect_switch(self.PREV, self.CUR, self.SHAPE, step_seconds=0.851) is False

    def test_buoc_dai_nhung_nhay_that_thi_van_bao(self):
        """Nới theo thời gian KHÔNG có nghĩa là tha hết: nhảy 600 px trong 1 s vẫn vô lý."""
        from src.identity_guard import is_suspect_switch

        assert is_suspect_switch((10, 10, 80, 80), (560, 400, 630, 470), self.SHAPE,
                                 step_seconds=1.0) is True

    def test_buoc_dai_khong_noi_qua_tran_0_35(self):
        from src.identity_guard import search_window_radius

        # bước 10 s: 1500×10 = 15 000 px, nhưng trần là 0,35 × đường chéo = 280 px
        assert search_window_radius((100, 100, 200, 300), self.SHAPE,
                                    step_seconds=10.0) <= 0.35 * 800 + 1e-6

    def test_nguoi_dung_tu_siet_ratio_thi_khong_bi_noi(self):
        """`--max-jump-ratio` là cờ CHẨN ĐOÁN của demo — luật mới không được đè lên lựa chọn đó."""
        from src.identity_guard import search_window_radius

        chat = search_window_radius((100, 100, 200, 300), self.SHAPE,
                                    max_jump_ratio=0.10, step_seconds=2.0)
        assert chat <= 0.10 * 800 + 1e-6

    def test_step_seconds_none_la_hanh_vi_cu(self):
        from src.identity_guard import is_suspect_switch, search_window_radius

        a = search_window_radius((100, 100, 200, 300), self.SHAPE)
        b = search_window_radius((100, 100, 200, 300), self.SHAPE, step_seconds=0.3)
        assert abs(a - b) < 1e-6
        assert is_suspect_switch(self.PREV, self.CUR, self.SHAPE) is True


class TestRoundTripNhayRoiQuayVe:
    """25-11: "cú nhảy RỒI QUAY VỀ chỗ cũ" ≠ "mất vật" ⇒ xoá nghi.

    Vì sao: phiên `data/demoip_1125-100334` — cổng báo ở f114 (tâm nhảy **229 px** sang vùng
    phantom) rồi **f115 quay lại cách chỗ cũ 47 px**; vật CHƯA hề đổi, nhưng đường `--no-reid` không
    có re-ID reacquire nên latch **không có đường tự xoá** ⇒ **33 frame (20,6 %) chỉ vẽ viền nét đứt**.
    Người dùng: *"nghi cũng đúng vật, chưa cập nhật thành box đỏ"*.

    Số khoá trong test lấy từ replay trên **chính code này** (`IdentityWatch` + `_nhay` của
    `scripts/eval_gate_rules.py`, dữ liệu `data/*_metrics.csv` đã commit) — không chép từ script /tmp.
    """

    SHAPE = (480, 640)

    @staticmethod
    def _replay(ten, k):
        """Replay 1 CSV thật ⇒ (số frame nghi, số frame chưa-xác-minh, số lần bao, số lần round-trip)."""
        import sys
        from pathlib import Path

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
        import eval_gate_rules as E

        from src.identity_guard import TRANG_THAI_CHUA_XAC_MINH, TRANG_THAI_NGHI, IdentityWatch

        rows = E.doc_cot(str(Path(__file__).resolve().parents[1] / "data" / ten))
        w = IdentityWatch(round_trip_steps=k)
        an = chua = 0
        fires = []
        prev = None
        for r in rows:
            co = r["mask_area"] is not None and r["mask_area"] > 0
            nhay = E._nhay(prev, r["bbox"], r["dt"], "hien_tai")
            truoc = w.nghi
            w.update(prev or E.ZERO, r["bbox"], E.FRAME_SHAPE, co_mask=co, nhay=nhay)
            if w.nghi and not truoc:
                fires.append(r["frame_idx"])
            an += 1 if w.trang_thai == TRANG_THAI_NGHI else 0
            chua += 1 if w.trang_thai == TRANG_THAI_CHUA_XAC_MINH else 0
            prev = r["bbox"] if co else E.ZERO
        return an, chua, fires, w.so_lan_round_trip

    def test_phien_bi_phan_nan_an_9_thanh_1(self):
        """100334: ẩn 9 → 1, chưa-xác-minh 33 → **0** (đây là toàn bộ khiếu nại của người dùng)."""
        an0, chua0, fires0, rt0 = self._replay("demoip_1125-100334_metrics.csv", 0)
        an2, chua2, fires2, rt2 = self._replay("demoip_1125-100334_metrics.csv", 2)
        assert (an0, chua0, rt0) == (9, 33, 0)
        assert (an2, chua2, rt2) == (1, 0, 1)
        assert fires2 == fires0 == [114], "vẫn phải BÁO (không được nuốt cảnh báo), chỉ xoá khi quay về"

    def test_khong_doi_mot_frame_nao_tren_10_phien_co_nhan(self):
        """Điều kiện an toàn số 1: 10 phiên đóng băng (1 509 frame) phải Y HỆT.

        Nếu luật này làm đổi bất kỳ frame nào trên bộ có nhãn thì nó đang xoá nghi ở chỗ không ai
        kiểm được — dừng lại, đừng ship.
        """
        import json
        from pathlib import Path

        repo = Path(__file__).resolve().parents[1]
        phien = json.loads((repo / "data" / "eval_gate_config_list.json").read_text(encoding="utf-8"))
        tong = {0: 0, 2: 0}
        for ten in phien["phien"]:
            for k in (0, 2):
                an, chua, _fires, _rt = self._replay(ten, k)
                tong[k] += an + chua
        assert tong[0] == tong[2] == 120, f"đổi số frame bị giảm hiển thị: {tong}"

    def test_7_ca_bao_dung_giu_nguyen_va_ca_oan_khong_bi_xoa(self):
        """Điều kiện an toàn số 2: 7/7 ca báo ĐÚNG giữ nguyên; ca báo OAN đã xác nhận (`085815#47`)
        **vẫn báo** ⇒ cấm bán luật này như "đã sửa báo oan"."""
        import sys
        from pathlib import Path

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
        import eval_gate_rules as E

        for k in (0, 2):
            giu = 0
            for ten, f in E.CA_DUNG:
                _an, _chua, fires, _rt = self._replay(ten, k)
                giu += 1 if f in fires else 0
            assert giu == 7, f"k={k}: mất ca báo đúng ({giu}/7)"
        _an, _chua, fires_sai, _rt = self._replay("demoip_1125-085815_metrics.csv", 2)
        assert 47 in fires_sai, "ca báo OAN đã xác nhận bị luật này XOÁ ⇒ luật đang xoá cả cảnh báo thật"

    def test_k8_bat_dau_xoa_ca_that(self):
        """`k=8` xoá ca thật ở `144057` (37/48 → 28/18) ⇒ 8 KHÔNG phải mức an toàn, đừng nâng."""
        a0, c0, _f, _r = self._replay("demoip_1124-144057_metrics.csv", 0)
        a8, c8, _f, _r = self._replay("demoip_1124-144057_metrics.csv", 8)
        assert (a0, c0) == (37, 48)
        assert (a8, c8) == (28, 18), "k=8 đổi hành vi ở phiên có ca báo đúng ⇒ phải khoá lại"

    # ── unit: cơ chế ─────────────────────────────────────────────────────────────────────────
    def test_don_gian_nhat_nhay_roi_ve(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(round_trip_steps=2)
        goc = (340, 200, 480, 320)
        w.update(goc, goc, self.SHAPE)                       # bước đầu: mốc
        assert w.update(goc, (207, 383, 313, 479), self.SHAPE) is True    # nhảy đi (229 px)
        assert w.nghi
        assert w.update((207, 383, 313, 479), (350, 210, 470, 315), self.SHAPE) is False
        assert not w.nghi, "quay về trong 0,3×kích thước ⇒ phải hết nghi"
        assert w.so_lan_round_trip == 1

    def test_hai_cu_nhay_lien_tiep_giu_moc_cu(self):
        """Đo `100334` f114→f115: SAM nhảy ĐI rồi nhảy VỀ — hai cú nhảy liên tiếp. Nếu mỗi cú nhảy
        lấy mốc mới thì mốc thành vùng phantom và luật không bao giờ khớp (ẩn 9 chứ không phải 1)."""
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(round_trip_steps=2)
        goc = (379, 233, 554, 430)
        w.update(goc, goc, self.SHAPE)
        w.update(goc, (207, 383, 313, 479), self.SHAPE)       # nhảy đi
        assert w.update((207, 383, 313, 479), (379, 160, 485, 436), self.SHAPE) is False
        assert w.so_lan_round_trip == 1, "cú nhảy THỨ HAI chính là cú quay về ⇒ phải khớp mốc cũ"

    def test_qua_cua_so_thi_thoi_cham(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(round_trip_steps=2)
        goc = (340, 200, 480, 320)
        w.update(goc, goc, self.SHAPE)
        w.update(goc, (200, 380, 300, 476), self.SHAPE)        # nhảy
        for _ in range(4):                                     # 4 bước ở xa
            w.update((200, 380, 300, 476), (210, 380, 300, 476), self.SHAPE)
        w.update((210, 380, 300, 476), (350, 210, 470, 315), self.SHAPE)   # về muộn
        assert w.so_lan_round_trip == 0, "về sau cửa sổ ⇒ không được coi là 'rung một bước'"

    def test_0_la_tat(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(round_trip_steps=0)
        goc = (340, 200, 480, 320)
        w.update(goc, goc, self.SHAPE)
        w.update(goc, (207, 383, 313, 479), self.SHAPE)
        w.update((207, 383, 313, 479), goc, self.SHAPE)
        assert w.nghi or w.chua_xac_minh, "0 = TẮT ⇒ hành vi trước 25-11 (không tự xoá)"
        assert w.so_lan_round_trip == 0

    def test_buoc_moi_false_khong_doi_gi(self):
        from src.identity_guard import IdentityWatch

        w = IdentityWatch(round_trip_steps=2)
        goc = (340, 200, 480, 320)
        w.update(goc, goc, self.SHAPE)
        w.update(goc, (207, 383, 313, 479), self.SHAPE)
        truoc = w.so_lan_round_trip
        for _ in range(5):
            w.update((207, 383, 313, 479), goc, self.SHAPE, buoc_moi=False)
        assert w.so_lan_round_trip == truoc, "cùng một kết quả VOS không mang thêm thông tin"


class TestTuVeDoSauCuNhay:
    """28-11: `--tu-do N` = "tự về `ok` sau N bước bám êm KHÔNG có cú nhảy mới".

    Bug P0 (plan `28-11-2026-cong-co-cong-nghi.md`): `_on_dinh` KHÔNG bị xoá ở nhánh `if nhay:` —
    nhánh đó `return` TRƯỚC khối `tu_ve_do` (nơi có phép `else 0`) ⇒ phiên **đã bám êm ≥ N bước** rồi
    mới nhảy thì bộ đếm vẫn ≥ N ⇒ `nghi` đúng **1 bước** rồi về `ok`, **bỏ qua hẳn `chua_xac_minh`**.
    Đúng ca cờ này sinh ra để chữa (bám êm rồi trôi sang vùng khác) lại là ca nó tệ nhất: mask tô đặc
    trên vùng sai sau 1 frame, trong khi `run_info` ghi `tu_ve_do_steps: 17`.
    """

    SHAPE = (480, 640, 3)
    BOX = (100, 100, 160, 260)
    XA = (500, 100, 560, 260)

    @staticmethod
    def _watch(tu_ve_do_steps=17):
        from src.identity_guard import IdentityWatch

        return IdentityWatch(settle_steps=8, lost_reset_streak=3, reacq_grace_steps=2,
                             round_trip_steps=2, tu_ve_do_steps=tu_ve_do_steps)

    def test_nhay_sau_khi_da_on_dinh_phai_dem_lai_tu_dau(self):
        w = self._watch()
        for _ in range(20):                 # bám êm 20 bước ⇒ `_on_dinh` = 20 > `tu_ve_do_steps`
            w.update(self.BOX, self.BOX, self.SHAPE)
        assert w._on_dinh == 20
        w.update(self.BOX, self.XA, self.SHAPE, nhay=True)
        assert w.nghi and w._on_dinh == 0, "cú nhảy mới phải đếm lại từ 0"
        w.update(self.XA, self.XA, self.SHAPE)
        assert w.nghi, "1 bước sau cú nhảy KHÔNG được về `ok` (đúng bug 28-11)"
        for _ in range(7):                  # tổng 8 bước ⇒ hạ xuống `chua_xac_minh`
            w.update(self.XA, self.XA, self.SHAPE)
        assert w.chua_xac_minh, "sau `settle_steps` là 'chưa xác minh', không nhảy cóc về `ok`"
        assert w.so_lan_tu_ve_do == 0
        for _ in range(10):                 # tổng 18 bước ⇒ lúc này mới được tự về
            w.update(self.XA, self.XA, self.SHAPE)
        assert w.so_lan_tu_ve_do == 1
        assert not w.nghi and not w.chua_xac_minh

    def test_phien_chua_on_dinh_van_tu_ve_dung_sau_17_buoc(self):
        """Góc thứ hai của CÙNG bug: chỉ bám êm 5 bước trước cú nhảy ⇒ bộ đếm vẫn cộng dồn 5 bước đó.

        Đo trước khi sửa: `so_lan_tu_ve_do` đã bằng 1 ở bước thứ 16 sau cú nhảy (về sớm 5 bước — đúng
        số bước bám êm trước đó). Nghĩa là "17 bước" là **17 bước kể từ lần cuối KHÔNG có cú nhảy**,
        không phải kể từ cú nhảy — cùng một lỗi, không phải hai luật.
        """
        w = self._watch()
        for _ in range(5):
            w.update(self.BOX, self.BOX, self.SHAPE)
        w.update(self.BOX, self.XA, self.SHAPE, nhay=True)
        for _ in range(16):
            w.update(self.XA, self.XA, self.SHAPE)
        assert w.so_lan_tu_ve_do == 0, "17 bước mới về, không sớm hơn"
        assert not (not w.nghi and not w.chua_xac_minh), "chưa được `ok` ở bước 16"
        w.update(self.XA, self.XA, self.SHAPE)
        assert w.so_lan_tu_ve_do == 1 and not w.nghi and not w.chua_xac_minh

    def test_0_la_TAT(self):
        w = self._watch(tu_ve_do_steps=0)
        w.update(self.BOX, self.XA, self.SHAPE, nhay=True)
        for _ in range(40):
            w.update(self.XA, self.XA, self.SHAPE)
        assert w.chua_xac_minh, "0 = TẮT ⇒ chỉ hạ xuống 'chưa xác minh', không bao giờ tự `ok`"


class TestHangSoCauHinhShip:
    """28-11: `DEMOIP_TU_VE_DO_STEPS` phải khớp dòng `--tu-do` trong `run`.

    Vì sao: đã trôi MỘT lần — `scripts/replay_latch_settle.py` và `scripts/eval_gate_rules.py` dựng
    `IdentityWatch` với `tu_ve_do_steps=0` (và `round_trip_steps=0`) trong khi runtime ship `17`/`2`
    ⇒ mọi số công bố của cổng là số của cấu hình **không ai chạy** (plan
    `28-11-2026-cong-co-cong-nghi.md`). Hằng số + test này là chốt: đổi `run` mà quên hằng số ⇒ ĐỎ.
    """

    def test_run_demoip_va_hang_so_khop_nhau(self):
        import re
        from pathlib import Path

        from src.identity_guard import DEMOIP_TU_VE_DO_STEPS

        text = (Path(__file__).resolve().parents[1] / "run").read_text(encoding="utf-8")
        # Chỉ đọc DÒNG LỆNH của target `demoip`: (a) comment chứa "`--tu-do 0` = tắt" không được làm
        # test đỏ oan; (b) một target KHÁC (vd `web`) dùng `--tu-do 0` là HỢP LỆ — hai đường ship hai
        # cấu hình khác nhau (review 28-11, P3).
        khoi = text.split("  demoip)", 1)[-1].split("    ;;", 1)[0]
        lenh = [d for d in khoi.splitlines() if not d.lstrip().startswith("#")]
        moi = re.findall(r"--tu-do\s+(\d+)", "\n".join(lenh))
        assert moi, "không thấy `--tu-do` trong khối demoip của `run` — đổi lệnh thì cập nhật hằng số"
        assert {int(v) for v in moi} == {DEMOIP_TU_VE_DO_STEPS}


class TestKhoiDemoipKhongGhiVideo:
    """05-12: `./run demoip` KHÔNG ghi video mặc định (người dùng: "bỏ --record cho mượt tối đa").

    Vì sao cần test: đã có tiền lệ cả một lớp cờ "tồn tại nhưng không có đường đi" (§6 AGENTS:
    `show_trajectory` 03-12, `min_obj_score_draw` 04-12). Ở đây nguy cơ là ngược lại — ai đó thêm
    lại `--record` vô điều kiện thì triệu chứng "giật" quay lại mà không ai biết vì sao, và
    cờ `ghi` biến thành cờ chết.

    Số đo đứng sau quyết định (A/B 3 vòng × 3 cấu hình, @192, live relay): không ghi
    **23,96 ± 0,06 FPS** · ghi ổ D: **20,44 ± 0,33 FPS** · độ trễ như nhau (97,4 vs 100,0 ms,
    delta nằm trong nhiễu). Log: `docs/task/05-12-2026-chan-doan-demo-lag-cham-bam-lau.md` mục 4.5.
    """

    @staticmethod
    def _khoi_demoip():
        """Các DÒNG LỆNH (bỏ comment) của target `demoip` trong `run`."""
        from pathlib import Path

        text = (Path(__file__).resolve().parents[1] / "run").read_text(encoding="utf-8")
        khoi = text.split("  demoip)", 1)[-1].split("    ;;", 1)[0]
        return [d for d in khoi.splitlines() if not d.lstrip().startswith("#")]

    @classmethod
    def _exec_demoip(cls):
        """Lệnh `exec` đã GOM các dòng nối bằng `\\` (một lệnh logic)."""
        lenh = cls._khoi_demoip()
        for idx, d in enumerate(lenh):
            if not d.lstrip().startswith("exec "):
                continue
            gom = [d.rstrip().rstrip("\\")]
            j = idx + 1
            while d.rstrip().endswith("\\") and j < len(lenh):
                d = lenh[j]
                gom.append(d.rstrip().rstrip("\\"))
                j += 1
            return " ".join(x.strip() for x in gom)
        return None

    def test_khong_co_record_vo_dieu_kien(self):
        """`--record` KHÔNG được nằm trên lệnh `exec` (chỉ trong nhánh bật bằng cờ `ghi`)."""
        cmd = self._exec_demoip()
        assert cmd is not None, "không tìm được dòng `exec` của khối demoip trong `run`"
        assert "--record " not in cmd + " ", (
            "lệnh exec của `./run demoip` lại ghi video vô điều kiện — mặc định phải TẮT, "
            "chỉ bật qua cờ `ghi` (đo: ghi làm nhịp hình 23,96 → 20,44 FPS)"
        )
        assert "--metrics-csv" in cmd and "--metrics-summary" in cmd, (
            "bỏ video KHÔNG được bỏ CSV/summary — mất chúng là mất khả năng chẩn đoán"
        )

    def test_co_co_ghi_de_bat_lai(self):
        """Cờ `ghi` phải thật sự nối vào `--record`, nếu không nó là cờ chết."""
        noi_dung = "\n".join(self._khoi_demoip())
        assert '"_ghi_arg"' in noi_dung or "${_ghi_arg[@]}" in noi_dung, (
            "dòng exec phải dùng \"${_ghi_arg[@]}\" để cờ ghi có đường đi"
        )
        assert "--record" in noi_dung, "cờ `ghi` không nối vào `--record` ⇒ bật cũng không ghi"
        assert '"ghi"' in noi_dung, "không thấy nhánh xử lý cờ `ghi`"

    def test_co_ghi_khong_duoc_lot_vao_argv_cua_run_live(self):
        """`ghi` là cờ CỦA `./run`, `run_live.py` KHÔNG biết nó ⇒ phải LỌC RA khỏi `$@`.

        Bug đo 10-12 (chạy thật): `./run demoip ghi` chết ngay bằng
        `run_live.py: error: unrecognized arguments: ghi` — đúng lúc cần quay lại clip có video
        nguồn (`_raw`). Nguyên nhân: vòng lặp chỉ dựng `_ghi_arg` rồi vẫn truyền `"$@"` nguyên vẹn
        (còn chứa `ghi`) xuống `exec`.

        Vì sao test cũ KHÔNG bắt được: nó chỉ kiểm `'"ghi"' in noi_dung` (có nhánh xử lý) và
        `${_ghi_arg[@]}` (có đường đi) — cả hai đều đúng trên bản lỗi. Phải khoá điều kiện THỨ BA:
        sau khi tách cờ, phần còn lại mới được truyền xuống, và `"$@"` trần KHÔNG được xuất hiện.
        """
        khoi = self._khoi_demoip()
        noi_dung = "\n".join(khoi)
        # CHỈ xét dòng `exec` (nơi argv được chốt). `for _a in "$@"` là ĐỌC `$@` — hợp lệ, và bản
        # đầu của test này bắt oan chính nó (đã đo: đỏ trên code đã sửa đúng).
        # Lệnh `exec` trải nhiều dòng (mỗi dòng một cờ) ⇒ phải ghép lại mới thấy toàn bộ argv.
        bat_dau = next(i for i, d in enumerate(khoi) if d.lstrip().startswith("exec "))
        lenh = " ".join(d.strip() for d in khoi[bat_dau:])
        tran = '$' + '@'          # ghép chuỗi: literal trong test KHÔNG được tự khớp chính nó
        assert f'"{tran}"' not in lenh, (
            "dòng `exec` còn truyền `\"$@\"` nguyên vẹn xuống run_live.py ⇒ cờ riêng của `./run` "
            "(như `ghi`) sẽ lọt vào argparse và làm `./run demoip ghi` chết với 'unrecognized "
            "arguments: ghi' (bug đo 10-12)"
        )
        assert "_con_lai" in noi_dung, (
            "phải tách cờ riêng của `./run` ra khỏi `$@` (mảng `_con_lai`) trước khi exec"
        )
        assert "_con_lai[@]" in lenh, (
            "phần cờ còn lại của người dùng phải được truyền tiếp xuống run_live.py"
        )


class TestKhoiDemoipReidDaBiKhoa:
    """12-12: `./run demoip-reid` phải TỪ CHỐI chạy, không được lặng lẽ bật re-ID trở lại.

    Người dùng tự chạy rồi báo: *"khi mất dấu nó nhận diện tùm lum, sai rồi, không được dùng"*.

    Đo lại trên chính phiên của họ (`data/demoip_reid_1211-234648_metrics.csv`, 132 bước): mất dấu
    bước 52–57 → nhận lại bước 58 với cos **0,872** / ncc **0,733**, rồi `verify_cos` hai bước sau
    **0,831 / 0,841 — PASS cả hai** — tức MỌI cổng của re-ID đều cho qua, mà vùng nhận được không
    phải vật. Trùng đúng kết luận đã có trong AGENTS §6 (23-11: re-ID `binh1` mIoU 0,4236 vs 0,7794;
    "cổng xác minh mask-vs-mask PASS trên vùng SAI"). ⇒ Không sửa ngưỡng; tắt đường demo.

    Vì sao cần test: đây là quyết định dựa trên **quan sát của NGƯỜI DÙNG**, mà người dùng không
    ngồi canh `run` mỗi lần ai đó refactor. Bỏ dòng `exit` hoặc đổi sang chạy thật ⇒ ĐỎ ngay.
    """

    @staticmethod
    def _khoi_reid():
        from pathlib import Path

        text = (Path(__file__).resolve().parents[1] / "run").read_text(encoding="utf-8")
        assert "  demoip-reid)" in text, "mất hẳn target `demoip-reid` — cập nhật test này"
        return text.split("  demoip-reid)", 1)[-1].split("    ;;", 1)[0]

    def test_target_demoip_reid_CO_Y_exit_khong_chay(self):
        khoi = self._khoi_reid()
        lenh = [d for d in khoi.splitlines() if not d.lstrip().startswith("#")]
        assert any(d.strip() == "exit 2" for d in lenh), (
            "`demoip-reid` không còn `exit 2` ⇒ nó sẽ CHẠY re-ID, và re-ID đã được đo là nhận SAI "
            "vùng khác sau khi mất dấu (phiên 1211-234648: cos 0,872 + verify 0,831/0,841 PASS "
            "mà không phải vật)"
        )

    def test_khong_con_lenh_exec_bat_reid(self):
        """Đối chứng: khối này KHÔNG được còn `exec` nào bật `--reid` (nếu có thì `exit` bị vượt)."""
        khoi = self._khoi_reid()
        lenh = [d for d in khoi.splitlines() if not d.lstrip().startswith("#")]
        chay_that = [d for d in lenh if d.lstrip().startswith("exec ")]
        for d in chay_that:
            assert "--reid " not in d and "--reid \\" not in d, f"vẫn còn exec bật re-ID: {d}"

    def test_huong_dan_khong_moi_dung_reid(self):
        """Thông báo khoá phải chỉ sang `./run demoip` — nếu chỉ nói 'đã khoá' thì người dùng kẹt."""
        khoi = self._khoi_reid()
        assert "./run demoip" in khoi, "thông báo khoá không nói đường thay thế"
