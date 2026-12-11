"""
hud_style — bảng màu + primitive hình học cho HUD kiểu "trình phát video" (11-12-2026).

Chức năng: gom MỘT chỗ những thứ quyết định GIAO DIỆN (màu trạng thái, panel bo tròn bán trong
    suốt, ô viền bo tròn, góc ngắm, chấm trạng thái) để `src/visualizer.py` (đường CLI `./run demoip`)
    và `src/live_tracking.py` (đường web/worker) vẽ CÙNG một giao diện — hai đường vẽ lệch nhau là
    đúng loại lỗi "hai câu chuyện" mà AGENTS §6 đã ghi nhiều lần.
Input  : ảnh ndarray BGR uint8 (sửa TẠI CHỖ) + toạ độ int.
Output : không trả gì (vẽ in-place).
Lưu ý  : mọi hàm phải chịu được toạ độ ÂM / NGOÀI khung và ô SUY BIẾN (x2 ≤ x1) — nguồn live có
    thể trả bbox rỗng hoặc toạ độ vượt khung; ném lỗi ở đây là giết cả phiên chỉ vì một ô hỏng.
    Màu ở đây là **BGR** (OpenCV), không phải RGB.
"""
import math

import cv2
import numpy as np

# ---------- bảng màu ----------
# Tham chiếu: ảnh mẫu người dùng gửi 11-12 (thanh tối bán trong suốt, ô XANH khi bám bình thường).
MAU_PANEL = (24, 24, 26)          # nền thanh HUD (BGR)
MAU_CHU = (255, 255, 255)         # giá trị / chữ chính
MAU_CHU_MO = (176, 180, 186)      # nhãn phụ ("FPS", "Độ trễ"...) — cùng màu, khác độ sáng
MAU_BOX = (78, 195, 70)           # xanh lá: ĐANG BÁM bình thường
MAU_MASK = (72, 176, 88)          # xanh lá: vùng phân đoạn (tô bán trong suốt, nhạt)
MAU_CANH_BAO = (58, 58, 232)      # đỏ: mất dấu / nghi đổi đối tượng / trùng khuôn mặt
MAU_XAC_NHAN = (40, 168, 246)     # hổ phách: "chưa xác minh" / "đang tìm lại" (CẦN người quyết)
MAU_GOC = (238, 238, 238)         # góc ngắm (viewfinder)
# Gờ TỐI phía ngoài nét ô (11-12 tối): tách nét màu khỏi nền/mask cùng tông. Đo: tương phản
# nét-vs-lân-cận 6,6 (nét 1 lớp) → 23,2 (2 lớp) = +250 % trên frame thật.
MAU_VIEN_NGOAI = (18, 18, 18)

ALPHA_PANEL = 0.72                # độ đục panel HUD — đủ đọc chữ trên nền sáng, vẫn thấy hình
ALPHA_MASK = 0.24                 # độ đậm vùng phân đoạn (nhạt: chỉ để thấy biên, không che vật)


def _hop_le(img, x1, y1, x2, y2):
    """Cắt hộp theo khung ảnh; trả None nếu hộp rỗng sau khi cắt."""
    h, w = img.shape[:2]
    x1, y1 = int(round(x1)), int(round(y1))
    x2, y2 = int(round(x2)), int(round(y2))
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w, x2), min(h, y2)
    if x2 - x1 < 2 or y2 - y1 < 2:
        return None
    return x1, y1, x2, y2


