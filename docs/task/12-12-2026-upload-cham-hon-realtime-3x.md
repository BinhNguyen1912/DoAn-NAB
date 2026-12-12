# Ngày 12-12-2026 (khuya) — Upload video CHẬM hơn realtime 3×, và tôi đã trả lời SAI một lượt

## 🎯 Mục tiêu
Người dùng hỏi: *"nếu upload video thì nó có nhanh hơn chạy realtime không"*, rồi *"sửa có ảnh hưởng
luồng realtime hiện tại không"*. Việc của phiên này là **trả lời bằng số đo**, không bằng suy luận.

## 📥 Input
- `./run demoip` đã chạy OK (theo người dùng).
- `data/clip_be2.mp4`: 444 frame @ 30 fps = 14,8 s.
- Máy: CPU (không GPU), `image_size 192`.

## 🔨 Công việc đã thực hiện

### 0. Sai lầm của tôi ở lượt đầu — ghi lại vì nó là bài học
Tôi đo `tools/live_worker.py --max-fps 1000` (ra 12,25 s) rồi kết luận **"upload chỉ nhanh hơn
realtime 1,4×"**. **SAI**: đường upload KHÔNG dùng `live_worker`.

Đọc `src/worker/command.py` mới thấy hai đường **hai hàm dựng lệnh khác nhau**:

| | upload video | realtime (web) |
|---|---|---|
| class API | `SubprocessPipelineRunner` | `WorkerFrameSource` |
| hàm dựng lệnh | **`build_command`** | **`build_live_worker_command`** |
| script | `tools/run_live.py` | `tools/live_worker.py` |
| `--max-fps` | **không có** | có, `=30` |
| `vos_every` | **1** (model MỖI frame) | 3 + LK nội suy |
| `sleep` trong vòng phát | **không** | có (`live_tracking.py:936`) |

### 1. Đo đường upload THẬT (`run_live.py`), 3 lần
```
400 frame, @192, --no-reid:
  lần 1: 49,02 s   lần 2: 50,35 s   lần 3: 50,09 s
```
So với realtime (`live_worker`, 400 frame): **17,43 s** (paces 30 fps) / **12,25 s** (`--max-fps 1000`).

⇒ **Upload CHẬM hơn realtime ~3×**, ngược hẳn câu trả lời đầu của tôi.

Nguyên nhân **không phải** pace 30 fps (upload không pace) mà là **`vos_every`**:
- upload: `run_live.py` chạy model **mỗi frame** ⇒ `400 × ~120 ms ≈ 48 s` — khớp số đo.
- realtime: `live_worker` chạy model 1/3 frame + LK nội suy 2/3 ⇒ 3× nhanh hơn.

### 2. Trả lời câu "sửa có ảnh hưởng realtime không": **KHÔNG**
Hai đường dùng hai hàm dựng lệnh riêng (`build_command` vs `build_live_worker_command`), hai script
riêng. Sửa `run_live.py` / `vos_every` của upload không chạm `live_worker` — và ngược lại.

### 3. Khoá bằng test (đây là phần thật sự làm)
Thêm `tests/test_api_service.py::TestHaiDuongLenhTachBiet` (3 test):
1. `build_command` phải chạy `tools/run_live.py`, **không** có `--max-fps`, **không** dùng `live_worker`.
2. `build_live_worker_command` phải chạy `live_worker`, **luôn** có `--max-fps`, **không** chạy `run_live.py`.
3. Vòng capture (`LatestFrameSource._loop` trong `src/smooth_display.py`) **không** được pace theo
   `display_fps` — `sleep` chỉ được ở nhánh "nguồn cạn".

**Vì sao test #3 nằm ở `smooth_display.py` chứ không phải `run_live.py`:** bản đầu tôi viết
`assert "time.sleep(" not in run_live.py` và đột biến "thêm sleep vào run_live" **vẫn XANH** — vì
`run_live.py` không chứa vòng phát, nó gọi `run_smooth_display()`. Test khoá sai chỗ là test vô
dụng; đã dời và diễn tập lại.

## 📤 Output / Kết quả

| đường | 400 frame | `vos_every` | ghi chú |
|---|---|---|---|
| **upload** (`run_live.py`) | **49,0 / 50,4 / 50,1 s** | 1 | model mỗi frame |
| realtime pace 30 | 17,4 s | 3 + LK | |
| realtime `--max-fps 1000` | 12,3 s | 3 + LK | |
| clip gốc | 14,8 s | — | |

- `./run lint` sạch · `./run test` **2867 passed**, 7 deselected (393 s).
- **Diễn tập ĐỎ 3/3**: upload dùng nhầm `live_worker` → đỏ; upload bị thêm `--max-fps` → đỏ;
  vòng capture bị pace theo fps → đỏ. Checksum khôi phục trùng.

**File thay đổi:** `tests/test_api_service.py` (+3 test, +class `TestHaiDuongLenhTachBiet`).

## 🐞 Vấn đề gặp phải & cách xử lý
1. **Kết luận sai vì đo nhầm đường** (lỗi nặng nhất phiên này). Chỉ `grep "max_fps" src/api/adapters/`
   mới thấy `SubprocessPipelineRunner` không hề truyền `--max-fps`.
2. **Test khoá sai chỗ**: đặt test "không có sleep" vào `run_live.py` trong khi vòng phát ở
   `src/smooth_display.py::LatestFrameSource._loop`. Đột biến Đ3 xanh đã phơi ra.
3. `pytest -k` không lọc được khi class mới thêm nhưng tên hàm cũ — phải chạy lại cả file để chắc.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Chưa sửa gì về tốc độ** — quyết định của người dùng. Nếu muốn upload nhanh, hai lựa chọn:
      (a) thêm `vos_every` vào UI upload, **mặc định 1** (đúng từng frame) để artifact chấm mIoU còn
      nghĩa; (b) đổi mặc định sang 3 — **KHÔNG nên**, vì `run_live.py` không có LK ⇒ 2/3 frame phát
      lại mask cũ, và `mIoU` tính trên mask đó là số của frame khác.
- [ ] Số hiện tại là **n=3** cho upload, **n=1** cho realtime (đo trong phiên này). Muốn so chính thức
      phải chạy 3 lần/cấu hình chèn kẽ (`./run ab`), theo AGENTS §6.
- [ ] `AGENTS.md` §6 chưa có dòng nào về `vos_every` của **đường upload** — nên thêm, vì đây là chỗ
      dễ gây "số đo không tái lập" (cùng clip, cùng máy, khác `vos_every` ⇒ chênh 3×).

## 📚 Tài liệu tham khảo
- `src/worker/command.py` — hai hàm dựng lệnh (nguồn sự thật của việc tách đường).
- `src/api/adapters/subprocess_runner.py:51`, `src/api/adapters/worker_source.py:100`.
- `src/live_tracking.py:936` (pace của realtime), `src/smooth_display.py:41-80` (vòng capture).
- `AGENTS.md` §6: "n < 2 không kết luận", "đo trước, hứa sau".
