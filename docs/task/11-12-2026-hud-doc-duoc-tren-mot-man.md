# Ngày 11-12-2026 — HUD đọc được trên MỘT màn hình (`--hud-scale`, `--window-scale`)

## 🎯 Mục tiêu
Bối cảnh người dùng chốt: **demo bằng chính máy này, một màn hình, có cắm HDMI để chiếu** (chưa sửa
thiết lập HDMI). Trên một màn 1280×720:
- chữ HUD **16 px** trên khung 640×480 **không đọc được** khi ngồi xa;
- cửa sổ **640×480** chỉ chiếm **1/4** màn hình.

Mục tiêu: hai cờ **chỉ đổi tầng hiển thị**, không đụng pipeline/mask/bbox/metrics.

## 📥 Input
- Đo trên máy: `cv2` build với **Qt 5.15.19** (`GUI: QT5`), `cv2.imshow+waitKey(1)` @640×480 =
  **3,34 ms/frame ⇒ 299 lần/s** (không phải nút thắt).
- `powershell [Screen]::AllScreens` → **1 màn 1280×720** ⇒ HDMI đang mirror hoặc chưa detect.
- `Visualizer.__init__` đã có `font_size` nhưng **chưa có cờ CLI nào**.
- Yêu cầu người dùng: "hiện làm 1 màn trước đi, tôi chưa có sửa hdmi".

## 🔨 Công việc đã thực hiện

### 1. Hai cờ mới (`tools/run_live.py`)
| Cờ | Mặc định | Tác dụng |
|---|---|---|
| `--hud-scale S` | `1.0` (= 16 px) | `Visualizer(font_size=round(16·S))` |
| `--window-scale S` | `1.0` | `cv2.resizeWindow(win, w·S, h·S)` ở lần `imshow` ĐẦU |

`resizeWindow` phải làm ở **lần imshow đầu** vì `_run_display` không biết kích thước frame trước đó.

### 2. Provenance (bắt buộc — cùng lớp lỗi 25-11)
`run_info` ghi `hud_scale` + `window_scale` (giá trị **hiệu lực**). Thiếu thì hai phiên **trông khác
nhau** mà `run_info` y hệt ⇒ ảnh chụp màn hình trong báo cáo không tái lập được.

### 3. `./run demoip` mặc định cho một màn
```
--hud-scale 1.5      → chữ HUD 16 → 24 px
--window-scale 1.6   → cửa sổ 640×480 → 1024×768 (vừa 1280×720, chừa thanh tiêu đề)
```
Cờ người dùng truyền sau vẫn đè được (quy ước của khối này).

## 📤 Output / Kết quả
- **Chạy thật** (`./run demoip --max-frames 8 --bbox 265,255,364,442`):
  `run_info` → `"hud_scale": 1.5, "window_scale": 1.6` ✅
- `ts_ms` vẫn đúng sau thay đổi: 25 dòng, **tăng đơn điệu** ✅ (không hồi quy cột vừa thêm).
- **4 test mới** `TestHudDeDocTrenMotMan`:
  1. parser nhận cả hai cờ;
  2. **đường nối** `_make_visualizer` đổi `font_size` thật;
  3. `resizeWindow` được gọi với **đúng 2×** kích thước frame (đọc từ chính fixture, không hardcode);
  4. `run_info` ghi hai giá trị.
- **Diễn tập đột biến** (khôi phục bằng sha256, checksum trùng):
  | Đột biến | Kết quả |
  |---|---|
  | bỏ `hud_scale` khỏi `run_info` | **ĐỎ** (test 4) |
  | bỏ `cv2.resizeWindow(...)` | **ĐỎ** (test 3) |
  | bỏ `font_size=` khỏi `_make_visualizer` | **ĐỎ** (test 2) — nhưng chỉ sau khi **sửa test** |
- `./run lint`: **0 lỗi ngoài `.scratch/`**.
- `pytest -m "not slow"`: **2 738 passed**, 2 skipped, 7 deselected (653 s), 0 failed.

## 🐞 Vấn đề gặp phải & cách xử lý
- **Test 3 đỏ vì kỳ vọng SAI của tôi**, không phải code sai: tôi hardcode "cửa sổ phải > 640×480",
  nhưng fixture là **320×240** ⇒ đúng phải là **640×480**. Sửa test đọc kích thước từ chính video.
  (Cùng bài học "số literal phải từ nguồn độc lập", nhưng nguồn đúng ở đây là **file fixture**, không
  phải con số tôi nhớ.)
- **Test 2 SỐNG SÓT đột biến M3** ở bản đầu: nó chỉ so `Visualizer(16)` với `Visualizer(24)` — kiểm
  *khả năng* của class, không kiểm *đường nối*. Đã đổi sang gọi `_make_visualizer(...)` rồi diễn tập
  lại: **ĐỎ**. Đây đúng lớp lỗi "cờ chết" AGENTS §6 đã ghi (2 lần trước: `show_trajectory`,
  `min_obj_score_draw`).
- **Test 4 bản đầu chạy cả `main()`** và đỏ vì lý do sai (phiên `--display` thoát trước khi ghi
  `run_info`). Đổi sang gọi thẳng `_write_run_info(SimpleNamespace(...))` — chạm đúng hàm.
- **HDMI chưa sửa**: `AllScreens` chỉ thấy 1 màn 1280×720 ⇒ khi cắm projector, Windows đang **mirror**.
  Chữ sẽ bị ép về 1280×720. **Phải Extend** (Windows → Display → Extend) trước buổi demo.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Trước demo**: cắm HDMI → `powershell [Screen]::AllScreens` phải ra **2 màn**; chọn **Extend**;
      chạy `./run demoip` rồi kéo cửa sổ sang màn chiếu, đo lại chữ có đọc được từ cuối phòng không.
- [ ] Nếu cần chữ to hơn nữa: `--hud-scale 2` (32 px) — **đo lại** xem HUD có che vật không.
- [ ] Cân nhắc `--fullscreen` (đã test `WND_PROP_FULLSCREEN` chạy được) cho buổi chiếu — **chưa làm**
      vì người dùng chưa yêu cầu và nó che mất thanh tiêu đề để kéo cửa sổ.
- [ ] **Vẫn chưa có `_raw`**: ba phiên liên tiếp không ghi video ⇒ chưa chấm được mask có đúng vật.
      Chạy `./run demoip ghi` khi demo xong.

## 📚 Tài liệu tham khảo
- `AGENTS.md` §6 (cờ phải đi hết đường: argparse → config → nơi tiêu thụ; provenance cho cờ đổi hiển thị).
- `src/metrics_logger.py:464` (`run_info_path_for`), `tools/run_live.py:424` (`_make_visualizer`).
- `tests/test_run_live_cli.py::TestHudDeDocTrenMotMan` (4 test).
- `CODING_STANDARDS.md` — test chạm GUI phải giả lập `cv2` (không gọi GUI thật trong test).