def _ban_kinh(x1, y1, x2, y2, ban_kinh=None):
    """Bán kính bo góc hợp lệ cho hộp này.

    Mặc định là **bán kính NHỎ** (≤ 12 px, ≤ 1/5 cạnh ngắn), KHÔNG phải nửa cạnh ngắn: bo nửa cạnh
    biến ô chữ nhật thành hình bầu dục — với ô 60×50 thì hai bên chỉ còn 2 cung tròn, mất hẳn cạnh
    dọc (đo được: viền trên chỉ còn ~10 px ở giữa). Bo nhỏ giữ được "ô" mà vẫn mềm hơn góc vuông.
    """
    ngan = min(x2 - x1, y2 - y1)
    r = max(2, min(12, ngan // 5)) if ban_kinh is None else int(ban_kinh)
    return max(1, min(r, ngan // 2))


def ve_panel_tron(img, x1, y1, x2, y2, mau=MAU_PANEL, alpha=ALPHA_PANEL, ban_kinh=None):
    """Tô panel BO TRÒN bán trong suốt (nền của thanh HUD / chip nhãn / toast).

    Vì sao alpha blend chứ không tô đặc: HUD nằm TRÊN ảnh camera — tô đặc là che mất vật khi vật
    đi vào vùng thanh. Bo góc để không thành "khối chữ nhật dán lên hình" như bản cũ.
    """
    hop = _hop_le(img, x1, y1, x2, y2)
    if hop is None:
        return
    x1, y1, x2, y2 = hop
    r = _ban_kinh(x1, y1, x2, y2, ban_kinh)
    mat_na = np.zeros((y2 - y1, x2 - x1), np.uint8)
    mat_na[r:mat_na.shape[0] - r, :] = 255
    mat_na[:, r:mat_na.shape[1] - r] = 255
    for cx, cy in ((r, r), (mat_na.shape[1] - 1 - r, r),
                   (r, mat_na.shape[0] - 1 - r), (mat_na.shape[1] - 1 - r, mat_na.shape[0] - 1 - r)):
        cv2.circle(mat_na, (int(cx), int(cy)), r, 255, -1)
    roi = img[y1:y2, x1:x2]
    chon = mat_na.astype(bool)
    mau_arr = np.array(mau, np.float32)
    roi[chon] = (roi[chon].astype(np.float32) * (1.0 - float(alpha))
                 + mau_arr * float(alpha)).astype(np.uint8)


# Bề dày nét "2 lớp" và độ inset khi ô chạm mép khung (11-12 tối, đo bằng số).
_DO_DAY_NEN = 5          # lớp tối phía ngoài (bề dày tổng)
_DO_DAY_NET = 3          # lớp màu phía trong
_BAN_KINH_O = 14         # bo góc của ô đối tượng (clamp ≤ 1/5 cạnh ngắn trong `_ban_kinh`)


def _inset_khi_cham_mep(img, x1, y1, x2, y2) -> int:
    """Số px phải thụt vào để nét KHÔNG bị cắt khi ô chạm mép khung.

    Vì sao: đo trên `demoip_1211-122309` — ô có `x1 = 0` ⇒ nửa ngoài của nét 2 px nằm ngoài ảnh,
    viền trái mảnh hơn viền phải một nửa. Nhìn ra ngay trên ảnh chụp, và tệ hơn: nét mảnh đó nằm
    đúng chỗ người xem dùng để phán "còn bám hay đã trôi".
    """
    h, w = img.shape[:2]
    x1, y1, x2, y2 = (int(round(v)) for v in (x1, y1, x2, y2))
    # Nét có bề dày ⇒ chạm mép ngay cả khi toạ độ KHÔNG âm: `x1 = 0` là nửa ngoài của nét nằm ngoài
    # khung (bug bản đầu so `0 - x1 = 0` nên không phát hiện, ảnh soi thấy nét trái mảnh hơn nét phải).
    # Chỉ thụt khi nét THẬT SỰ chạm: cần `_DO_DAY_NEN` px trống mới vẽ trọn bề dày, nhưng thụt
    # nhiều hơn thế là bóp ô lệch khỏi vật.
    can = _DO_DAY_NEN + 1
    thua = max(0, can - x1, can - y1, x2 - (w - can), y2 - (h - can))
    # KHÔNG được thụt quá phần còn lại: ô 10×10 ở góc `(0,0)` cho `thua = 6`, mà thụt 6 mỗi bên thì
    # hộp thành ÂM ⇒ `_hop_le` trả `None` ⇒ **không vẽ gì cả** (audit 12-12 bắt; hành vi này có từ
    # trước bản 4 góc, ở cả `ve_o_vien_tron`). Chặn ở 1/4 cạnh ngắn: nét cụt một nửa vẫn đọc được,
    # còn "không vẽ gì" thì mất dấu hiệu đang bám đúng lúc vật đi vào góc khung.
    return min(thua, 12, max(0, min(x2 - x1, y2 - y1) // 4))


# Tham số ô 4 GÓC (12-12, yêu cầu người dùng: *"đường box xanh dày quá, làm 4 góc kiểu 2 cạnh chụm
# vào nhau"*). ĐO trên frame sạch `demoip_1211-122309_raw`:
#
#   kiểu                 tương phản GÓC   px nét
#   viền kín 2 lớp            25,3        10 240
#   4 góc 2 px                23,1         1 065
#   4 góc 2 px + đệm          19,8         1 309
#   **4 góc 3 px + đệm**      **44,8**     2 023   ← chọn
#   4 góc 3 px + đệm tối      45,5         2 023   (bị người dùng từ chối: "không thích border đen")
#
# ⇒ 4 góc nét 3 px + đệm CÙNG TÔNG đậm hơn cho tương phản gần GẤP ĐÔI viền kín, trong khi lượng mực
# giảm **5×** (2 023 vs 10 240 px). Đó là lý do nó "nhẹ mắt" hơn hẳn dù nét không mảnh.
_DAI_GOC = 30            # chiều dài mỗi cạnh của góc chữ L (px)
# LINE_AA của OpenCV LOE nét ra ngoài hai đầu đoạn ~3,5 px mỗi đầu (đo: `(50,50)->(80,50)` dày 5
# vẽ ra cột 47..84). Nên mọi phép tính "còn khe hay không" phải trừ 2×3,5 ≈ 7, không chỉ trừ 2d.
_LOE_AA = 4
_DEM_GOC = 2             # bề dày lớp đệm cùng tông phía ngoài


def mau_dam(mau, he_so: float = 0.55):
    """Tông ĐẬM của một màu — dùng làm lớp đệm (tránh đưa màu lạ như đen vào khung)."""
    return tuple(max(0, int(c * he_so)) for c in mau)


def dai_goc_hop_le(x1, y1, x2, y2, dai=_DAI_GOC) -> int:
    """Chiều dài cạnh chữ L **thật sự** dùng cho hộp này.

    Tách ra hàm riêng vì `ve_o_bon_goc` và `ve_nhip_bam` BẮT BUỘC tính cùng một số: chấm nhịp mà
    đi theo chiều dài khác nét ô thì nó bay ngoài nét (đúng lỗi bản 12-12: đổi ô sang 4 góc nhưng
    chấm vẫn chạy trên chu vi đầy đủ ⇒ 3/8 pha chấm nằm lơ lửng giữa cạnh trống).

    Trả **0** khi hộp quá nhỏ để có 4 góc rời nhau — nơi gọi phải rơi về viền kín (xem
    `ve_o_bon_goc`), nếu không hai góc trên/dưới chồng nhau thành một viền kín nham nháp.

    ⚠ Khe phải trừ **ĐỘ LOE của LINE_AA** — audit 12-12 đo được và nó là bẫy thật:
    `cv2.line(..., thickness=5, LINE_AA)` từ `(50,50)` tới `(80,50)` vẽ ra **47..84**, tức loe
    **3,5 px MỖI MÚT**. Nên điều kiện `2d < cạnh` (đúng về số học) vẫn cho cạnh RÁP KÍN: đo trên
    ảnh, khe thật chỉ xuất hiện từ ô **~37 px** chứ không phải 14 px như bản đầu tôi viết.
    Hai lần trước tôi kết luận sai vì đo khe bằng "cột không có pixel" trên dải ±3 px — dải đó
    dính nét của cạnh DỌC hai bên, nên khe đo được nhỏ hơn khe thật.
    """
    ngan = min(int(x2) - 1 - int(x1), int(y2) - 1 - int(y1))
    # `dai <= 0` = "không muốn vẽ góc" (cùng hợp đồng với `ve_o_net_dut_tron`, nơi `dai = 0`
    # nghĩa là không vẽ gì). Thiếu nhánh này thì `max(6, min(0, …)) = 6` nuốt mất ý định.
    if int(dai) <= 0:
        return 0
    # Không dài hơn 40 % cạnh ngắn: ô nhỏ mà góc dài bằng nửa cạnh thì bốn góc gần chạm nhau, thành
    # viền kín đứt quãng — mất đúng cái "thở" mà kiểu 4 góc đem lại.
    d = min(int(dai), int(0.4 * ngan))
    # CO `d` để chừa khe THẬT, chứ không loại ô — loại thì bút bi (~15×60 px ở 640×480) lại quay về
    # giao diện "dày" mà người dùng vừa kêu. Khe mục tiêu ≥ 4 px và ≥ 15 % cạnh ngắn (tỉ lệ để ô
    # lớn cũng có "thở" đúng như kiểu 4 góc), rồi trừ tiếp 2 lần loe của LINE_AA:
    #     khe_thật = ngan − 2d − 2×_LOE_AA  ⇒  d ≤ (ngan − khe_mt − 2×_LOE_AA) / 2
    khe_mt = max(4, int(0.15 * ngan))
    d = min(d, (ngan - khe_mt - 2 * _LOE_AA) // 2)
    # Dưới 6 px thì góc không đọc ra "góc" nữa ⇒ đành rơi về viền kín (cạnh ngắn < ~24 px).
    if d < 6:
        return 0
    return d


def hop_o_thuc(img, x1, y1, x2, y2):
    """Hộp SAU khi cắt theo khung + thụt khi chạm mép — dùng CHUNG cho mọi thứ vẽ theo ô.

    Vì sao phải tách (12-12, bắt khi vẽ thử ô chạm mép): `ve_o_bon_goc` thụt vào (tới 12 px khi
    toạ độ ÂM, tới 6 px khi toạ độ đã nằm trong khung) để nét
    không bị cắt nửa độ dày, nhưng `ve_nhip_bam` tính trên hộp GỐC ⇒ chấm nhịp chạy lệch ra ngoài
    nét đúng ở những ô sát mép khung — mà đó là ca thường gặp nhất khi vật đi ra rìa (kịch bản
    "vật rời khung rồi vào lại" của đề cương). Trả `None` khi hộp rỗng sau khi xử lý.
    """
    hop = _hop_le(img, x1, y1, x2, y2)
    if hop is None:
        return None
    x1, y1, x2, y2 = hop
    thut = _inset_khi_cham_mep(img, x1, y1, x2, y2)
    if not thut:
        return x1, y1, x2, y2
    hop = _hop_le(img, x1 + thut, y1 + thut, x2 - thut, y2 - thut)
    return hop


def ve_o_bon_goc(img, x1, y1, x2, y2, mau=MAU_BOX, do_day=_DO_DAY_NET,
                 dai=_DAI_GOC, dem=True):
    """Vẽ ô bằng **4 GÓC chữ L** (hai cạnh chụm vào nhau), không phải viền kín.

    Kiểu này giống khung ngắm máy ảnh: mắt vẫn thấy đúng vùng bao, nhưng không có đường kẻ chạy
    suốt 4 cạnh ⇒ (a) nhẹ mắt hơn nhiều khi demo trên màn chiếu, (b) không "cắt" vật ở giữa cạnh,
    (c) ít đè lên mask hơn.

    Tự THỤT khi chạm mép khung (cùng lý do `_inset_khi_cham_mep`: nét ở `x1 = 0` bị cắt một nửa).

    ⚠ Hộp quá nhỏ (cạnh ngắn < ~24 px, xem `dai_goc_hop_le`) thì **rơi về `ve_o_vien_tron`** —
    hàm đó vẽ lớp viền TỐI `MAU_VIEN_NGOAI` phía ngoài, tức gờ đen, đúng thứ người dùng nói
    "không thích border đen". Đây là đánh đổi đã biết: ở cỡ đó 4 góc không đủ dài để đọc ra "góc",
    còn hơn là ráp thành viền kín nham nháp.
    """
    # Thụt mép phải tính trên hộp ĐÃ cắt theo khung nhưng TRƯỚC khi `_hop_le` loại hộp nhỏ — nếu
    # không, ô nhỏ chạm mép (`0,0,10,10`) trả `None` và **không vẽ gì cả** (audit 12-12 bắt: hành vi
    # này có từ trước, không phải hồi quy, nhưng vô lý — mất dấu hiệu "đang bám" đúng lúc vật đi
    # vào góc khung). Tự clamp ở đây thay vì gọi `hop_o_thuc` (hàm đó trả `None` cho hộp < 2 px).
    h, w = img.shape[:2]
    x1, y1 = max(0, int(round(x1))), max(0, int(round(y1)))
    x2, y2 = min(w, int(round(x2))), min(h, int(round(y2)))
    if x2 - x1 < 2 or y2 - y1 < 2:
        # Hộp SUY BIẾN sau khi cắt (toàn bộ nằm ngoài khung) — chỉ ca này mới thực sự không vẽ được.
        return
    xa, ya = x2 - 1, y2 - 1
    # THỤT khi chạm mép (`_inset_khi_cham_mep`): nét nằm ở `x1 = 0` thật ra có nửa ngoài khung.
    # Áp TRƯỚC khi xét cỡ, nhưng KHÔNG được để `_hop_le` trả `None` rồi bỏ vẽ (bẫy của bản đầu).
    thut = _inset_khi_cham_mep(img, x1, y1, x2, y2)
    # KHÔNG clamp thêm ở đây: `_inset_khi_cham_mep` đã tự chặn ở 1/4 cạnh ngắn (để ô nhỏ không
    # thành hộp âm rồi bị `_hop_le` loại ⇒ không vẽ gì). Thêm guard thứ hai thì đột biến bỏ một
    # trong hai vẫn XANH — đúng bẫy đã gặp ở vòng review trước (`d <= 0` và `tong <= 0`).
    if thut and min(x2 - 1 - thut - (x1 + thut), y2 - 1 - thut - (y1 + thut)) >= 2:
        x1, y1, x2, y2 = x1 + thut, y1 + thut, x2 - thut, y2 - thut
        xa, ya = x2 - 1, y2 - 1
    d = dai_goc_hop_le(x1, y1, x2, y2, dai)
    if d <= 0:
        # Hộp quá nhỏ để 4 góc rời nhau mà vẫn còn khe. Rơi về viền kín: ở cỡ đó mắt chỉ thấy
        # "một cái ô".
        return ve_o_vien_tron(img, x1, y1, x2, y2, mau=mau, do_day=do_day)

    def _goc(x, y, sx, sy, mau_vien, day):
        cv2.line(img, (x, y), (x + sx * d, y), mau_vien, day, cv2.LINE_AA)
        cv2.line(img, (x, y), (x, y + sy * d), mau_vien, day, cv2.LINE_AA)

    for x, y, sx, sy in ((x1, y1, 1, 1), (xa, y1, -1, 1), (x1, ya, 1, -1), (xa, ya, -1, -1)):
        if dem:                                        # lớp đệm CÙNG TÔNG đậm hơn, to hơn
            _goc(x, y, sx, sy, mau_dam(mau), int(do_day) + _DEM_GOC)
        _goc(x, y, sx, sy, mau, int(do_day))


def ve_o_vien_tron(img, x1, y1, x2, y2, mau=MAU_BOX, do_day=_DO_DAY_NET, ban_kinh=None):
    """Vẽ VIỀN ô bo tròn "2 LỚP": lớp TỐI phía ngoài + lớp MÀU phía trong.

    Vì sao 2 lớp (11-12 tối, ĐO trên frame thật `demoip_1211-122309`):
        tương phản giữa nét và vùng 3 px sát nó —
        nét 1 lớp 2 px: **6,6**  →  viền 2 lớp: **23,2 (+250 %)**
    Nét xanh một lớp gần như VÔ HÌNH khi nằm cạnh vùng mask cùng tông xanh (mask `(72,176,88)`,
    ô `(78,195,70)`) hoặc trên nền tường sáng. Lớp tối phía ngoài tách nét khỏi mọi nền.

    Ô chạm mép khung thì tự THỤT vào (`_inset_khi_cham_mep`) để nét không bị cắt nửa độ dày.

    Ô này là thứ duy nhất còn lại của HUD sau 11-12 (thanh thông số + chip tên đã bỏ theo yêu cầu
    người dùng), nên nó phải tự đứng vững: đọc được trên nền tối lẫn sáng, không bị cắt ở mép.
    """
    hop = _hop_le(img, x1, y1, x2, y2)
    if hop is None:
        return
    x1, y1, x2, y2 = hop
    do_day = int(do_day)
    thut = _inset_khi_cham_mep(img, x1, y1, x2, y2)
    if thut:
        x1, y1, x2, y2 = x1 + thut, y1 + thut, x2 - thut, y2 - thut
        hop = _hop_le(img, x1, y1, x2, y2)
        if hop is None:                    # ô quá nhỏ sau khi thụt ⇒ bỏ, không vẽ nét cụt
            return
        x1, y1, x2, y2 = hop
    r = _ban_kinh(x1, y1, x2, y2, ban_kinh if ban_kinh is not None else _BAN_KINH_O)

    def _vien(mau_vien, day):
        xa, ya = x2 - 1, y2 - 1
        cv2.line(img, (x1 + r, y1), (xa - r, y1), mau_vien, day, cv2.LINE_AA)
        cv2.line(img, (x1 + r, ya), (xa - r, ya), mau_vien, day, cv2.LINE_AA)
        cv2.line(img, (x1, y1 + r), (x1, ya - r), mau_vien, day, cv2.LINE_AA)
        cv2.line(img, (xa, y1 + r), (xa, ya - r), mau_vien, day, cv2.LINE_AA)
        # Cung góc: (tâm, trục) + góc đầu/cuối theo trục x, chiều kim đồng hồ (y hướng xuống).
        for tam, goc in (((x1 + r, y1 + r), 180), ((xa - r, y1 + r), 270),
                         ((xa - r, ya - r), 0), ((x1 + r, ya - r), 90)):
            cv2.ellipse(img, tam, (r, r), 0, goc, goc + 90, mau_vien, day, cv2.LINE_AA)

    # Lớp TỐI vẽ trước, to hơn; lớp màu vẽ đè lên trong ⇒ viền màu luôn có "gờ" tối hai bên.
    if do_day < _DO_DAY_NEN:
        _vien(MAU_VIEN_NGOAI, _DO_DAY_NEN)
    _vien(mau, do_day)


def ve_o_net_dut_tron(img, x1, y1, x2, y2, mau=MAU_CANH_BAO, do_day=2, dai=9, ban_kinh=None):
    """Ô NÉT ĐỨT bo tròn — dấu hiệu "ô này là SUY DIỄN, chưa phải bằng chứng".

    Giữ nguyên hợp đồng cũ (`visualizer.ve_o_net_dut`): nét đứt, KHÔNG tô; chỉ thêm bo góc cho
    đồng bộ giao diện. Bỏ bo góc khi hộp quá nhỏ (chạm 2 góc là thành nét liền, mất nghĩa "đứt").
    """
    hop = _hop_le(img, x1, y1, x2, y2)
    if hop is None or dai <= 0:
        return
    x1, y1, x2, y2 = hop
    r = _ban_kinh(x1, y1, x2, y2, ban_kinh)
    if min(x2 - x1, y2 - y1) < 3 * dai + 2 * r:
        r = 0
    do_day = int(do_day)
    xa, ya = x2 - 1, y2 - 1
    for x in range(x1 + r, xa - r, dai * 2):
        cv2.line(img, (x, y1), (min(x + dai, xa - r), y1), mau, do_day, cv2.LINE_AA)
        cv2.line(img, (x, ya), (min(x + dai, xa - r), ya), mau, do_day, cv2.LINE_AA)
    for y in range(y1 + r, ya - r, dai * 2):
        cv2.line(img, (x1, y), (x1, min(y + dai, ya - r)), mau, do_day, cv2.LINE_AA)
        cv2.line(img, (xa, y), (xa, min(y + dai, ya - r)), mau, do_day, cv2.LINE_AA)
    if r <= 0:
        return
    for tam, goc in (((x1 + r, y1 + r), 180), ((xa - r, y1 + r), 270),
                     ((xa - r, ya - r), 0), ((x1 + r, ya - r), 90)):
        cv2.ellipse(img, tam, (r, r), 0, goc, goc + 45, mau, do_day, cv2.LINE_AA)


def ve_goc_ngam(img, le=12, dai=26, do_day=2, mau=MAU_GOC):
    """Bốn góc ngắm kiểu khung hình máy ảnh — chi tiết trang trí, không mang thông tin."""
    h, w = img.shape[:2]
    # Ngưỡng là CỠ KHUNG DEMO (≥ 480 px ngang), không phải "vừa đủ chỗ": ở 320×240 và 160×120
    # (clip e2e/thumbnail) thanh thông số đã phủ kín dải trên, góc ngắm chỉ chồng lên panel
    # (ảnh soi 11-12). Góc ngắm là trang trí ⇒ thà bỏ.
    if w < 480 or h < 360:
        return
    for x, y, dx, dy in ((le, le, 1, 1), (w - 1 - le, le, -1, 1),
                         (le, h - 1 - le, 1, -1), (w - 1 - le, h - 1 - le, -1, -1)):
        cv2.line(img, (x, y), (x + dx * dai, y), mau, do_day, cv2.LINE_AA)
        cv2.line(img, (x, y), (x, y + dy * dai), mau, do_day, cv2.LINE_AA)


def ve_cham_tron(img, cx, cy, ban_kinh, mau):
    """Chấm trạng thái (xanh = đang bám, đỏ = mất dấu...)."""
    cv2.circle(img, (int(round(cx)), int(round(cy))), max(1, int(ban_kinh)), mau, -1, cv2.LINE_AA)


def ve_nhip_bam(img, x1, y1, x2, y2, pha: float, mau=MAU_BOX, ban_kinh=None, bon_goc=True):
    """Vạch "nhịp" chạy dọc nét ô — cho biết hệ ĐANG CẬP NHẬT, không cần một con số nào.

    `pha` ∈ [0,1): vị trí chấm chạy **trên nét CÓ THẬT của ô**. Vẽ 3 chấm mờ dần phía sau cho cảm
    giác chuyển động (không phải một chấm nhảy cóc).

    ⚠ `bon_goc=True` (12-12) khớp với `ve_o_bon_goc`: ô chỉ có nét ở 4 GÓC, nên chấm phải chạy
    TRONG 4 đoạn góc đó — bản đầu vẫn cho chạy trên chu vi đầy đủ và đo được bằng ảnh: 3/8 pha
    (0,25 / 0,50 / 0,75) chấm nằm **lơ lửng giữa cạnh trống**, không dính nét nào. Truyền
    `bon_goc=False` khi vẽ chấm trên ô viền kín (`ve_o_vien_tron`).

    ⚠ `pha` không hữu hạn (NaN/inf) bị đổi về **0** thay vì ném: `inf % 1.0 = nan` ⇒ `int(nan // d)`
    ném `ValueError`. Module này có hợp đồng "primitive không được ném" (xem docstring đầu file):
    ném ở đây là giết cả phiên live chỉ vì một số đo hỏng. Đã đo: bản TRƯỚC 12-12 cũng ném y hệt
    ⇒ đây là lỗ hổng cũ, không phải hồi quy — nhưng sửa luôn vì nay có call site mới.

    Vì sao thêm thứ này (11-12 tối, sau khi bỏ hết số): người xem không còn cách nào phân biệt
    "hệ đang chạy và vừa cập nhật" với "hệ treo, ảnh đứng" — trước đây là nhờ FPS trên thanh. Chấm
    chạy nói đúng điều đó bằng hình, chi phí **0,02 ms** (đo), và không che vật.

    ⚠ `pha` phải do nơi gọi tính theo THỜI GIAN THẬT (hoặc theo số bước VOS), KHÔNG theo số frame
    hiển thị: ô được vẽ lại ~20 lần/giây nhưng mask chỉ ~7 lần/giây ⇒ chấm chạy theo frame hiển thị
    sẽ nói dối "vừa cập nhật" 3 lần cho một lần cập nhật thật.
    """
    hop = hop_o_thuc(img, x1, y1, x2, y2)
    if hop is None:
        return
    x1, y1, x2, y2 = hop
    xa, ya = x2 - 1, y2 - 1

    # NaN/inf ⇒ 0.0. Kiểm Ở ĐÂY (chứ không chỉ ở nơi gọi) vì đây là primitive công khai và hợp
    # đồng của module là "không ném"; nơi gọi có thể là đường mới chưa biết luật đó.
    if not math.isfinite(pha):
        pha = 0.0

    if bon_goc:
        # 4 góc chữ L: mỗi góc là 2 đoạn dài `d`. Chấm chạy hết một góc (2 đoạn) mới sang góc kế —
        # "nhảy" qua khoảng trống giữa hai góc, đúng như nét ô đang có.
        d = dai_goc_hop_le(x1, y1, x2, y2)
        # MỘT guard duy nhất cho "ô quá nhỏ": `d = 0` ⇒ dưới đây `_doan = 0` ⇒ chia 0. Không viết
        # thêm guard thứ hai (`tong <= 0`) vì hai guard che lẫn nhau — đột biến bỏ một cái vẫn xanh
        # (đã diễn tập Đ12/Đ13: cả hai đều xanh), tức test không còn khoá được gì.
        if d <= 0:
            # Ô ≤ 13 px cạnh ngắn ⇒ `ve_o_bon_goc` đã rơi về VIỀN KÍN. Không vẽ chấm ở đây: chấm
            # chính bán kính 4 + đuôi 3 + 2 ⇒ đường kính ~9 px, gần bằng cả ô ⇒ nó che kín ô chứ
            # không "nói nhịp" được gì. (Đã cân nhắc cho chấm chạy trên viền kín ở cỡ này: mắt
            # không đọc được chấm nên thêm phức tạp mà không thêm thông tin.)
            return
        goc = ((x1, y1, 1, 1), (xa, y1, -1, 1), (xa, ya, -1, -1), (x1, ya, 1, -1))
        _doan = 2 * d
        tong = 4 * _doan

        def _diem(t: float):
            q = (t % 1.0) * tong
            i = min(3, int(q // _doan))                 # góc thứ mấy
            con = q - i * _doan                          # quãng đường trong góc đó
            gx, gy, sx, sy = goc[i]
            if con <= d:                                 # đoạn NGANG của góc
                return int(gx + sx * con), int(gy)
            return int(gx), int(gy + sy * (con - d))     # đoạn DỌC
    else:
        r = _ban_kinh(x1, y1, x2, y2, ban_kinh if ban_kinh is not None else _BAN_KINH_O)
        # Chu vi xấp xỉ của hình chữ nhật bo góc ⇒ quy đổi `pha` thành một điểm trên đường viền.
        ngang, doc = (x2 - x1) - 2 * r, (y2 - y1) - 2 * r
        cung = 0.5 * 3.14159 * r
        chu_vi = 2 * ngang + 2 * doc + 4 * cung
        if chu_vi <= 0:
            return

        def _diem(t: float):
            """Điểm tại quãng đường `t` (0..1) tính từ góc trên-trái, đi theo chiều kim đồng hồ."""
            d = (t % 1.0) * chu_vi
            if d < ngang:                                  # cạnh trên
                return int(x1 + r + d), y1
            d -= ngang
            if d < cung:                                   # cung trên-phải
                a = -1.5708 + (d / cung) * 1.5708
                return int(x2 - r + r * __import__("math").cos(a)), int(y1 + r + r * __import__("math").sin(a))
            d -= cung
            if d < doc:                                    # cạnh phải
                return x2, int(y1 + r + d)
            d -= doc
            if d < cung:                                   # cung dưới-phải
                a = 0.0 + (d / cung) * 1.5708
                return int(x2 - r + r * __import__("math").cos(a)), int(y2 - r + r * __import__("math").sin(a))
            d -= cung
            if d < ngang:                                  # cạnh dưới
                return int(x2 - r - d), y2
            d -= ngang
            if d < cung:                                   # cung dưới-trái
                a = 1.5708 + (d / cung) * 1.5708
                return int(x1 + r + r * __import__("math").cos(a)), int(y2 - r + r * __import__("math").sin(a))
            d -= cung
            if d < doc:                                    # cạnh trái
                return x1, int(y2 - r - d)
            d -= doc
            a = 3.14159 + ((d / cung) if cung else 0) * 1.5708
            return int(x1 + r + r * __import__("math").cos(a)), int(y1 + r + r * __import__("math").sin(a))

    # Đuôi mờ dần phía sau chấm chính (3 chấm, alpha giảm) ⇒ cảm giác "đang chạy" chứ không nhảy cóc.
    for i, (buoc_lui, ban) in enumerate(((0.0, 4), (0.010, 3), (0.020, 2))):
        px, py = _diem(pha - buoc_lui)
        if i == 0:
            cv2.circle(img, (px, py), ban, MAU_VIEN_NGOAI, -1, cv2.LINE_AA)
            cv2.circle(img, (px, py), ban - 1, mau, -1, cv2.LINE_AA)
        else:
            cv2.circle(img, (px, py), ban, mau, -1, cv2.LINE_AA)
