# Ngày 11-12-2026 (tối) — Bỏ thanh thông số + bỏ chip tên trên ô: chỉ còn box

## 🎯 Mục tiêu
Người dùng, sau khi tự chạy `./run demoip`, yêu cầu nguyên văn:

> *"bỏ thanh trên đi, số chạy lag quá, với focus đối tượng là box thôi, bỏ text đối tượng ... gì đi"*

Ba việc: (1) bỏ thanh thông số phía trên, (2) bỏ chip tên/điểm trên đỉnh ô, (3) chỉ còn box.
Không đụng pipeline/model/CSV.

## 📥 Input
- HUD sáng 11-12 (`f2c83cf`) đã có quality gate xanh: thanh 5 ô + chip tên + chip trạng thái + 4 góc.
- Ảnh người dùng thấy: `demoip_1211-094140_web.mp4` (thanh 5 ô, chip `Đối tượng #1 · 0.84`).
- Relay đang chạy (camera 0, ~17 fps), `loadavg 0.34` — máy rảnh, nên số đo dưới đây không bị nhiễu.

## 🔨 Công việc đã thực hiện

### 0. Đo TRƯỚC khi sửa — "lag" có nguyên nhân cụ thể
`render` đầy đủ, font 24, khung 640×480, 40 lần chạy sau warm:

| Cấu hình | ms/frame | riêng thanh |
|---|---|---|
| Bản đang ship sáng nay | **6,91** | **6,14 ms = 89 %** |
| Sau khi cache font | 2,90 | ~0,94 |
| Tắt thanh (mặc định mới) | **1,96** | — |

**Gốc:** `_do_rong_chu` gọi `ImageFont.truetype()` — **mở font từ đĩa 0,52 ms mỗi lần** — và thanh
gọi nó **40 lần/frame** (vòng thu cỡ chữ 3 bậc + từng ô ×2 cỡ chữ). `_glyph_bgr` đã có `lru_cache`
từ 05-11, phần **ĐO chữ** thì chưa ⇒ đúng kiểu rò "tính lại thứ bất biến mỗi frame".

Nên sửa **hai** thứ: (a) tắt thanh theo yêu cầu, (b) cache phần đo chữ — nếu ai bật lại thanh thì
cũng không còn trả 21 ms/frame.

### 1. `Visualizer(show_thanh=False)` (mặc định TẮT)
`render()` chỉ gọi `_ve_thanh_tren` khi `show_thanh`. Số liệu vẫn tính và vẫn đi vào CSV +
`status.json`; chỉ **HUD** không vẽ. Bật lại: `Visualizer(show_thanh=True)`.

### 2. Bỏ chip tên/điểm trên đỉnh ô
Nhánh bám bình thường chỉ còn `hud_style.ve_o_vien_tron(...)` — không `_ve_chip_tren_o`. Lý do kèm
theo (không chỉ "người dùng bảo"): chip làm ô trông như widget trang trí và **đè lên vật** khi vật
ở nửa trên khung — cùng lớp lỗi 25-11 đã phải bỏ nhãn khi đỉnh ô nằm trong dải HUD.

### 3. `LiveTrackConfig.show_thanh=False` — đường web theo cùng luật
Thanh của worker bị vẽ lại ~30 lần/giây cho cùng một thông tin khi `vos_every=3`. Số liệu đã có
trong `status.json` + panel web (chỗ người vận hành thật sự đọc).

## 📤 Output / Kết quả
- **Chạy thật** `./run demoip ghi --max-frames 25 --bbox 265,255,364,442` →
  `data/demoip_1211-160417_web.mp4`: ảnh chỉ còn **box xanh + mask + 4 góc ngắm**; không thanh,
  không chữ trên ô. Ảnh soi: `.scratch/hud_real/box_only_1.jpg`.
- **Gate**: `./run lint` sạch · `./run test` **2833 passed**, 7 deselected (488 s).
- File: `src/visualizer.py`, `src/live_tracking.py`, `tests/test_visualizer.py`,
  `tests/test_smooth_display.py`.

## 🐞 Vấn đề gặp phải & cách xử lý

1. **5 test đỏ — và đó là điều ĐÚNG.** Chúng khoá luật cũ: `test_hud_co_text_fps_va_do_tre`,
   `test_thanh_tren_co_nen_toi_ban_trong_suot`, `test_thanh_tren_khong_che_het_khung`,
   `test_nhan_tren_o_noi_ten_doi_tuong_va_khong_de_len_mask`, `test_hud_co_tuoi_overlay`. Không xoá
   test nào — đổi chúng thành **đối chứng dương** dùng `show_thanh=True` (chúng kiểm *nội dung*
   thanh, không kiểm *việc thanh có hiện*) và **đảo nghĩa** test nhãn thành
   `test_KHONG_con_chu_nao_tren_o_chi_box` + giữ assert "mask vẫn phải được tô".
2. **Thanh bị bỏ nhưng `_do_rong_chu` vẫn là mìn**: chip trạng thái ở đáy và nhãn "CHƯA XÁC MINH"
   còn dùng nó. Nếu chỉ tắt thanh mà không cache thì đo lại vẫn ~2,9 ms; cache rồi còn 1,96 ms.
3. **Đường web lệch đường CLI** nếu chỉ sửa `visualizer.py` — đã kiểm: `grep show_thanh` trước khi
   sửa = 0 kết quả ở `live_tracking.py`, tức thanh web vẫn vẽ. Sửa cả hai.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Chưa đo lại FPS hiển thị của phiên thật** trước/sau (cần ≥3 lần + `±`, `scripts/repeatability.py`).
      Con số trong log là **chi phí vẽ một frame** (micro-benchmark), không phải FPS phiên.
- [ ] Nếu người dùng muốn xem số khi demo: `--hud-scale` + `show_thanh=True` là đường bật lại, hoặc
      xem panel web (đã có `measured_fps`, `vos_fps`, `mask_age`).
- [ ] Nhãn "CHƯA XÁC MINH" trên ô vẫn dán khi đủ chỗ — cân nhắc bỏ luôn nếu người dùng thấy vướng
      (chip ở đáy đã nói cùng thông tin).
- [ ] `nhan_doi_tuong()` giờ **không còn caller nào** trong `render()` (chỉ test đọc). Giữ hay xoá
      cần quyết — xoá thì mất khả năng bật lại chip dễ dàng.

## 📚 Tài liệu tham khảo
- `docs/task/11-12-2026-lam-lai-hud-theo-anh-mau.md` — bố cục sáng nay (nguồn của thanh + chip).
- `AGENTS.md` §6: "0/None ≠ đã đo", luật không dán nhãn khi đỉnh ô trong dải HUD (25-11).
- `docs/task/25-11-2026-lag-2004ms-va-cong-bao-oan-khi-may-cham.md` — lần trước "lag" là môi trường;
  lần này là chi phí vẽ, đã tách bằng micro-benchmark.
