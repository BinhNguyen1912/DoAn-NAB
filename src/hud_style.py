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


def ve_o_vien_tron(img, x1, y1, x2, y2, mau=MAU_BOX, do_day=2, ban_kinh=None):
    """Vẽ VIỀN ô bo tròn (ô đối tượng "đang bám")."""
    hop = _hop_le(img, x1, y1, x2, y2)
    if hop is None:
        return
    x1, y1, x2, y2 = hop
    r = _ban_kinh(x1, y1, x2, y2, ban_kinh)
    do_day = int(do_day)
    xa, ya = x2 - 1, y2 - 1
    cv2.line(img, (x1 + r, y1), (xa - r, y1), mau, do_day, cv2.LINE_AA)
    cv2.line(img, (x1 + r, ya), (xa - r, ya), mau, do_day, cv2.LINE_AA)
    cv2.line(img, (x1, y1 + r), (x1, ya - r), mau, do_day, cv2.LINE_AA)
    cv2.line(img, (xa, y1 + r), (xa, ya - r), mau, do_day, cv2.LINE_AA)
    # Cung góc: (tâm, trục) + góc đầu/cuối tính theo trục x, chiều kim đồng hồ (y hướng xuống).
    for tam, goc in (((x1 + r, y1 + r), 180), ((xa - r, y1 + r), 270),
                     ((xa - r, ya - r), 0), ((x1 + r, ya - r), 90)):
        cv2.ellipse(img, tam, (r, r), 0, goc, goc + 90, mau, do_day, cv2.LINE_AA)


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
