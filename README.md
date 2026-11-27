# Camera AI — Bám bắt đối tượng theo thời gian thực (SAMURAI streaming)

Hệ thống nhận diện, phân đoạn và bám bắt đối tượng trong video real-time, xây dựng trên
**SAM 2.1 (config SAMURAI)** ở chế độ streaming từng frame — khớp 7 yêu cầu của đề cương
"Xây dựng hệ thống Camera AI bám bắt đối tượng theo thời gian thực".

> ⚠️ **Trung thực về hiệu năng (ADR-0002):** đo trên laptop CPU không GPU rời
> (`data/demoip_1124-110536_summary.json`, `image_size 192`): suy luận **142,1 ms** mean / **180,1 ms**
> p95 ⇒ **7,0 lần mask/giây**; hình hiển thị **~20 FPS** nhờ luồng vẽ riêng (mask vẫn ~0,14–0,2 s tuổi).
> Con số **0,2–0,3 FPS** là của `image_size 1024` (đo 10-2026, `docs/colab-gpu.md`) — **không** phải cấu
> hình demo. Mọi số liệu được đo và GHI RA FILE; nhịp phát video tự khai trong `summary.json`
> (`ti_le_thoi_luong` = 1,0 là đúng thực gian).

## Kiến trúc (6 module)

```
VideoSource ──► TrackerEngine ──► Visualizer (HUD)
(webcam/RTSP/     (SAM 2.1 tiny,        │
 file)            streaming per-frame)  ├─► PromptSelector (kéo chuột chọn/r chọn lại)
                                        ├─► MetricsLogger (CSV + summary JSON)
                                        └─► cửa sổ OpenCV / video out mp4
```

- `src/video_source.py` — 1 interface cho 4 nguồn: webcam index, RTSP, video file, **thư mục ảnh** (frames).
- `src/tracker_engine.py` — seam trung tâm: `start(bbox)` → `process(frame)` mỗi frame →
  mask + bbox + điểm tin cậy + ms. Đóng gói SAMURAI nguyên bản (Kalman + memory bank).
- `src/prompt_selector.py` — máy trạng thái kéo-thả chọn ô; phím **r** chọn lại đối tượng.
- `src/visualizer.py` — HUD: mask alpha + ô bao + quỹ đạo (deque giới hạn) + 3 dòng
  FPS/độ trễ/**điểm tin cậy** (nhãn tiếng Việt qua PIL font TTF) + banner đỏ
  `MẤT DẤU — bấm r chọn lại` khi mask rỗng + ghi mp4.
- `src/metrics_logger.py` — hàm thuần: CSV từng frame + summary mean/p95/tỷ lệ mất dấu.
- `src/reid.py` + `src/appearance.py` — tái nhận diện: máy trạng thái `tracking → lost → reacquiring`
  với 2 cue dùng chung: **khuôn mặt** (YuNet + SFace, ADR-0003) và **đặc trưng vật thể**
  (covariance + HSV hist + cascade NCC — dùng được cho vật không có mặt như chai/remote).
- Cấu hình YAML: `configs/default.yaml` (checkpoint, nguồn, ghi mp4, metrics, re-ID).

## 0. Gõ tắt — `./run`

```bash
./run demo      # demo webcam mượt + ghi video/số liệu (tự bật môi trường conda)
./run test      # test nhanh ~10 giây
./run api       # backend FastAPI + giao diện (mở http://127.0.0.1:8000/docs)
./run web       # build frontend React vào web/dist để API phục vụ luôn ở "/"
./run help      # xem tất cả lệnh tắt
./run aliases --install   # (tuỳ chọn) tạo alias ngắn hơn: demo, testfast, charts…
```
Danh sách đầy đủ + giải thích từng lệnh: `docs/cheatsheet-lenh.md`.

## 0a. Làm việc nhóm / với AI agent — quy trình Git

`docs/quy-trinh-git.md`: mỗi nhiệm vụ một nhánh ngắn hạn → **PR** → người phụ trách merge; quy tắc
hạn chế conflict (file "nóng", append thay vì chèn giữa, PR nhỏ); quy ước tag (tối đa 2 tag sống).

## 0b. Chưa biết thuật ngữ? Đọc file này trước

**`docs/cheatsheet-lenh.md`** — mọi lệnh cần dùng, mỗi lệnh có giải thích "làm gì → kỳ vọng → khi nào dùng".
**`docs/giai-thich-do-an.md`** — giải thích toàn bộ đồ án bằng ngôn ngữ đời thường: từ điển thuật ngữ
(AI, mô hình, mask, FPS, GPU…), hệ thống hoạt động ra sao, Colab là gì và vì sao cần, thiết bị của bạn
mạnh/yếu chỗ nào, bảng "bị gì → cần gì → đã làm gì", và 8 câu trả lời mẫu cho hội đồng.
**`docs/doi-chieu-yeu-cau-gvhd.md`** — đối chiếu **12 yêu cầu của GVHD** với file + số đo cụ thể
(dùng thẳng làm phụ lục báo cáo: mỗi yêu cầu một dòng, kèm chỗ còn thiếu).

## 1. Cài đặt từ clone mới (tái tạo được)

```bash
# 0) python 3.10+ + conda
conda create -n samurai python=3.10 -y
conda activate samurai

# 1) dependencies của repo
pip install -r requirements.txt          # numpy, opencv, pytest, pyyaml, pillow
pip install torch torchvision            # CPU: mặc định; Colab: đã có sẵn CUDA

# 2) clone SAMURAI vào thư mục repo (không vendor trong Git)
git clone https://github.com/yangchris11/samurai.git samurai

# 3) config SAM 2 của SAMURAI — nằm sẵn trong package, không cần copy vào repo:
#    `samurai/sam2/sam2/configs/` (hydra tìm theo package; giữ nguyên value
#    `model_cfg` trong configs/default.yaml nếu không rõ về hydra search path)

# 4) tải checkpoint SAM 2.1 tiny
mkdir -p samurai/sam2/checkpoints
cd samurai/sam2/checkpoints
wget https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_tiny.pt
cd ../../..

# 5) cài package sam2 của SAMURAI + phụ thuộc riêng của SAMURAI
#    (không nằm trong setup.py của sam2 nên phải cài tay)
pip install -e samurai/sam2
pip install loguru scipy           # loguru: sam2/modeling/sam2_base.py
                                   # scipy : sam2/utils/kalman_filter.py (Kalman của SAMURAI)

# 6) tải model khuôn mặt cho tái nhận diện (ADR-0003) — ~39 MB, đặt trong models/face/
mkdir -p models/face
curl -L -o models/face/face_detection_yunet_2023mar.onnx \
  https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx
curl -L -o models/face/face_recognition_sface_2021dec.onnx \
  https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx

# 7) chạy test (không cần camera; test "slow" cần checkpoint)
python -m pytest tests/ -m "not slow"
python -m pytest tests/                # full suite
```

> SAMURAI dùng SAM 2 làm backbone — tham chiếu config: `configs/samurai/sam2.1_hiera_t.yaml`
> (đây là yaml gốc SAMURAI, giữ nguyên; đổi checkpoint/tham số chỉ nằm trong
> `configs/default.yaml` của repo này).

## 2. Chạy

```bash
conda activate samurai
```

### Live + chọn đối tượng bằng chuột (máy có camera + màn hình)

```bash
python tools/run_live.py --source 0 --display        # webcam tích hợp
python tools/run_live.py --source 1 --display        # camera USB rời
python tools/run_live.py --source rtsp://IP:554/stream --display   # camera điện thoại/IP
```

Kéo chuột vẽ ô quanh đối tượng → thả chuột → bám; **r** chọn lại trên frame hiện tại,
**q/ESC** thoát.

### Webcam laptop khi usbipd kẹt `Device busy (exported)` — relay qua HTTP

USB/IP chuyển *nguyên thiết bị* vào WSL, nhưng khi driver kẹt trạng thái `exported` thì `attach`
không vào nữa (đã gặp 04-11: unbind/bind lại, dừng `FrameServer`, kill ZaloCall, restart service,
**reboot** — vẫn lỗi). Cách khác, không cần Admin và không phải reboot: **để Windows mở webcam rồi
phát MJPEG**, WSL đọc như một *camera IP*.

```bash
# 1 lần trên Windows (PowerShell, KHÔNG cần Admin) — tạo venv riêng + cài opencv (~40 MB)
powershell -ExecutionPolicy Bypass -File D:\DOAN-NAB\tools\setup_cam_relay.ps1

# (WSL) bật relay + in URL
./run relay                 # → http://<IP-Windows>:8090/video
./run relay status          # đang chạy? độ phân giải/fps
./run relay stop            # tắt

# (WSL) demo bám VẬT bằng webcam qua relay (tự bật relay)
./run demoip                # = relay + run_live --display --smooth --no-reid --image-size 192
                                 # (re-ID TẮT mặc định từ 23-11: mIoU 0,4236 vs 0,7794 — bật lại bằng --reid)
                                 # tự ghi data/demoip_<mốc>.mp4 + metrics + summary
```

Kiểm tra nhanh bằng trình duyệt: `http://<IP-Windows>:8090/` (có ảnh live). Snapshot 1 khung:
`curl -o s.jpg http://<IP-Windows>:8090/snapshot.jpg`.

**Pipeline đọc `/snapshot.jpg` (ảnh JPEG rời), không đọc `/video` (MJPEG)** — từ 05-11-2026.
Lý do: hỏi từng ảnh theo nhịp suy luận (~5 FPS) không phải chờ FFMPEG demux/buffer; `HttpSnapshotSource`
tự nhận URL `.jpg`/`/snapshot`. Đo trong pipeline (12 frame, `image_size 256`, headless): MJPEG 176 ms
vs snapshot **171 ms**/frame — đo riêng lẻ thì 30,2 ms vs 8,4 ms, nhưng phần lớn 30 ms là *chờ* relay
phát 20 fps chứ không phải decode. Xem URL snapshot: `bash scripts/cam_relay.sh snapurl`.

**Đo thật 04-11-2026** (relay + pipeline, `image_size 320`): luồng MJPEG **640×480 @ ~21 fps**,
pipeline đọc 4 frame OK, **0/4 mất dấu**, 305 ms/frame ≈ 3,3 FPS, CPU 321 %, RAM 593 MB.

**Hai lỗi đã gặp và đã sửa (để không mất buổi demo):**
- Console Windows cp1252 → in chữ Việt là `UnicodeEncodeError` chết cả relay ⇒ ép `stdout` sang UTF-8.
- `send_error(503, "chưa có khung hình")` → status line HTTP chỉ nhận **latin-1** ⇒ dùng thông điệp **ASCII**.
- Khởi động bằng `powershell Start-Process -RedirectStandardOutput` **giữ pipe** làm lệnh trong WSL treo
  vô hạn (đo: >90 s) ⇒ đổi sang `Invoke-CimMethod Win32_Process` (trả về sau 1,3 s).

### Camera điện thoại (iPhone / Android) — nguồn mạng

Repo hỗ trợ **2 dạng URL** (chỉ cần app hiện đúng 1 trong 2):

| Dạng | Ví dụ | Adapter |
|---|---|---|
| MJPEG qua HTTP | `http://192.168.1.25:8080/video` | `HttpVideoSource` |
| RTSP | `rtsp://192.168.1.25:554/stream` | `RtspVideoSource` |

**Không biết IP/URL của điện thoại?** Quét mạng LAN để tìm:
```bash
python tools/find_phone_camera.py                       # tự đoán subnet của máy
python tools/find_phone_camera.py --subnet 192.168.1    # hoặc chỉ định
# → [OK] http://192.168.1.7:8080/video → 640x480
# → python tools/run_live.py --source "http://192.168.1.7:8080/video" --display
```

**Kiểm nguồn trước khi chạy pipeline** (nhanh, không cần model):
```bash
python tools/check_video_source.py --source "http://192.168.1.25:8080/video" --num 10
# → [nguồn] '...' → HttpVideoSource | kích thước (W,H)=(640, 360) | FPS nguồn=25.0
```
Rồi:
```bash
python tools/run_live.py --source "http://192.168.1.25:8080/video" --display
```

Checklist khi không kết nối được:
1. **IP thật** hiện trên app (chuỗi `192.168.x.x` chỉ là ví dụ — dùng đúng IP như `192.168.1.25`).
2. Điện thoại và máy tính **cùng một mạng Wi-Fi**; app đã bấm **Start server**.
3. Đúng **đường dẫn stream**: nhiều app MJPEG dùng `/video` (có app dùng `/videofeed`).
4. App chỉ phát **RTSP** → dùng `rtsp://…` thay vì `http://…`.
5. WSL2 ra được mạng LAN, nhưng nếu vẫn lỗi: thử từ Windows bằng env Windows (xem mục cài đặt).

#### Riêng iPhone — 3 điều hay làm sai

1. **Cấp quyền "Local Network"** (iOS 14+): app camera server cần quyền này để máy tính truy cập
   được. Vào **Settings → Privacy & Security → Local Network** → bật cho app. Nếu lúc mở app có
   hộp thoại hỏi → bấm **Allow** (bấm Don't Allow là mất kết nối, phải vào Settings bật lại).
2. **Giữ app ở foreground + khoá tự động TẮT**: iOS dừng server khi app xuống nền hoặc màn hình tắt.
   Đặt **Settings → Display & Brightness → Auto-Lock = Never** trong lúc demo, và không chuyển app.
3. **Đúng loại app**: app phải là **server** (hiện URL) chứ không phải app *xem* camera. Dấu hiệu đúng:
   màn hình app có dòng `http://192.168.x.x:PORT/...` hoặc `rtsp://...`. App chỉ tạo "virtual webcam"
   cho Windows (DroidCam/Iriun/EpocCam) **không dùng được** với repo này.

Nếu app hiện URL mà dạng đường dẫn lạ, quét rộng hơn:
```bash
python tools/find_phone_camera.py --ports 8080,8081,8082,8088,8090,4747,5000 \
  --paths /video,/videofeed,/mjpegfeed,/stream
```

### Headless — 1 lệnh trên video file (server/Colab, không màn hình)

```bash
python tools/run_live.py \
  --source data/video.mp4 \
  --bbox "120,80,60,60" \
  --record data/ket_qua.mp4 \
  --metrics-csv data/metrics.csv \
  --metrics-summary data/summary.json
```

→ Xuất: `data/ket_qua.mp4` (mask + ô bao + quỹ đạo + HUD), `data/metrics.csv` (tâm, ms,
score, cờ mất dấu từng frame — vẽ quỹ đạo cho báo cáo), `data/summary.json`
(mean/p95 latency, FPS hiệu dụng, tỷ lệ mất dấu), và `data/run_info.json`
(**provenance lần đo**: `git_rev`, nguồn, `image_size`, ngưỡng re-ID, mốc thời gian —
để lần đo THẤT BẠI tự giải thích được và hội đồng đối chiếu số với code).

### Đổi model/tham số qua file YAML (không sửa code)

Sửa `configs/default.yaml` (hoặc tạo file riêng):

```yaml
checkpoint: samurai/sam2/checkpoints/sam2.1_hiera_small.pt   # đổi checkpoint
source: data/video_demo.mp4                                  # nguồn mặc định
record_enabled: true                                         # bật ghi khi chạy lệnh
```

```bash
python tools/run_live.py --config configs/my.yaml            # CLI flag vẫn đè được YAML
```

## 2b. Web app — upload video → chọn đối tượng → xem kết quả

Backend FastAPI + frontend React, **không cần GPU, không cần database** (job lưu trên filesystem).

```bash
# lần đầu: cài frontend rồi build vào web/dist
./run web
# chạy backend, API tự phục vụ luôn giao diện đã build
./run api
# → mở http://127.0.0.1:8000/            (giao diện)
#   mở http://127.0.0.1:8000/docs       (thử API trực tiếp)
```

Kiểm thử tự động:

```bash
./run webtest   # vitest: toán học quy đổi toạ độ canvas → pixel video
./run e2e       # E2E TRÌNH DUYỆT THẬT (Chrome + Playwright): upload → kéo chuột chọn vật
                # → chờ job xong → kiểm video phát được + bảng số liệu + tải CSV
                #   (cần Windows có Chrome/Edge và playwright: cd web && npm i -D playwright)
```

> ⚠️ **Codec:** `out.mp4` do OpenCV ghi là **mp4v** — Chrome/Edge **không** giải mã được (đo 08-11:
> `canPlayType('video/mp4; codecs="mp4v.20.9"')` trả `""`, `videoWidth = 0`). Vì vậy sau khi pipeline
> xong, `src/worker/web_export.py` chuyển sang **`out_web.mp4` (H.264 + faststart)** bằng
> `imageio-ffmpeg` (cài qua pip, không cần sudo) và UI phát bản đó; bản gốc vẫn để tải về xem bằng VLC.
> CLI `--record demo.mp4` cũng vậy (từ 09-11): ghi xong tự xuất thêm **`demo_web.mp4`** H.264 — đo thật
> trên `data/h264_check.mp4`: bản gốc `mpeg4 (mp4v)`, bản web `h264 (High) (avc1)`, yuv420p.

Chế độ dev frontend (sửa code là tự reload, cần backend chạy song song ở terminal khác):

```bash
./run api          # terminal 1
./run webdev       # terminal 2 → http://127.0.0.1:5173
```

Luồng xử lý:

```text
upload video → POST /api/jobs (lưu theo từng 1 MB, không nạp vào RAM)
     ↓
preview frame đầu → GET /api/jobs/{id}/preview  (vẽ canvas kéo chuột chọn bbox)
     ↓
chọn đối tượng → POST /api/jobs/{id}/select     (khởi chạy pipeline ở NỀN)
     ↓
poll 1 s/lần → GET /api/jobs/{id}               (state + progress thật từ progress.json)
     ↓
done → GET /api/jobs/{id}/artifacts/out.mp4     (+ metrics.csv, summary.json)
```

Kiến trúc tách tầng (đo 08-11-2026): API **không import torch/SAM 2** — xử lý nặng nằm ở
`tools/run_live.py` do `src/worker/runner.py` khởi chạy bằng subprocess trong conda env.
Nhờ vậy backend chạy được trên VPS 4 GB RAM, còn pipeline thật có thể đẩy sang GPU thuê
theo giờ mà **không phải sửa API** (xem `docs/task/08-11-2026-*`).

### Phát trực tiếp + bám đối tượng trên live (Phase 4)

```bash
# chế độ raw: chỉ phát khung hình (nhẹ, không cần model)
curl -X POST localhost:8000/api/live/start -H 'Content-Type: application/json' \
     -d '{"source": "0"}'

# chế độ track: BÁM ĐỐI TƯỢNG — chạy worker model ở TIẾN TRÌNH RIÊNG (API vẫn không import torch)
curl -X POST localhost:8000/api/live/start -H 'Content-Type: application/json' \
     -d '{"source": "data/video.mp4", "mode": "track",
          "bbox": {"x": 120, "y": 80, "w": 60, "h": 60}, "image_size": 192}'

# vos_every: chạy model mỗi N frame; các frame còn lại nội suy bằng LK optical flow
#             (mặc định 3; 1 = model mỗi frame, tắt LK)
curl -X POST localhost:8000/api/live/start -H 'Content-Type: application/json' \
     -d '{"source": "0", "mode": "track", "bbox": {"x":120,"y":80,"w":60,"h":60}, "vos_every": 3}'

curl localhost:8000/api/live/status     # state, frames, measured_fps (FPS THỰC ĐO)
curl localhost:8000/api/live/frame      # 1 frame JPEG (để đóng băng & kéo chuột chọn đối tượng)
curl -X POST localhost:8000/api/live/stop
```

Trên giao diện: mục **4. Phát trực tiếp** → nhập nguồn → *Bật phát* → *Chọn đối tượng để bám* →
kéo chuột quanh vật (**kéo xong là bám ngay** — không cần bấm thêm nút; muốn đặt điểm dương/âm thì
click trước khi kéo).

**Số đo trên máy này** (`data/binh1.mp4` 1280×720, `image_size=192`, 30 s/phiên):

| `vos_every` | FPS hiển thị | Nhịp mask mới (VOS) | VOS ms | LK ms | IoU mask liên tiếp |
|---|---|---|---|---|---|
| 1 (tắt LK) | 8,8 | 8,8 | 87 | — | 0,990 |
| **3 (mặc định)** | **29,9** | 8,6 | 100 | 2,7 | 0,963 |
| 6 | 29,8 | 5,1 | 88 | 3,2 | 0,921 |

> **Nội suy LK giữ ô bao tốt đến đâu** (đo 08-11, `image_size=192`, 900 frame/cấu hình, 3 lần/cấu
> hình): `drift_iou` = IoU giữa ô bao **người xem đã thấy ở đúng frame đó** và ô bao VOS sửa lại —
> binh1: **0,88–0,89** (p05 0,66–0,72); binh1_simloss: 0,87 (p05 0,64).
> **Tuổi dữ liệu ảnh người xem thực thấy** — có **hai định nghĩa**, đừng trộn (từ 14-11):
> `mask_age_cu_ms` = tuổi mask + thời gian suy luận (**định nghĩa cũ**): p95 **210–250 ms** ở mọi
> `vos_every` ∈ {2, 3, 6} — vì VOS chỉ chạy được 7,5–9,7 lần/giây (`vos_ms` 84–130 ms), nên giảm
> `vos_every` **không** làm mask mới hơn. `mask_age_total_ms` = queue + pre + vos + post + age
> (**tuổi dữ liệu thật**, đo 14-11: p95 **268,7–301,2 ms**, 3 lần, `data/chu_ky_chai_binh1_1vong_lan{1,2,3}_metrics.json`).
> HUD 30 FPS nhưng mask/ô bao lấy từ kết quả model cũ khoảng **0,25–0,3 giây** — không được mô tả là
> "mask 30 FPS".
> ⚠️ Trên `binh2`: drift p05 = **0,00** (VOS trả mask rỗng 26 lần) ⇒ **không** được nói "hybrid luôn
> bám được". Ngưỡng nhiễu (3 lần cùng cấu hình): `drift_iou` ±0,004, `drift_iou_p05` ±0,057,
> `vos_fps` ±1,2 %, `measured_fps` ±0,3 %, `mask_age_p95` ±3 ms.
> Số liệu: `data/drift_2026-11-08_metrics.json`; ngưỡng đăng ký trước & kết luận: xem log 08-11.

> **Từng mẫu drift ra CSV** (ticket 15, đo 13-11, số lấy từ
> `data/drift_series_2026-11-13_130246_metrics.json` — đo LẠI sau khi sửa lỗi mất dòng): mỗi kết quả
> VOS sinh 1 dòng `data/drift_samples_<clip>_<mốc>.csv` (`frame_idx, seq, vos_ms, empty, drift_iou,
> bbox`), kèm `.meta.json` có `git_rev`/`lenh`/`do_luc`. Phân tích:
> `python scripts/analyze_drift_samples.py --windows 20 50 100 200`.
> Số đo được (nhịp VOS **6,1–6,6** lần/giây qua API; nhịp dòng CSV 6,4–6,5): binh1 ×3 có
> **`drift_iou` 0,863–0,867, p05 0,645–0,648**, 0 % mask rỗng; binh2 có `drift_iou` 0,4665, p05 0,000
> với **21,8 % lần VOS trả mask rỗng**; cảnh tĩnh (frame lặp 300 lần) có **0,9951** (p05 0,9884,
> n = 364) ⇒ bookkeeping so-cặp-frame đúng ⇒ **p05 thấp là lỗi bám/mất dấu thật, không phải lỗi đo**.
> **Ngưỡng p05 = 0,70 đăng ký trước 08-11 bị bác**: trên binh1 nó báo động 100 % cửa sổ ở W ≥ 100,
> 74–84 % ở W = 50, 45–47 % ở W = 20. Ngưỡng **0,30** thì 0 % báo oan trên binh1 và bắt 100 % trên
> binh2. Độ trễ phát hiện ≈ độ dài cửa sổ (binh2: 15/45/95/195 mẫu ở W = 20/50/100/200) — xem log
> 13-11.

> Số **đo lại ngày 08-11** sau khi sửa bug ô chọn `(x,y,w,h)` → `(x1,y1,x2,y2)` (xem
> `docs/task/08-11-2026-minh-bach-nhip-mask-va-fix-bbox-live.md`). Bảng cũ (10,1 FPS) đo bằng ô chọn
> SAI nên chỉ giữ làm mốc lịch sử.

`image_size` mặc định cho live là **192**; để 1024 (mặc định SAM 2) chỉ còn **~0,4 FPS**
(đo 08-11: 2 frame trong 6 s) nên rất dễ tưởng là treo.

Nguyên tắc đã giữ:
- **API không import torch/SAM 2**: worker (`tools/live_worker.py`) chạy ở tiến trình riêng, ghi
  `frame.jpg` + `status.json` vào `/dev/shm/doan-live` (tmpfs), API chỉ đọc file mới nhất.
- **FPS báo cáo = frame MỚI thực sự**, không phải số lần đọc file (bug thật 08-11: API báo 15 FPS
  trong khi worker bám được 0,4 FPS).
- **Hybrid VOS + LK (Phase 4c)**: model chạy ở **luồng riêng**, luồng phát chỉ đọc frame + nội suy
  bằng LK (`src/light_tracker.py`, ~2–5 ms) + vẽ + ghi. Chạy đơn luồng chỉ được 18 FPS vì 108 ms
  của model chặn nhịp phát; tách luồng mới đạt 29,8 FPS.
- **Nói thật trong báo cáo:** mask chỉ **mới** ở nhịp VOS (8,6 lần/giây với `vos_every=3`); giữa hai
  lần là mask cũ được **tịnh tiến** theo LK — không được claim "mask 30 FPS". UI hiện đúng hai nhịp
  (`/api/live/status` có `mask_fps`, `stability` + `stability_n` — `stability = null` ⇔ `stability_n = 0`
  là **chưa đo**, khác `0,0` đo được; `latency_ms`; và hai chỉ số **chẩn đoán**:
  `empty_frac_window`/`empty_window_n` = tỉ lệ lần VOS trả mask rỗng trong 200 lần gần nhất,
  `drift_p05`/`drift_n` = IoU **tự nhất quán** giữa ô đang hiển thị và lần VOS kế tiếp — `null` =
  **chưa đo**, không phải 0), nguồn không có model thì ẩn dòng.
- **Chống nhấp nháy mask (`--mask-smoothing`, mặc định 1.0 = TẮT):** đo trên 3 clip cho thấy **không
  phân biệt được** trong nhiễu giữa hai lần chạy (0,681 vs 0,706 — SAM 2 không tất định) ⇒ để tắt
  mặc định. Sau khi sửa lỗi P1 (bộ lọc bị "teleport" bởi `bbox=(0,0,0,0)`), cùng cấu hình trên
  `binh1_simloss` cho `empty_runs=14, mask_holds=4, mask_drops=2` — số liệu ở
  `data/live_2026-11-08_vos3_smoothing05_metrics.json` (có `git_rev` + lệnh chạy).

### Chất lượng phân đoạn (mIoU mask vs ground-truth)

Trước 08-11 repo **không có** con số nào về độ chính xác của mask (chỉ có IoU hộp bao). Đo trên
fixture có **GT mask giải tích** (`src/synthetic_video.py`), laptop CPU, `image_size=320`:

| Kịch bản | bbox IoU (trong che) | **mask mIoU** | mất dấu | mIoU sau khi ra khỏi vật cản |
|---|---|---|---|---|
| trước khi bị che (khung 1–11) | 0,97 | **0,96** | 0/11 | — |
| che 50 % (khung 12–17) | 0,53 | **0,89** | 0/6 | 0,96 |
| che 100 % (khung 12–17) | 0,00 | **None** (GT rỗng) | 6/6 | 0,96 |

> Đọc đúng: mask chỉ được tính trên phần **nhìn thấy**, nên khi bị che một nửa `bbox IoU` tụt còn
> 0,53 trong khi `mIoU` vẫn 0,89 — phải báo **cả hai + tỷ lệ mất dấu**, đừng chọn số đẹp.
> **Hàng 2 đo trên GT chỉ-phần-nhìn-thấy, không so trực tiếp với hàng 1 (GT đầy đủ).**
> Số liệu: `data/occlusion_metrics_320_metrics.json`; lệnh: `./run occl`.
>
> ⚠️ **Đây là CẬN TRÊN, không phải độ chính xác phân đoạn thực tế**: GT mask chính là các pixel màu
> của ô vuông trên **ảnh tổng hợp**, SAM 2 lại được khởi tạo bằng **đúng ô bao GT**, và một bộ
> ngưỡng màu đơn giản cũng đạt 1,0 trên fixture này. Con số chứng minh **mask lan truyền không bị
> trôi/hỏng**, không dùng để so với mIoU trên DAVIS hay video thật.

## 3. Colab GPU — video minh hoạ tốc độ thật (ADR-0002)
Máy laptop CPU không đủ để demo FPS cao; theo **ADR-0002** phần "video minh hoạ 15–25 FPS"
chạy offline trên **Colab GPU** bằng chính lệnh headless trên:

**Chạy lại khi nào?** Số liệu/video GPU là **sản phẩm tĩnh** — tạo 1 lần, dùng mãi.
Chỉ chạy lại Colab khi **code đổi** (`src/*.py` ảnh hưởng tracking/HUD/metrics) hoặc **đổi tham số**
(video, bbox, image_size). Mỗi lần chạy, `scripts/colab_run_all.py` ghi `data/gpu_run_info.json`
chứa `git_rev` + tham số → so với `git log -1` là biết số liệu còn đúng hay đã cũ.

**Mở notebook trực tiếp (1 click):**
https://colab.research.google.com/github/BinhNguyen1912/DoAn-NAB/blob/main/notebooks/colab_gpu_evaluation.ipynb

**Notebook có sẵn:** `notebooks/colab_gpu_evaluation.ipynb` — mở trên Colab (Runtime → T4 GPU) rồi chạy
lần lượt; hướng dẫn chi tiết + thời gian từng bước: `docs/colab-gpu.md`.

1. Đẩy repo (kèm `samurai/` clone + checkpoint) lên Drive/clone trực tiếp trong notebook.
2. Trên Colab: `!pip install -r requirements.txt && pip install -e samurai/sam2 loguru scipy`
   (torch CUDA đã có sẵn; `loguru`/`scipy` là phụ thuộc riêng của SAMURAI).
3. Chạy `!python tools/run_live.py --source data/video.mp4 --bbox "..." --device cuda \
   --record data/colab_gpu.mp4 --metrics-csv data/colab_metrics.csv --metrics-summary data/colab_summary.json`
4. Số liệu trong `summary.json` **là số đo GPU thật** — dùng cho mục "Đánh giá hiệu năng"
   của báo cáo, đặt cạnh số liệu CPU laptop để đối chiếu trung thực.
5. Tải `data/colab_results.zip` về, giải nén vào `data/` rồi commit các file số liệu
   (`.gitignore` đã mở ngoại lệ cho `data/*_summary.json`, `data/*_metrics.csv`, `data/*_run_info.json`)
   → hội đồng mở repo ra đối chiếu được số trong báo cáo. Kiểm `git_rev` trong
   `data/gpu_run_info.json` phải bằng `git log -1`.

### 3b. Demo LIVE (web) trên GPU — `CAMERA_AI_DEVICE=cuda`
Đường live (worker bám trực tiếp + `/api/live/*` + giao diện) **trước 10-11 bị ghim CPU**:
`tools/live_worker.py` gọi `TrackerEngine.build_default(image_size=…)` mà không truyền `device` ⇒
máy có GPU vẫn chạy model trên CPU (~155 ms/frame @ `image_size 256`). Nay có 3 cách chọn thiết bị:

| Đường chạy | Cách bật GPU |
|---|---|
| CLI demo (đã có từ trước) | `./run video data/binh1.mp4 --device cuda` · `./run fast --device cuda` |
| Worker live (web) | `./run web` (build frontend) rồi `CAMERA_AI_DEVICE=cuda ./run api` — API đọc biến
  lúc khởi động → chuyển xuống worker. **`./run web` KHÔNG khởi động API** nên đặt biến ở đó là vô ích |
| Job tải video lên (web) | cùng biến `CAMERA_AI_DEVICE=cuda` — job `tools/run_live.py` cũng nhận `--device` |
| Gọi thẳng worker | `python tools/live_worker.py --source data/binh1.mp4 --out-dir /tmp/live --device cuda` |

Dùng **inline** (`CAMERA_AI_DEVICE=cuda ./run api`) chứ đừng `export` trong `~/.bashrc`: API đọc biến
này **lúc import** (`app = create_app()`), nên một `export ...=gpu` kẹt trong shell sẽ làm server (và
cả `./run e2e`) không khởi động được.

Khi **không** đặt biến, API truyền `--device cpu` xuống worker/job — trùng đúng mặc định `device: cpu`
của `configs/default.yaml`, nên hành vi và số đo cũ **không đổi**.

Quy tắc trung thực (đã khoá bằng test — `tests/test_device.py`, `tests/test_worker_device.py`):

- Xin `cuda` mà máy **không** có GPU ⇒ lỗi ngay **trước** khi nạp checkpoint, `status.json` ghi
  `state=error` kèm hướng dẫn (Colab → Runtime → T4 GPU). **Không** âm thầm rơi về CPU — chạy CPU mà
  tưởng GPU sẽ khiến mọi số FPS trong báo cáo bị gán sai thiết bị.
- Tên thiết bị lạ (`gpu`, `cuda:1`) bị từ chối ở cửa vào (không lọt xuống CLI).
- Khi báo cáo: ghi rõ **thiết bị + `image_size` + `vos_every`** của từng con số. Số CPU đo trên
  laptop này (mask ~8,6 lần/giây @ `vos_every 3`, HUD 30 FPS) **không** được trích như số GPU và
  ngược lại.
- Thiết bị **hiện ngay trên giao diện** (`Thiết bị chạy model: cuda (GPU) — FPS/độ trễ chỉ đúng cho
  thiết bị này`) và có trong `/api/live/status` + `status.json` (`device: "cpu" | "cuda"`), kể cả
  lúc đang nạp model ⇒ không phải đọc `worker.log` để biết phiên chạy CPU hay GPU (ticket 21).
  Chế độ `raw` (không chạy model) trả `device: ""` = **chưa biết**, giao diện ẩn dòng đó — chuỗi
  rỗng nghĩa là "chưa biết", KHÔNG phải "cpu".
- **Cấu hình yêu cầu ≠ cấu hình hiệu lực (15-11):** `status.json` + `/api/live/status` có
  `cau_hinh` (`image_size_hieu_luc` đọc từ predictor) và `cau_hinh_lech` = danh sách khoá model chạy
  KHÁC tham số đã yêu cầu; HUD in cảnh báo đỏ (`role="alert"`) khi lệch, vì mọi số FPS/độ trễ/tuổi
  mask khi đó gắn với một cấu hình khác. Ba trạng thái KHÔNG gộp được: `null` = **chưa biết** (worker
  bản cũ), `[]` = không khoá nào lệch — **nhưng `[]` + `image_size_hieu_luc == null` = chưa kiểm
  được** (HUD in hint, không in "đã khớp"), có phần tử = lệch thật.

## 4. Đóng góp của sinh viên vs thành phần có sẵn

Bảng chi tiết phần nào tự viết, phần nào dùng có sẵn (SAM 2/SAMURAI theo ADR-0001) và bằng chứng
(commit/file/số liệu): **`docs/team-contribution.md`** — dùng khi bảo vệ.

## 5. Cấu trúc repo

```
src/            mã nguồn chính (video_source, tracker_engine, prompt_selector,
                visualizer, metrics_logger, live_pipeline, config,
                reid + appearance = tái nhận diện người/vật)
tools/          CLI chạy (run_live.py), benchmark, demo scripts
configs/        default.yaml + config SAMURAI
tests/          pytest (fixture synthetic, không commit dữ liệu nặng)
docs/           đề cương, ADR, log công việc theo ngày (docs/task/)
data/           video demo + bbox frame 0 (KHÔNG commit file nặng)
```

## 6. Kiểm tra chất lượng (guardrail)

```bash
python -m pytest -m "not slow"     # làn nhanh ~10s (UI/logic/config) — bỏ test cần checkpoint
ruff check .                       # lint: import/biến thừa, tên chưa định nghĩa (config: ruff.toml)
python -m pytest                   # full suite ~2 phút (cần checkpoint SAM 2)
```

CI (`.github/workflows/checks.yml`) chạy `ruff` + làn nhanh trên mọi push/PR vào `main`.
`pytest.ini` đặt `--timeout=120` để test treo không treo cả phiên.
Chuẩn code chi tiết: `CODING_STANDARDS.md`. Quy ước làm việc: `AGENTS.md`.

### Sự cố thường gặp khi chạy GUI

| Hiện tượng | Cách xử lý |
|---|---|
| `qt.qpa.plugin: Could not load the Qt platform plugin "xcb"` rồi `Aborted` | Thiếu thư viện Qt (WSL/Linux): `sudo apt-get install -y libice6 libsm6` |
| 5 dòng `QFontDatabase: Cannot find font directory …cv2/qt/fonts` mỗi lần mở cửa sổ | Bản OpenCV Qt không kèm font — tạo thư mục + copy 1 TTF: xem lệnh dưới |
| `Không mở được camera index 0` | Windows: Settings → Privacy → Camera (bật); đóng Teams/Zoom; thử `--source 1`. WSL không thấy webcam → dùng RTSP/HTTP từ điện thoại |
| HUD hiện ô `?` thay vì dấu tiếng Việt | `export CAMAI_FONT_PATH=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf` (Linux) hoặc `C:\\Windows\\Fonts\\segoeui.ttf` (Windows) |
| `UserWarning: cannot import name '_C' from 'sam2'` | Bình thường — SAM 2 không build extension C, chỉ mất post-processing `fill_holes` (không ảnh hưởng kết quả demo) |
| **Chọn ô vào vùng nền mà hệ thống vẫn bám** | Bản chất *promptable segmentation*: SAM 2 luôn trả mask cho bất kỳ ô nào được vẽ (đo thật: ô nền nhỏ → mask 1.2% khung, score 17.8; đối tượng thật → 1.6%, score 22.6). Dấu hiệu để nhận biết: **dòng thứ 3 HUD `Điểm tin cậy:`** thấp hơn hẳn, mask/đường quỹ đạo không khớp vật thể, hoặc console in `[WARN] mask phủ …% khung` khi ô quá lớn. Cách xử lý: bấm **r** chọn lại |

```bash
# Dứt cảnh báo QFontDatabase (Linux/WSL) — copy 1 TTF vào thư mục font OpenCV tự tìm
FONTDIR="$(python -c 'import cv2, os; print(os.path.join(os.path.dirname(cv2.__file__), "qt", "fonts"))')"
mkdir -p "$FONTDIR" && cp /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf "$FONTDIR/"
```

## 7. Đánh giá hiệu năng (đang có)

| Môi trường | Cấu hình | mean ms/frame | FPS hiệu dụng | Nguồn số liệu |
|---|---|---|---|---|
| Laptop CPU (i5, không GPU rời) | 720p, image_size 1024 | 5 047 | **0,20** | `data/gui_summary.json` |
| Laptop CPU + tối ưu, **re-ID bật** ⭐ (webcam thật, 145 frame) | 720p, image_size **320**, `--smooth --reid` | **311** (chỉ frame có suy luận; 35 frame đóng băng không tính) | **3,22** | `data/smooth_summary.json` |
| **Colab GPU Tesla T4** *(đo commit cũ, video thật)* | 720p, image_size 1024 | 380 (bỏ frame warmup: **337**) | **2,63** (steady **2,97**) | `data/gpu_summary.json` (bản cũ) |
| **Colab GPU Tesla T4 + tối ưu** ⭐ *(mới nhất)* | 720p, **video tổng hợp**, image_size 512, `--reanchor-every 10` | thô **100,8** → bỏ 5 frame warmup **49,6** | thô **9,92** → **20,15** | `data/gpu_summary.json` + `data/gpu_metrics.csv` (git `8d64d59`) |

> ⚠️ **Cách đọc bảng này (rất quan trọng khi báo cáo):** cột `mean` **bị kéo lên bởi frame 0** vì Colab
> phải warmup CUDA — đo được **2 954 ms ở frame 0**, các frame sau chỉ **42–62 ms**. Vì vậy phải nói
> **cả hai số**: "mean thô 100,8 ms (9,92 FPS) do warmup; **tốc độ ổn định 49,6 ms/frame ≈ 20,15 FPS**".
> Số liệu tái tạo được: chạy `scripts/colab_run_all.py` trên T4, so `git_rev` trong
> `data/gpu_run_info.json` với `git log -1`.
>
> Lần chạy đầy đủ trên webcam **159 frame** (18-10-2026, image_size 384) đo **445 ms ≈ 2,25 FPS** —
> con số dùng khi demo. Dòng `re-ID bật` ở trên là lần chạy **22-10-2026, 145 frame** có
> **36 frame mất dấu → 1 lần nhận lại** (`reid_score 0,598`) — đây là lần chạy **stress**
> (25% mất dấu) dùng để chứng minh cơ chế, không phải số đại diện cho chất lượng bám.
> ⚠️ Frame đóng băng (mất dấu, **không gọi model**) có `latency_ms = 0` và được **loại khỏi
> thống kê latency/FPS** (`frozen_frames` trong summary) — nếu tính cả, mean tụt còn 236 ms
> và FPS báo sai thành 4,24.

→ GPU (T4) nhanh hơn CPU laptop **~13×** ở cùng độ phân giải (1024), và **~9×** khi so cấu hình tối ưu
hai bên (49,6 ms vs 445 ms). Lưu ý trung thực: T4 là kiến trúc **Turing (SM 7.5)** nên **không bật được
FlashAttention** (SAM 2 cảnh báo `Flash Attention is disabled as it requires a GPU with Ampere (8.0)`)
→ số FPS trên T4 là **cận dưới**; GPU Ampere/Ada (A100, RTX 30/40) sẽ nhanh hơn nữa.

Chi tiết từng phiên chạy: `docs/task/`; số liệu mẫu:
`[metrics] mean=3441 ms | p95=4123 ms | FPS hiệu dụng ≈ 0.29 | mất dấu 0/5`.

### Chọn `--image-size` nào? (đo trên laptop này, cùng một nguồn 720p)

Nhịp cập nhật **khung đỏ + mặt nạ** = 1000 / ms mỗi lần suy luận (video vẫn mượt 19 FPS nhờ `--smooth`).

| `--image-size` | ms/lần | Khung đỏ cập nhật | Chất lượng biên | Dùng khi |
|---|---|---|---|---|
| 1024 (mặc định) | 3 700–5 000 | 0,2–0,27 lần/s | tốt nhất | xuất ảnh cho báo cáo (headless, không cần realtime) |
| **512** | **572** | **1,75 lần/s** | tốt | khi đứng yên, cần biên nét |
| **384** | **316** | **3,2 lần/s** | khá | demo hiện tại (cân bằng) |
| **320** | **236** | **4,2 lần/s** | trung bình | ⭐ demo CPU: khung đỏ phản hồi tốt hơn |
| **256** | **161** | **6,2 lần/s** | giảm rõ (IoU 0,79 khi có che) | cần khung đỏ nhanh nhất trên CPU |
| GPU T4 (512 + reanchor) | 65 | 15,4 lần/s | tốt | video minh hoạ + số liệu GPU |

**Ngưỡng "đủ" theo cảm nhận:**
- Khung đỏ **< 2 lần/s** → giật, khó theo dõi
- **5–10 lần/s** → dùng được (mắt thấy cập nhật đều)
- **≥ 10 lần/s** → mượt (chỉ đạt trên GPU với cấu hình này)
- Video hiển thị **≥ 15 FPS** → mượt (chế độ `--smooth` đang cho ~19 FPS)

### Chế độ MƯỢT cho demo webcam (`--smooth`) — đo thật

Vấn đề: nếu đọc → suy luận → hiển thị tuần tự thì cửa sổ chỉ cập nhật bằng tốc độ model
(0.3–2 FPS) → "di chuyển mãi mới nhích". Chế độ `--smooth` **tách 3 luồng**:

1. **capture** — luôn giữ frame mới nhất từ webcam (không xếp hàng frame cũ);
2. **inference** — lấy frame mới nhất đem `engine.start/process`, xong thì ghi kết quả + mốc thời gian;
3. **display** (main thread — OpenCV chỉ cho 1 luồng dùng GUI) — vẽ frame mới nhất ở ~30 FPS kèm
   overlay của lần suy luận gần nhất, HUD ghi rõ **`Overlay: N ms trước`**.

**Đo trên webcam thật (image_size 384, 8,3 giây):**

| Chỉ số | Kết quả |
|---|---|
| Frame **hiển thị** | 159 frame → **19,0 FPS** (video mượt) |
| Lần **suy luận** | 16 lần → **1,92 FPS** |
| Tuổi overlay trung bình | **~522 ms** (mask cập nhật 2 lần/giây) |

→ Video mượt như camera thường; mask/ô bao/quỹ đạo cập nhật 2 lần/giây và **tuổi overlay luôn
hiện trên HUD** (trung thực theo ADR-0002 — không giả vờ 19 FPS là tốc độ model).

**Cách chạy ngắn nhất** (tránh lỗi copy-paste làm vỡ dòng lệnh):
```bash
bash scripts/demo_webcam.sh          # demo mượt + xuất mp4/CSV/JSON vào data/
bash scripts/demo_webcam.sh --max-frames 5    # chạy thử 5 frame
```

Hoặc gõ đầy đủ (một dòng, đừng để xuống hàng giữa tham số):
```bash
python tools/run_live.py --source 0 --display --smooth --image-size 320
```

Muốn **ẩn đường quỹ đạo** (màu tím) cho gọn mắt: thêm `--hide-trajectory`
(hoặc `show_trajectory: false` trong `configs/default.yaml`).
Ghi video minh chứng (ghi đúng luồng hiển thị 19 FPS):
```bash
python tools/run_live.py --source 0 --display --smooth --image-size 384 --record data/webcam_smooth.mp4 --metrics-csv data/smooth_metrics.csv --metrics-summary data/smooth_summary.json
```

### Tái nhận diện (re-ID) — **TẮT mặc định từ 23-11**, bật lại bằng `--reid` (ADR-0003)

> ⚠️ **Đính chính 24-11.** Phần dưới mô tả cơ chế re-ID **khi được bật**. Từ 23-11 `./run demoip`
> **KHÔNG** bật re-ID, vì đo trên GT người tô: re-ID **mIoU 0,4236** vs lan truyền liên tục **0,7794**
> (`data/miou_binh1_*_2026-11-23_metrics.json`) và re-ID **bịa mask 5/5** frame vật đã cất
> (33 199–52 056 px). Mặc định hiện tại là **lan truyền liên tục** của SAM 2.

### Cơ chế khi BẬT `--reid`: mất dấu thì ĐÓNG BĂNG, quay lại thì tìm lại (ADR-0003)

Demo 2 người (bạn = A, bạn của bạn = B): chọn mặt A → A rời khung → hệ thống **báo MẤT DẤU và dừng**
(không bám sang B) → A quay lại → **tự bám lại đúng A** nhờ so khớp khuôn mặt (YuNet + SFace).
**Bật bằng `--reid`** (không bật sẵn; xem đính chính ở trên). Các lệnh `demo5` / `view` / `video` / `fast`
vẫn truyền `--reid` — đó là lý do `./run demoip` phải ghi rõ `--no-reid` để không bị đè.
Chỉ cần chạy:

```bash
./run demo
```

Chỉnh tham số (hiếm khi cần):

```bash
python tools/run_live.py --source 0 --display --smooth --reid \
  --reid-threshold 0.45 --lost-after-frames 3
```

HUD hiện `DANG TIM LAI A... (khop 0.xx)` khi đang tìm; CSV metrics có thêm cột
`state` / `reid_score` / `reacquired` để đo khả năng tái nhận diện.

**Giới hạn (trung thực):** không nhận lại được khi **không thấy khuôn mặt** (quay lưng, che kín,
quá xa/mờ) — hệ thống ở trạng thái "đang tìm lại", không đoán bừa; ngưỡng cosine phụ thuộc
camera/ánh sáng nên **phải hiệu chỉnh trên video thật** (số đo + lý do: `docs/adr/0003`).
Mặt nhỏ hơn `reid_min_face_px` (40 px) bị bỏ qua → demo nên đứng gần camera.

### Tái nhận diện VẬT THỂ — không cần khuôn mặt (ticket 10)

Với **vật** (chai, remote, hộp…): vẫn dùng đúng máy trạng thái đó, nhưng "dấu vân tay" là
**89 con số tính từ vùng mask** (covariance 5×5 trên `[x, y, B, G, R]` + histogram HSV 8×8) —
**không cần model học sẵn, không train**. Khi mất dấu, hệ thống lọc ứng viên rẻ bằng NCC
(`cv2.matchTemplate` trên frame thu nhỏ 4×) rồi mới chấm điểm đặc trưng cho top-K.

```bash
# demo webcam, chọn vật bằng chuột (mượt nhất)
./run fast --reid-cue object

# cân bằng tốc độ/chất lượng
IMG_SIZE=320 ./run demo --reid-cue object

# headless 1 lệnh: ghi HUD + CSV + JSON (không cần màn hình)
./run reid data/binh1.mp4 300,275,150,410 --max-frames 130   # ô CHAI của binh1 (ô cũ 104,308,209,287 phủ khuôn mặt — xem docs/demo-clip-va-o-chon.md)
```

| Cờ | Ý nghĩa |
|---|---|
| `--reid-cue face\|object\|both` | cue dùng khi mất dấu (mặc định `face` = hành vi cũ) |
| `--reid-obj-threshold 0.6` | cosine đặc trưng vật thể tối thiểu (phải hiệu chỉnh trên clip thật) |
| `--reid-obj-ncc-min 0.0` | **cổng PHỤ** (khớp mẫu ảnh), mặc định **TẮT** — cổng chính là cosine. Đo trên video thật có nhãn: ca **sai** ncc **0,39–0,69**, ca **đúng** **0,78–0,92**, NHƯNG có lần mất dấu dài ncc chỉ **0,55** → bật 0,70 sẽ chặn nhầm; chỉ bật (0,5–0,6) sau khi hiệu chuẩn clip thật |
| `--lost-score-threshold 0.0` | score ≤ ngưỡng này → coi như **không thấy vật** (kể cả khi mask không rỗng) |
| `--reid-confirm 2` | ứng viên phải khớp **cùng một chỗ** bao nhiêu frame liên tiếp mới nhận lại |
| `--reid-verify 2` | sau khi nhận lại, kiểm chứng bao nhiêu frame (không giống vật → bỏ, về LOST) |

**Vì sao "vật ra khỏi khung rồi vào lại" trước đây không bám lại được** (sửa 27-10, ticket 13):
SAM 2 hay **"tưởng tượng" ra mask** khi vật đã rời khung (đo: mask 782 px nhưng `object_score` = **-4,98**),
nên nếu chỉ coi là mất dấu lúc *mask rỗng* thì hệ thống **bám nhầm vào nền** rồi **kẹt vĩnh viễn**
(không bao giờ về LOST để tìm lại). Nay: mất dấu theo **`score`**, ứng viên phải **khớp 2 frame
liên tiếp**, và sau khi bám lại còn **kiểm chứng 2 frame** — sai thì `engine.reset()` + về LOST.
Đo lại trên fixture (vật bị xoá f10–17): f12 loại ứng viên nền 0,50 → f18 khớp 0,93 → **f19 bám lại
đúng vật (0,94)**, không còn kẹt.

**Ghi frame GỐC để phân tích (không HUD, không model):**
```bash
./run raw 10        # ghi 10 giây → data/raw_<moc-gio>.mp4
```
Dùng khi cần đo đạc bằng code trên cảnh thật (không bị HUD che), hoặc gửi cho người sửa thuật toán.
Lưu ý: webcam qua WSL đọc chỉ ~14 FPS (66,9 ms/frame) → trần "mượt" của phần hiển thị là ~14 FPS.

**Số đo (máy i7-1195G7, webcam thật, 213 frame):** mất dấu **81% → 12%**, số lần nhận lại **0 → 6**
(cos 0,671–0,955). Chi phí: thêm **~3 ms/frame** khi bám; lúc tìm lại **~24 ms/frame**
(trước đó quét lưới 379 ô = 845 ms). CSV có thêm cột **`ncc`** (ghi cả frame bị loại) để hiệu chuẩn.

**Giới hạn (quan trọng, nên nói trước với hội đồng):**

- **Hai vật giống y hệt nhau** và **vật đặc một màu (chai đen)** → mọi cue ngoại hình cho cosine ≈ 1,0
  (đo: hai vật đen khác nhau vẫn 1,000). Ca đó **chỉ cue thời gian** (Kalman/motion memory của SAMURAI)
  giải được. Cổng NCC là **cổng PHỤ, mặc định TẮT** (0.0) vì đo thật cho thấy ca ĐÚNG có lúc chỉ
  đạt ncc 0,55 — bật 0,70 sẽ **chặn cả ca đúng**. Chống bám nhầm dựa vào cosine 0,60 + vùng tìm
  nở dần + xác nhận 2 frame; bật NCC (0,5–0,6) chỉ sau khi hiệu chuẩn trên clip thật.
- Ngưỡng 0,6 là **số khởi điểm**, chưa hiệu chỉnh trên clip vật thật (ticket 11 còn 1 criteria).
- Chi tiết + số đo đầy đủ: `docs/research/06` và `docs/task/27-10-2026-*`.

### Vật rời khung thì bbox "co rác" của mép — EMA kích thước (04-11)

Lỗi thật (`demoip_1104-212328.mp4`, 62 frame): vật (người) chui xuống rồi ra khỏi khung ở f31,
về lại f38 — **không bao giờ tự nhận lại**, phải bấm `r`. Phỏng lại bằng chính video đó:

| Thử | Kết quả |
|---|---|
| bbox CUỐI trước khi mất (f30) | **71×10 px** chạm mép khung — trong khi vật thật ~220×204 |
| bán kính vùng tìm theo size đó | **53–248 px** (chỉ vượt 300 px sau 12 frame) |
| ô đúng trong video, cách chỗ mất | **~300 px** ⇒ luôn RA NGOÀI vùng tìm |

Ba sửa trong `src/reid.py` (mặc định BẬT, không đổi key config):
1. `_size_ema` — kích thước vật trung bình trượt (α=0,2, đo: giữ 250×233 đúng, không bị bbox rác kéo đi).
2. bbox **chạm mép khung không được cập nhật EMA** (chạm mép = dấu hiệu "SAM 2 co mask rác").
3. `_filter_by_radius` + `_match_object` dùng EMA thay `_last_obj_size` (dựng lưới kích thước cũng dùng EMA).

Verify headless trên chính video đó (60 frame): mất dấu **0/60**, không còn "bám nhầm rồi đổi vật" gây tự reset;
4 test trong `tests/test_reid.py` khoá hành vi EMA.

### Hiệu chỉnh ngưỡng nhận lại trên clip có nhãn (retro 01-11)

Thay vì chỉnh tay bằng cảm nhận (đã đổi **6 lần trong 3 ngày**), đo trên CSV đã ghi —
**không chạy lại model**:

```bash
./run calibrate data/fast_1029-212632_metrics.csv --list          # 1) xem 17 lần nhận lại
./run calibrate data/fast_1029-212632_metrics.csv \
    --good 99,150,165 --bad 271,321 --json data/calib.json         # 2) quét lưới ngưỡng
```

Công cụ báo **cận tách được** (`ca sai cao nhất` / `ca đúng thấp nhất` → điểm giữa) cho từng
cue và bảng lưới `cosine × ncc`. Ba điểm cần biết:

- Phép quyết định dùng đúng `src.reid.accept_candidate` nên hiệu chỉnh đúng cổng hệ thống dùng.
- **Thiếu ca SAI có nhãn → không đề xuất ngưỡng** (cận trên chưa xác định) — tránh tự tin vô căn cứ.
- Chỉ hiệu chỉnh được **cổng nhận lại**, không biết frames chưa từng được chấm ứng viên.

Minh họa trên `fast_1029-212632` (người dùng đã xác nhận 17/17 đúng): ca đúng có `ncc` thấp
nhất **0,415**, và **6/17** ca có `ncc < 0,70` → cổng NCC 0,70 sẽ **chặn 6 ca đúng**.
Đây là số học, không phải cảm nhận.

### Thí nghiệm che khuất một phần (bằng chứng cho tên đề tài)

```bash
./run occl 30          # → data/charts/occlusion_iou_320.png (hoặc python scripts/experiment_occlusion.py)
```
Đo IoU theo từng khung khi đối tượng bị che **50%** và **100%** (khung 12–17), rồi hiện lại:
-che 50%: IoU 0,97 → **0,53** (không mất dấu) → **0,967 ngay khung đầu sau che**
-che 100%: IoU 0,98 → 0,00 (mất dấu 6/6) → **0,984 ngay khung đầu sau che**, mất dấu 0/12
Chi tiết: `docs/giai-thich-do-an.md` mục 13.

### Thí nghiệm đổi ánh sáng (yêu cầu 11 của GVHD)

```bash
./run light 12         # → data/charts/lighting_iou_320.png + data/lighting_iou_320_summary.json
```

Làm tối khung hình theo hệ số `gain` (1,0 = gốc → 0,1 = gần như tối) rồi đo **IoU** với đáp án,
`image_size 320`, 12 khung, engine SAMURAI thật (02-11-2026):

| gain | 1,00 | 0,60 | 0,35 | 0,20 | 0,10 |
|---|---|---|---|---|---|
| IoU trung bình | **0,974** | 0,974 | 0,969 | 0,964 | **0,942** |
| IoU thấp nhất | 0,952 | 0,967 | 0,952 | 0,937 | 0,921 |
| khung mất dấu | 0/12 | 0/12 | 0/12 | 0/12 | 0/12 |

→ Tối 90% ánh sáng chỉ mất **0,032 IoU**, không mất dấu: bộ nhớ + lan truyền của SAMURAI dựa vào
đặc trưng nên khá bền với sáng yếu. **Trung thực:** fixture là ô vuông cam trên nền xám (tương phản cao)
— cảnh thật còn nhiễu màu/đổi sáng cục bộ, phải quay clip thật mới kết luận được.

### Mức sử dụng CPU / RAM / GPU (yêu cầu 10 của GVHD)

`src/resource_usage.py` (02-11) lấy mẫu mỗi frame; `MetricsLogger(sampler=...)` ghi vào
`summary.json` mục `resources` — **không thêm dependency** (đọc `/proc`, thiếu thì trả `null`):

| Chạy trên | CPU | RAM | GPU |
|---|---|---|---|
| i7-1195G7, `binh1.mp4` 6 frame, `image_size 320` | **342 % của 1 lõi ≈ 43 % máy 8 lõi** (đỉnh 390 %) | **620,7 MB** TB / **632,3 MB** đỉnh | không có → `"gpu": null` |

Nguồn: `data/res_1102_summary.json`. Đọc lại bảng mọi lần chạy: `./run summary`.
**Giới hạn đã biết:** `%` tính theo **1 lõi** như `psutil`/`top` (nên 342 % là bình thường, không phải lỗi);
PyTorch **không có API đọc % nhân GPU** → trên máy có GPU, trường `gpu_util_percent` vẫn `null`.

### Biểu đồ cho báo cáo (từ CSV của MetricsLogger)

```bash
python scripts/plot_metrics.py data/smooth_metrics.csv            # 3 hình: latency / quỹ đạo / mất dấu
python scripts/plot_metrics.py data/smooth_metrics.csv data/gpu_metrics.csv   # + hình so sánh CPU vs GPU
# → data/charts/*.png  + bảng tóm tắt (mean/p95/min/max ms, FPS hiệu dụng, tỷ lệ mất dấu)
```
`so_sanh_latency.png` dùng thang log để thấy rõ chênh lệch CPU (~500–5000 ms) vs GPU (~70–350 ms).
Frame 0 trên GPU gồm **warmup CUDA (~3 s)** nên làm lệch mean — dùng `--skip-warmup 1` để lấy số ổn định:
```bash
python scripts/plot_metrics.py data/gpu_metrics.csv --skip-warmup 1
```

### Tối ưu tốc độ trên CPU (đo thật trên laptop này, 18-10-2026)

Độ trễ **tăng dần** khi chạy lâu vì chi phí propagate của SAMURAI tỉ lệ với số frame lưu trong
`output_dict["non_cond_frame_outputs"]` (đo: 3.4 s khi lưu 1 frame → 8.3 s khi lưu 8 frame).

| Cấu hình | mean ms/frame | FPS hiệu dụng | Ghi chú |
|---|---|---|---|
| Mặc định (`image_size=1024`, memory đầy đủ) | 5346 (12 frame), tăng tới ~6.3 s | 0.19 | chậm dần rồi bão hoà |
| `--reanchor-every 3` | 3662 | 0.27 | nhanh ~1.5× (12 frame), ~2.2× ổn định |
| `--image-size 512` | 733 | 1.36 | nhanh ~5–7× |
| `--image-size 512 --reanchor-every 3` | 558 | 1.79 | ⭐ cấu hình demo khuyến nghị |
| `--image-size 384` (+ reanchor 3) | 435 | **2.30** | mượt hơn nữa, chất lượng giảm nhẹ |
| `--image-size 256` (+ reanchor 3) | 239 | 4.19 | nhanh nhất, chất lượng giảm rõ (IoU 0.79) |
| Giảm camera 320×240 | −10% | | SAM 2 tự resize đầu vào → gần như không lợi |
| 8 thread thay 4 | −8% | | model-bound |
| Cắt bớt `non_cond_frame_outputs` | ❌ `KeyError` | | SAM 2 tham chiếu frame cũ → không khả thi |

Xác nhận trên **webcam thật** (5 frame): mặc định `3080 ms` (0.32 FPS) → `--image-size 512
--reanchor-every 3` = **`569 ms` (1.76 FPS)**, tức **nhanh 5,4×**.

Lệnh demo khuyến nghị cho webcam realtime:
```bash
python tools/run_live.py --source 0 --display --image-size 512 --reanchor-every 3
```

⚖️ **Đánh đổi của `--image-size`:** ảnh bị downsample mạnh hơn nên **đối tượng nhỏ** kém chính xác;
384/256 còn làm IoU giảm rõ (fixture có che khuất: 384 → 0.861; 256 → 0.791). Với ảnh thật cần đo lại.

⚠️ **`--reanchor-every` không ổn định khi có che khuất:** reset state đúng lúc đối tượng bị che sẽ
"chọn lại" vào nền → bám sai (đo được IoU 0.509 ở image_size 512, che 3 frame). Khi demo có che khuất:
**bỏ** `--reanchor-every`, chỉ dùng `--image-size`.

🔧 **Bộ đệm camera:** driver V4L2 mặc định giữ **4 frame**; sau mỗi lần suy luận 0.5–3 s, hàng đợi toàn
frame cũ nên người dùng thấy "di chuyển rồi lâu mới hiện". `CameraVideoSource` ép
`CAP_PROP_BUFFERSIZE = 1` → luôn đọc frame mới nhất (chỉ trễ đúng 1 frame).

**Đánh đổi của `--reanchor-every`** (reset state + chọn lại bbox hiện tại): đo trên fixture 20 frame
có che khuất 5 frame — baseline IoU sau che **0.981**, mất dấu 5/19; re-anchor 3: IoU **0.969**,
mất dấu **0/19**. Tức là nhanh hơn và trên fixture còn ít mất dấu hơn, nhưng **mất bộ nhớ dài hạn**
(che khuất dài hơn N frame sẽ kém hơn) → mặc định **tắt**, bật khi cần demo mượt.

Nút cổ chai thật là suy luận model trên CPU: thu nhận frame chỉ 32 ms, xử lý 3000–6000 ms.
Muốn 15–25 FPS thật → chạy headless trên **Colab GPU** (mục 3).

## 8. Kiến thức nền

- **SAMURAI**: https://github.com/yangchris11/samurai (motion-aware memory + Kalman)
- **SAM 2**: https://github.com/facebookresearch/sam2 (streaming memory propagation)
- ADR: `docs/adr/0001` (chọn backbone SAM 2.1 + tự tối ưu), `docs/adr/0002`
  (demo live CPU trung thực, job nặng qua Colab GPU), `docs/adr/0003` (tái nhận diện khuôn mặt),
  `docs/adr/0004` (mở rộng tái nhận diện sang vật thể + 3 cổng chống bám nhầm).