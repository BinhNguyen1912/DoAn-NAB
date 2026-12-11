# AGENTS.md — Hướng dẫn cho AI Agent làm việc trong repo này

> File này là **quy ước bắt buộc** cho mọi AI agent (và contributor) khi làm việc trong repo `DoAn-NAB`.
> Đọc kỹ trước khi thực hiện bất kỳ thay đổi nào.

---

## 1. Tổng quan dự án

- **Tên đề tài:** Xây dựng hệ thống Camera AI bám bắt đối tượng theo thời gian thực.
- **Nội dung cốt lõi:** Nhận diện, phân đoạn và bám bắt đối tượng trong video real-time dựa trên:
  - **Image Segmentation** (phân đoạn ảnh)
  - **Motion Memory** (bộ nhớ chuyển động)
  - **Temporal Propagation** (lan truyền theo thời gian)
- **Yêu cầu sản phẩm cuối kỳ:**
  1. Thu nhận & xử lý video trực tiếp (Camera USB/IP).
  2. Cho phép người dùng **lựa chọn đối tượng** cần bám bắt.
  3. Phân đoạn & theo dõi đối tượng dựa trên **Segmentation Mask**.
  4. Tích hợp **Motion Memory** + **Temporal Propagation** (chịu được che khuất/biến dạng).
  5. Hiển thị vị trí, vùng phân đoạn, **quỹ đạo di chuyển** theo thời gian thực.
  6. Đánh giá hiệu năng: **FPS, độ trễ, chất lượng phân đoạn, độ ổn định bám bắt**.
- **Định hướng kỹ thuật:** Tham khảo các mô hình VOS như **SAM 2**, **SAMURAI**, **XMem**; stack chính **Python + OpenCV**.
- Tài liệu đề tài gốc: `docs/DoAnCameraAI.docx`.

---

## 2. ⚠️ QUY TẮC BẮT BUỘC: Ghi log công việc hằng ngày

**Sau MỖI phiên làm việc có thay đổi code/tài liệu, agent PHẢI tạo file log** để sinh viên dùng viết báo cáo sau này.

### 2.1. Vị trí & đặt tên

- Thư mục: `docs/task/`
- Đặt tên file: `DD-MM-YYYY-ten-cong-viec.md`
  - Ví dụ: `16-10-2026-setup-repo-va-video-capture.md`
  - Tên công việc: tiếng Việt không dấu hoặc tiếng Anh, nối bằng gạch ngang, viết thường.
- Nếu trong ngày có nhiều việc riêng biệt → có thể tạo nhiều file, hoặc 1 file tổng hợp cho cả ngày (ưu tiên 1 file/ngày nếu các việc liên quan nhau).

### 2.2. Template bắt buộc

Mỗi file log PHẢI theo đúng cấu trúc trong **`docs/task/_template.md`** (đọc file đó rồi copy làm khuôn — 7 mục: Mục tiêu, Input, Công việc đã thực hiện, Output/Kết quả, Vấn đề & cách xử lý, Next steps, Tài liệu tham khảo).

### 2.3. Nguyên tắc ghi log

- Ghi **trung thực, đủ chi tiết** để sau này chép vào báo cáo (mục "Quá trình thực hiện").
- Luôn ghi rõ **Input → Xử lý → Output**.
- Có số liệu đo lường (FPS, latency, mIoU...) thì PHẢI ghi kèm.
- Không xóa/sửa log ngày cũ trừ khi được yêu cầu.

---

## 3. Cấu trúc thư mục repo

```
DOAN-NAB/
├── AGENTS.md              # File này — quy ước cho agent
├── CODING_STANDARDS.md    # Chuẩn code chi tiết (đọc khi review)
├── README.md              # Giới thiệu dự án + cài đặt từ clone mới
├── docs/
│   ├── DoAnCameraAI.docx  # Đề cương đề tài gốc
│   ├── adr/               # Quyết định kiến trúc (0001…0005)
│   ├── agents/            # Cấu hình skill (issue-tracker, triage-labels, domain)
│   ├── plan/              # 📁 Plan việc lớn: 3 ý kiến + tranh luận + quyết định + _template.md
│   ├── samurai-setup.md   # Cơ chế hydra/checkpoint upstream (navigation)
│   └── task/              # 📁 Log công việc theo ngày (BẮT BUỘC) + _template.md
├── src/                   # Source code chính của hệ thống
│   ├── api/               # Backend FastAPI theo ports & adapters (ADR-0005) → chạy VPS
│   │   ├── domain.py      # JobState/Job/JobStatus + quy tắc + lỗi miền (không I/O)
│   │   ├── ports.py       # Protocol: JobStore / PipelineRunner / VideoProbe
│   │   ├── service.py     # JobService — use case, chỉ phụ thuộc port
│   │   ├── adapters/      # FileSystemJobStore, SubprocessPipelineRunner, Cv2VideoProbe
│   │   ├── routes.py      # HTTP mỏng: parse → service → DTO
│   │   └── main.py        # create_app() = composition root
│   ├── worker/            # command (dựng lệnh) · artifacts (đọc kết quả) · process (subprocess)
│   └── *.py               # Pipeline lõi: tracker_engine, live_pipeline, reid, metrics_logger...
├── web/                   # Frontend React + Vite: api.ts · hooks/ · components/ · App.tsx
├── tools/                 # CLI chạy (run_live.py), benchmark, demo
├── tests/                 # pytest (fixture synthetic, không commit dữ liệu nặng)
├── configs/               # Cấu hình (default.yaml — checkpoint/nguồn/ghi/metrics)
├── data/                  # Dữ liệu test (video mẫu...) — KHÔNG commit file nặng
├── models/                # Model weights / link tải model
├── requirements.txt       # Dependencies Python
├── ruff.toml              # Rule lint đã ghim tại repo
├── pytest.ini             # Marker slow + --timeout=120
└── .github/workflows/     # CI: ruff + pytest làn nhanh
```

> Khi tạo module mới, đặt đúng thư mục theo cấu trúc trên; nếu cần thư mục mới, cập nhật lại mục này trong `AGENTS.md`.

---

## 4. Quy ước code

- **Ngôn ngữ:** Python 3.10+.
- Chuẩn chi tiết (ngôn ngữ comment, UI phải test headless được, quy tắc test): **`CODING_STANDARDS.md`** — đọc khi review và khi thêm module mới.
- Kiểm tra cơ học bằng `ruff` (`ruff.toml`) — import/biến thừa, tên chưa định nghĩa — không tự sửa tay khi `ruff check .` báo được.
- Không commit model weights/video nặng — `.gitignore` đã chặn.

---

## 5. Quy trình làm việc của agent trong mỗi phiên

1. Đọc yêu cầu từ người dùng + xem lại `docs/task/` gần nhất để nắm tiến độ. **Với việc liên quan
   hiệu năng / webcam / re-ID: đọc thêm AGENTS.md mục 6 trước khi sửa** (đó là các kết luận đã đo,
   tránh làm lại việc đã bị bác bỏ).
2. Thực hiện code/thay đổi. Việc lớn (> ~4 giờ, đổi kiến trúc/model/thuật toán) phải lập plan theo
   **mục 9.2** (3 ý kiến tranh luận) trước khi code.
3. **Review độc lập trước khi merge** theo **mục 9.1** (agent khác, không phải agent vừa code).
4. Chạy kiểm tra trước khi kết thúc bằng **lệnh tắt của repo** (`run` tự chọn đúng môi trường Python):
   - **Lint:** `./run lint` — CI chạy đúng lệnh `ruff check .`; phải xanh.
   - **Làn nhanh** (UI/logic/config — ~30s): `./run test` — CI chạy `pytest -m "not slow"`.
   - **Full suite** (cần checkpoint SAM 2): `./run testall` — chỉ khi đụng
     `tracker_engine`/model/CLI model hoặc trước commit cuối.
   - **Frontend:** `./run webtest` (vitest, hàm thuần) khi sửa `web/src/**`.
   - **E2E trình duyệt thật** (Chrome/Edge + Playwright, cần Windows): `./run e2e` — bắt buộc trước khi
     báo "xong" cho bất kỳ thay đổi nào ở UI/API (nó đã bắt được 3 bug thật ngày 08-11: canvas
     300×150, codec mp4v không phát được, và job báo `done` trước khi xuất H.264).
   - **Trước buổi demo:** `./run democheck` — 9 mục, **không nạp model**, ≤ 120 s (checkpoint, clip,
     `web/dist` cũ, API, cổng, tệp phiên cũ, nguồn đọc được, **frame có đổi**, `git_rev`).
     `--full --bbox x,y,w,h` = diễn tập thật (có nạp model, tự dựng API) và kiểm `frames` tăng +
     `mask_fps > 0`. "OK" ở mục nguồn chỉ nghĩa *"đọc được frame lúc kiểm"*, **không** phải "bám đúng" —
     và `--full` **bắt buộc** `--bbox` vì hộp mặc định hay rơi vào nền (AGENTS §6, ca Colab 13-11).
5. **Tạo/cập nhật file log trong `docs/task/` theo mục 2** (template: `docs/task/_template.md`) — bước BẮT BUỘC cuối mỗi phiên. Log phải ghi cả **kết quả review độc lập** (mục 9.1) và **quyết định plan** (mục 9.2).
6. Tóm tắt lại cho người dùng: đã làm gì, file nào thay đổi, bước tiếp theo.

---

## 6. Kinh nghiệm đã đo — đọc trước khi sửa (để không mò lại từ đầu)

Mỗi dòng là một kết luận **đã đo trên máy này**. Đọc mục này trước khi (a) đề xuất tối ưu/đổi
model, (b) sửa `src/reid.py`, (c) hứa một con số FPS trong báo cáo.

---

### 6.0. QUY TẮC ƯU TIÊN: **VẬT TRƯỚC, MẶT SAU** (08-12) — áp cho MỌI AI và MỌI đường chạy

**Đề tài là "bám bắt ĐỐI TƯỢNG NGƯỜI DÙNG CHỌN", không phải "bám khuôn mặt".** Người dùng vẽ ô
quanh cái chai / remote / cái bút / cái hộp ⇒ **mục tiêu là VẬT ĐÓ**. Khuôn mặt trong khung là
**nhiễu**, không phải mục tiêu.

#### Quy tắc bắt buộc khi viết/sửa code

1. **`reid_cue` mặc định phải là `object`**, không phải `face`. ⚠️ **Chưa đổi trên `main`** (08-12: `origin/main` vẫn là `face`).
   Khi đổi phải làm **cùng lúc ở 3 chỗ** (thiếu một chỗ là cờ chết): `src/config.py`
   (`DEFAULTS["reid_cue"]`) · `configs/default.yaml` (`reid_cue:`) · `tools/run_live.py` (`--reid-cue`
   lấy từ config khi người dùng không truyền). **Và phải đo trước khi đổi** — AGENTS §6 ghi bảng 2×2
   ngày 23-11 trên clip **CÓ GT** cho re-ID **thua** (`binh1` 0,4236 vs 0,7794) ⇒ đổi mặc định là
   thay đổi hành vi, không phải sửa lỗi. Cue `face` chỉ đúng khi mục tiêu THẬT SỰ là khuôn mặt;
   khi đó phải truyền tường minh `--reid-cue face` và ghi lý do vào log.
2. **Mọi cơ chế "nhận lại sau khi mất dấu" phải lưu mẫu của CHÍNH VẬT** (mask/crop của vùng người
   dùng chọn), không lưu mẫu khuôn mặt làm đại diện cho vật.
3. **Cổng MẶT (`--cong-mat`) không được biến thành cơ chế nhận diện.** Nó chỉ có một việc: **không vẽ
   mask/ô lên mặt người**. Nó không tìm vật, không xác nhận danh tính, và **không thay** `--reid`.
4. **Khi viết câu cảnh báo/thông báo cho người dùng, lý do phải là "vật"**: vd sai — *"re-ID bám vào
   mặt người"*; đúng — *"re-ID bám vào vùng nền, không phải vật đã chọn"*.
5. **Khi thêm cờ mới liên quan nhận diện, kiểm cả 3 đường**: CLI `tools/run_live.py`, worker
   `tools/live_worker.py` + allowlist `src/worker/command.py`, và config `src/config.py` +
   `configs/default.yaml`. Thiếu một đường là cờ chết (đã sập 2 lần: `show_trajectory` 03-12,
   `min_obj_score_draw` 04-12).

#### Bằng chứng đã đo (đọc kèm khi trích)

- Cue `face` trên vật không-phải-mặt: **không có mẫu nào để so** ⇒ re-ID câm. Tệ hơn, nó **so nhầm
  sang mặt người** trong khung — đo 21-11 (`demoip_1121-121732`): cổng nhảy báo đúng ở f178 (bám sang
  **cửa/tường be** cùng tông với điện thoại be) rồi **vẽ mask SAI 65 frame**.
- Cue `object` **có thể bịa mask**: đo 23-11 trên 2 clip có GT — `binh1` mIoU **0,4236** (có re-ID) vs
  **0,7794** (tắt); `be2` **0,8577** vs **0,8754**. ⇒ Muốn **tắt hẳn** nhận lại thì `--no-reid`; nhưng
  khi **đã bật** thì phải là `object`.
- **`--no-reid` KHÔNG phải "ưu tiên mặt"** — nó là **tắt tầng nhận lại**. Đừng nhầm hai thứ này.
- Kịch bản **vật rời khung rồi vào lại** là ca DUY NHẤT re-ID thắng rõ: đo 29-11 trên
  `data/test-binh.mp4` — mask nằm trên chai **56,8 %** (không re-ID) → **93,6 %** (`--reid-cue object`).
  Nhưng **không** đổi mặc định `demoip` sang `--reid` vì bảng 2×2 ngày 23-11 trên clip **có GT** cho
  re-ID thua (0,4236 vs 0,7794) ⇒ chọn cờ theo **kịch bản demo**, không theo một clip.
- ⛔ **`./run demoip-reid` ĐÃ BỊ KHOÁ 12-12 (tối) — đừng bật lại mà chưa có cơ chế mới.** Người dùng
  tự chạy rồi báo: *"khi mất dấu nó nhận diện tùm lum, sai rồi, không được dùng"*. Đọc CSV của chính
  phiên đó (`data/demoip_reid_1211-234648_metrics.csv`, 132 bước, `git_rev c20c62e`): mất dấu bước
  52–57 → nhận lại bước 58 với cos **0,872** / ncc **0,733**, `verify_cos` hai bước sau **0,831 /
  0,841 — PASS cả hai** ⇒ **MỌI cổng của re-ID đều cho qua** mà vùng nhận không phải vật. Đây là
  cùng kết luận đã ghi ngày 23-11 ("cổng xác minh mask-vs-mask PASS trên vùng SAI", `binh1` 0,4236)
  — nay có thêm ca **live, do người dùng tự chạy**.
  **Không sửa ngưỡng**: mọi ca đã đo (đúng lẫn sai) đều nằm trong dải cos 0,75–0,99 ⇒ không tồn tại
  ngưỡng tách được. Khoá bằng `tests/test_identity_guard.py::TestKhoiDemoipReidDaBiKhoa` (3 test,
  diễn tập ĐỎ 2/2). Chẩn đoán vẫn được qua thẳng `tools/run_live.py --reid ...`.
  **Hệ quả phải nói kèm:** kịch bản đề cương *"vật rời khung rồi vào lại"* hiện **không có cơ chế
  nào** trên đường demo — bám liên tục thì bám sang vùng khác, re-ID thì nhận bừa.

#### Câu một dòng để trích vào PR/báo cáo

> Mục tiêu là **vật người dùng chọn**; khuôn mặt trong khung là **nhiễu**. Khi bật nhận lại thì dùng
> `reid_cue=object` (chiều đúng là vậy; **mặc định trên `main` vẫn là `face`** — đổi là việc của một PR
> riêng, phải đo trước); `--no-reid` là tắt nhận lại (không phải "ưu tiên mặt"); cổng MẶT chỉ để
> không vẽ lên mặt.

---

- **Đo trước, hứa sau.** Đề xuất tối ưu/đổi model phải kèm số đo trên chính máy này *trước* khi
  đưa ra phương án nhiều ngày. Ngày 05-11 hai đề xuất đã bị số đo bác bỏ: ONNX INT8 cho encoder
  chậm hơn PyTorch ở `image_size 320` (196 vs 166 ms), và `--reanchor-every` bị pipeline tự tắt
  khi bật re-ID. Bảng số: `docs/task/05-11-2026-tang-toc-256-toi-uu-hud-va-nguon-snapshot.md`.
- **Máy này không có GPU rời** (chỉ Iris Xe; `torch` bản CPU; OpenVINO chỉ thấy device `CPU`).
  Trần pipeline SAM 2.1 tiny @256 là **~175 ms/frame (5,7 FPS)** và model chiếm 168/175 ms ⇒ tối ưu
  code quanh đó chỉ còn ~20 ms. Số GPU (Colab T4 49,6 ms = 20,15 FPS):
  `docs/task/22-10-2026-colab-gpu-so-lieu-va-fix.md`.
- **Demo trên CPU dùng `image_size 192`** (`run:328` — `./run demoip` truyền `--image-size 192`).
  Đo 24-11 trên máy này: **142,1 ms** mean / 180,1 ms p95 ⇒ 7,0 mask/s (`data/demoip_1124-110536_summary.json`).
  320 chỉ khi cần chi tiết vật nhỏ (đo: 534 ms/frame, và so cặp 192↔320 **không phân biệt được**).
  **Đính chính 24-11: dòng cũ ghi "256 / 155 ms / 6,5 FPS" là số của lần đo khác, không phải cấu hình
  demo** — đã sửa để agent sau không chạy sai.
  Bảng đo: `docs/research/03-kha-nang-real-time-tren-laptop-cpu-igpu.md`.
- **Đo nguồn live ở đúng nhịp tiêu thụ.** Benchmark đọc liên tục từ webcam/relay cho số sai:
  30 ms "decode" MJPEG thực chất là *chờ* relay phát 20 fps; trong pipeline chỉ chênh ~5 ms.
- **Webcam WSL: `Device busy (exported)` là cờ kẹt ở DRIVER usbipd-win**, không phải WSL.
  `wsl --shutdown`, reboot, unbind/bind, restart service đều đã thử và không khỏi ⇒ đi đường relay:
  `./run relay` rồi `./run demoip` (pipeline đọc `/snapshot.jpg`). Chi tiết:
  `docs/task/04-11-2026-cuu-webcam-relay-http.md` +
  `docs/task/05-11-2026-webcam-usbipd-ket-o-driver-khong-phai-wsl.md`.
- **Re-ID: vật chạm mép khung vẫn phải học được mẫu** (case "vật ra/vào khung" của đề cương).
  `_collect_reference()` cắt dải mép (`clip_mask_border`, 4 px) rồi nhận mẫu khi phần thấy ≥
  `EDGE_MIN_AREA_FRAC` (0,35) diện tích EMA; dải rác sát mép vẫn bị chặn. `HINT_CHAM_MEP` chỉ in
  khi **không lưu được mẫu nào**. Chi tiết:
  `docs/task/05-11-2026-tang-toc-256-toi-uu-hud-va-nguon-snapshot.md` (mục "Bổ sung 14:00").
- **Live: model 108 ms (@192) mà hình vẫn 30 FPS là nhờ LUỒNG RIÊNG + LK** (`src/light_tracker.py`,
  `_VosWorker` trong `src/live_tracking.py`). Đo thật: đơn luồng **18 FPS**, tách luồng **29,8 FPS**
  (`vos_every=3`, VOS 8,5 lần/giây). Đừng "tối ưu" bằng cách tăng `vos_every` — hình đã chạm trần
  30 FPS, chỉ mask cũ đi. **Mask vẫn ~8,5 FPS**, cấm claim 30 FPS cho mask.
  Chi tiết: `docs/task/08-11-2026-hybrid-vos-lk-live-30fps.md`.
- **Ô chọn trên live: `(x,y,w,h)` ≠ `(x1,y1,x2,y2)`.** `bbox.json` (UI/API) dùng `(x,y,w,h)`, SAM 2
  nhận `(x1,y1,x2,y2)` ⇒ phải qua `xywh_to_xyxy()` trước `engine.start()`. Bug này đã làm **toàn bộ
  số Phase 4c đo bằng ô chọn sai** (hộp cao âm, ô bao trôi). Số đúng (đo lại 08-11): 8,8 FPS
  (`vos_every=1`) → **29,9 FPS** (`vos_every=3`, mask 8,6 lần/giây).
- **Colab T4 vs CPU: chính là câu trả lời cho "ô đỏ đi sau vật" — đo 08-12, CÙNG clip, cùng `@192`,
  `--no-reid`, KHÔNG reanchor.** (Người dùng chạy trên Colab; tôi đọc CSV cắt 5 frame warmup.)

  | Môi trường | mean ổn định | lần/giây | Số frame hình 30 FPS **không** có kết quả mới |
  |---|---|---|---|
  | **T4 GPU** | **34,6 ms** | **28,9** | **~1/30 = 4 %** ✅ |
  | CPU Colab | 197 ms | 5,1 | 25/30 = 83 % |
  | CPU laptop này | 109 ms | 9,2 | 21/30 = 70 % |

  ⇒ **Trên GPU, "ô đi sau vật" gần như biến mất** (chỉ 4 % frame lệch thay vì 70 %). LK nội suy
  (`--lk-interp`, thêm 08-12) chỉ cần khi chạy CPU; trên GPU nó bù 4 % thay vì 70 % nên lợi ích nhỏ.
  **Đây là lý do hợp lệ duy nhất để dùng GPU cho đồ án** (video OFFLINE — Colab không thấy webcam).
  `docs/task/22-10-2026-colab-gpu-so-lieu-va-fix.md` ghi 49,6 ms @512; số 08-12 @192 là **34,6 ms**.
  **XÁC NHẬN ĐỘC LẬP 08-12 (Colab thật, hostname `018cbadd0b6d`, `torch 2.14.1+cu130`,
  `CUDA True`):** 5 frame warmup `3697 / 103 / 64 / 34 / 35` ms, ổn định **n=55 mean 35,4 ms,
  p50 34,5, p95 43,5 ⇒ 28,3 frame/giây** — trùng số 34,6 ms ở trên ⇒ hai lần đo độc lập khớp.
  Công thức chạy được: `docs/colab-1-o-code.md` (1 ô dán vào Colab; tự CHẶN nếu là
  "local runtime" bằng `hostname` + `ls /content` + `torch.cuda` — vì đã gặp ca người dùng
  tưởng đang ở Colab mà code chạy trên WSL local: `nvidia-smi: not found`, `torch +cpu`).
  URL checkpoint phải là **`.../segment_anything_2/092824/...`** (tháng 9). Bản `072824` trả
  **HTTP 403** ⇒ file 0 byte ⇒ pipeline chết với `mã 1` **không nói tại sao**. Luôn kiểm
  `size >= 100 MB` sau tải và có nguồn dự phòng HuggingFace
  (`scripts/colab_run_all.py:CKPT_URLS` đã có sẵn 2 nấc).
  Kèm: `mean_latency_ms` của `run_live` **bị nhiễm warmup** — 5 frame đầu trên T4 là
  `688 / 78 / 37 / 39 / 33 ms` ⇒ đọc `mean=66` mà `p95=53` là dấu hiệu số đã bị bẩn (p95 < mean
  chỉ xảy ra khi có outlier lẻ). **Luôn cắt ≥5 frame đầu rồi mới lấy mean.**
- **`--reanchor-every N` LÀM CHẬM GẤP ĐÔI — đừng dùng cho demo.** Đo 08-12 trên T4, cùng clip,
  cùng `@192`: `--reanchor-every 10` → **66 ms**; không reanchor → **34,6 ms**. Nguyên nhân đọc từ
  `src/live_pipeline.py:211-224`: nó gọi `engine.reset()` + `engine.start()` mỗi N frame, mà
  `engine.start()` là bước ĐẮT (nạp frame đầu + dựng `inference_state`). Docstring tự ghi
  *"Đánh đổi: mất bộ nhớ dài hạn"* ⇒ với demo bám vật nó vừa chậm vừa kém. Chỉ dùng khi cần đo
  tốc độ thuần trong fixture ngắn.
- **Chống nhấp nháy mask mặc định TẮT**: đo 3 clip, `holds = 0` trên 2 clip, và trên `binh2` IoU
  hiển thị không cao hơn (0,681 vs 0,706) ⇒ bật là thêm trễ vô ích. Chỉ bật `--mask-smoothing 0.5`
  khi có clip bị che thật sự chứng minh được lợi ích.
- **Watchdog live phải đọc `frame.jpg` chứ không phải `status.json`.** Worker chết ⇒ API từng báo
  `running` mãi (đo 09-11, `kill -9` worker thật): nay `error` sau **116–117 ms** + message nêu mã
  thoát, luồng MJPEG đóng sau **95–110 ms** (`data/watchdog_2026-11-09_metrics.json`, 3 lần,
  `git_rev = 013e0a7`).
  **Ngưỡng "frame đứng" là `max(15 s, 4 × vos_ms)`, trần 120 s — đừng hạ về 2 s**: nhịp ghi frame hợp
  lệ có thể ~4 s/frame (`image_size 1024`, `vos_every=1`) và `engine.start()` chạy inline ⇒ ngưỡng
  2 s giết phiên khoẻ (review độc lập 09-11 bắt đúng). Ca `kill -9` **không** dùng ngưỡng đó (bắt
  bằng `proc.poll()`) nên vẫn ~0,1 s; ca **sống mà treo** mất **~15 s** — cấm trích "0,1 s" cho ca treo.
  Nhưng lúc `waiting_selection` worker **không** ghi `status.json` (`live_tracking.py:342-348`) ⇒ nếu
  lấy `ts` trong đó làm heartbeat thì phiên khoẻ sẽ bị giết oan khi người dùng chờ chọn ô.
  `status.json` **không có** field `ts`; đừng thêm rồi dùng nó làm heartbeat.
- **Watchdog mode `raw` (webcam/relay) chậm hơn hẳn mode `track` — đừng trộn hai số.** Không có
  `proc.poll()` để hỏi, chỉ biết qua "không có frame" ⇒ `OpenCvFrameSource` chờ **3 s** (`STALE_S`)
  **và ≥ 3 lần đọc trượt liên tiếp** (`MISS_MIN`) mới kết luận. **Dung sai "một lần trượt" là bắt
  buộc, đừng bỏ**: read-timeout của `HttpVideoSource`/`RtspVideoSource` là 5 s > `STALE_S`, nên nếu
  kết luận ngay ở lần trượt đầu thì một cú chập mạng giết phiên khoẻ (review độc lập vòng 2, P1).
  Ân hạn frame đầu là `WARMUP_S` 10 s. Đo 09-11 trên relay ảnh JPEG localhost: **3,75–3,76 s** để
  `error`, luồng MJPEG đóng cùng lúc (`data/watchdog_raw_2026-11-09_metrics.json`, 3 lần,
  `git_rev = 013e0a7`) — **chưa đo trên webcam/RTSP thật**. Với nguồn có read-timeout 5 s
  (`HttpVideoSource`/`RtspVideoSource`), `MISS_MIN = 3` khiến ca "mất mạng hẳn" mất thêm ~15 s
  (3 × 5 s) — đó là **giá phải trả** để không giết phiên khoẻ khi mạng chập; đừng trích "raw báo lỗi
  sau ~3 s" cho mọi kiểu mất mạng.
  Với `HttpSnapshotSource` (relay): nguồn giữ frame cuối `max_misses=20` lần rồi mới trả None ⇒ đồng
  hồ 3 s chỉ bắt đầu **sau** đó; mạng "black-hole" (mỗi lần hỏng chờ hết timeout 5 s) có thể làm ảnh
  đứng hàng phút trước khi báo lỗi. Đừng nói "raw phát hiện trong 3 s" cho mọi kiểu mất mạng.
- **`read()` treo vô hạn thì watchdog không cứu được**: `health()` chạy **cùng thread** với `read()`
  (`live.py`) nên không có nhịp kiểm nào trong lúc `read()` block (V4L2/RTSP không có read-timeout).
  Chỉ ca `read()` trả None, **ném** lỗi, hoặc nguồn tự khai `health()` là được xử lý (nay không làm
  chết thread đọc). Mọi nguồn mà `read_jpeg()` ném liên tiếp quá `_READ_ERROR_GIVE_UP_S` (5 s) thì
  service tự chuyển `error` + đóng nguồn (log lần đầu + mỗi 100 lần). Bộ đếm này **phải reset trong
  `start()`**: để rò qua phiên thì lần lỗi đầu tiên của phiên mới thấy `stuck_s` hàng chục giây ⇒
  giết phiên khoẻ (review độc lập vòng 3 bắt đúng).
- **"Không phát hiện được" là THẤT BẠI, không phải "đạt"**: `scripts/measure_watchdog.py` ghi
  `that_bai` riêng khỏi `vuot_nguong` và thoát mã 1 (`so_lan_khong_phat_hien`, `git_loi`); một lần
  chạy không có `error` trong **`WAIT_S` của mode** (worker 10 s, raw 15 s) từng bị ghi thành
  "0 lần vượt ngưỡng" — đúng bẫy "0/None ≠ đã đo". `--lan 0` cũng là thất bại (`n = 0`).
- **SAM 2 không tất định**: cùng seed, cùng video, hai lần chạy cho ô bao cuối khác nhau ⇒ chỉ so
  sánh chỉ số **trong cùng một lần chạy**.
- **Chất lượng phân đoạn phải là mIoU mask vs GT, không phải IoU hộp bao.** Số hiện có (fixture
  tổng hợp, image_size 320): mIoU **0,96** nền / **0,89** khi bị che 50 % / **None** khi che kín
  (GT rỗng, 6/6 lần mất dấu) — `data/occlusion_metrics_320_metrics.json`. **Đây là CẬN TRÊN**
  (GT ≡ pixel màu ô vuông trên ảnh tổng hợp, prompt là đúng bbox GT) — cấm trích như "mIoU trên
  video thật/DAVIS".
- **Metric IoU phải phân biệt "GT rỗng" với "model trả rỗng"**: GT rỗng ⇒ không chấm (NaN/None);
  model rỗng mà GT có vật ⇒ **0,0**. Gộp cả hai thành "không đo được" sẽ thổi phồng mIoU (một lần
  bám sai được ghi là không đo được). Bẫy `IoU(rỗng, rỗng) = 1,0` đã gặp 3 lần trong repo
  (`stability`, `mIoU`, và một test).
- **Artifact số đo phải có `git_rev` == commit code đang chạy, `git_dirty`, `lenh`, `do_luc`.**
  Số đo trên working tree bẩn thì không tái lập được (review 08-11 bắt đúng lỗi này).
  Artifact sinh bằng `scripts/measure_watchdog.py` có thêm **`git_dirty_code`** = bẩn **bỏ qua
  `data/`** — đo lại lần hai thì chính file artifact bị sửa nên `git_dirty` luôn `true` một cách vô
  nghĩa; tái lập được ⇔ **`git_dirty_code == false`**.
- **`stability` KHÔNG phải thước đo độ chính xác.** `drift_iou` cũng KHÔNG: nó là **độ tự nhất quán**
  của ô đang hiển thị so với lần VOS kế tiếp (VOS bám lệch hệ thống mà ổn định thì drift vẫn cao).
  Độ chính xác chỉ có **mIoU mask vs GT**. `stability` chỉ nói mask có nhấp nháy không.
- **Mọi so sánh A/B phải nêu ngưỡng nhiễu** (`scripts/repeatability.py`; đo 3 lần cùng cấu hình
  08-11/192): `drift_iou` ±0,004, `drift_iou_p05` ±0,057, `vos_fps` ±1,2 %, `measured_fps` ±0,3 %,
  `mask_age_p95` ±3 ms. Chênh lệch nhỏ hơn ⇒ viết **"không phân biệt được"**, không viết "tốt hơn".
  Ngưỡng chỉ đúng cho **cùng clip + cùng cấu hình**; `n < 2` (một lần chạy) thì không kết luận được gì.
- **`vos_every` KHÔNG phải nút điều khiển độ tươi của mask.** Ở 192, VOS chỉ chạy 7,5–8,7 lần/giây
  (`vos_ms` ≈ 130 ms) nên tuổi dữ liệu ảnh người xem thấy p95 ≈ **210–250 ms ở vos_every 2, 3 và 6**
  như nhau. Báo cáo phải nói "HUD 30 FPS, mask lấy từ model cũ ~0,2 s" — cấm viết "mask 30 FPS".
- **Hybrid chỉ giữ được ô bao trên một số clip**: binh1 drift 0,88–0,89 (p05 0,66–0,72), simloss 0,87
  (p05 0,64), **binh2 p05 = 0,00 (VOS trả mask rỗng 26 lần; `mask_drops`/`lost_streak` = 0 nên KHÔNG
  phải LK mất dấu)**. Cấm phát biểu "hybrid luôn bám được" — phải nêu clip + drift đo được.
  **ĐÍNH CHÍNH 14-11**: các số trên đo bằng ô **sai** — `binh1` `104,308,209,287` phủ **khuôn mặt**,
  `binh2` `200,400,300,500` phủ **2 chai + 2 tay**; và phần lớn "mask rỗng" là **vật đã rời khung**
  (`binh1` cất chai từ frame ~115). Ô + khung đúng: `docs/demo-clip-va-o-chon.md`.
- **Số "0,0" trong artifact là cạm bẫy**: `drift_iou`/`mask_age` nay trả **None + `drift_n`/`age_n`**
  khi chưa đo. Khi trích số, phải đọc kèm `*_n`; `n == 0` là **chưa đo**, không phải "đo được 0".
- **Mọi `*_p05` công bố ra artifact đi qua MỘT ngưỡng: 30 mẫu** (`drift_samples.MIN_SAMPLES`, ghim
  bằng test bằng `live_tracking._STAT_MIN_SAMPLES`). Ngày 17-11 repo có ba ngưỡng (5 ở `score_miou`,
  20 ở `make_trajectory_media`, 30 ở `status.json`) ⇒ cùng đại lượng mà ba con số không so được với
  nhau. Nay `mIoU_p05`/`drift_iou_p05` đều `None` khi n < 30, kèm `mIoU_p05_n`/`drift_n` +
  `*_p05_nguong`; **`None` ở đây nghĩa là "chưa công bố", không phải "p05 = 0"**. Hệ quả phải nhớ:
  GT thật `binh1` chỉ 12 frame ⇒ `mIoU_p05 = None` (đọc cột `frames` thay vì p05), và artifact
  `data/miou_synthetic_2026-11-14_metrics.json` (5 frame, p05 0,9239) **sinh trước** đổi này ⇒ cấm
  trích p05 của nó. `p05` theo **cửa sổ** (`rolling_p05`/`flag_rate`/`low_p05_low_empty`) không bị
  ngưỡng này chi phối — "đủ mẫu" ở đó do chính cửa sổ quyết định.
- **`measure_live_relay` báo `ket_qua = true` KHÔNG có nghĩa là bám đúng vật**: nó chỉ kiểm đường ống
  (running, có frame, có mask). Đo trên Colab T4 (13-11) với **bbox trỏ vào nền** cho `ket_qua = true`
  mà `drift_iou` 0,203–0,346 và `stability` 0,27–0,35 — tái lập trên CPU với đúng clip đó cũng ra
  0,118/0,389 (`data/repro_bbox_tro_nen_cpu_2026-11-13_metrics.json`) — cùng kết luận, **không** trùng
  giá trị: cả hai đều ≪ 0,86/0,88 trên `binh1` ⇒ đó là **lỗi chọn ô**, không phải "GPU bám tệ". Trước khi trích số chất lượng phải xem
  ảnh `bbox_check.jpg` (cell 8a của notebook) hoặc kiểm bbox nằm trên vật. Chi tiết:
  `docs/task/13-11-2026-colab-t4-lan-2-so-gpu-nhung-bbox-sai.md`.
- **Báo cáo và handoff kèm số từ CSV** (`mean`, `p95`, `mất dấu`, `reacquired`), không mô tả cảm tính.
- **Ngưỡng `drift_iou_p05 = 0,70` (đăng ký trước 08-11) KHÔNG dùng được làm cờ chẩn đoán**: đo 13-11
  bằng dãy mẫu từng dòng (`data/drift_samples_*.csv`, `scripts/analyze_drift_samples.py`), nó báo
  động **100 % cửa sổ** trên clip khoẻ binh1 ở cửa sổ ≥ 100 mẫu, 74–84 % ở 50, 45–47 % ở 20. Ngưỡng
  **0,30** thì 0 % báo oan trên binh1 và bắt 100 % trên binh2. Đối chứng cảnh tĩnh (frame lặp) cho
  `drift_iou` 0,9951 và p05 0,9884 (n = 364) ⇒ p05 thấp là lỗi bám/mất dấu thật, không phải lỗi đo.
  **Độ trễ phát hiện ≈ độ dài cửa sổ** (p05 chưa tồn tại trước khi đủ W mẫu): binh2 mất 15/45/95/195
  mẫu ở W = 20/50/100/200 (nhịp ~6,3 lần VOS/giây ⇒ W = 200 là ~30 s). Vì thế cờ chẩn đoán phải dùng
  cửa sổ ngắn, và **không** được hứa "phát hiện trong ~1 s". Chi tiết + số: log
  `docs/task/13-11-2026-ticket-15-dang-mau-drift-ra-csv.md`.
- **`source` của web là CHUỖI: `"0"` (webcam) không được để rơi vào nhánh file.** Hợp đồng HTTP
  khai `source: str` ("0 = webcam") nên `tools/run_live.py`/`tools/check_video_source.py` đã đổi
  chuỗi số → `int` từ trước, nhưng `open_video_source()` chỉ coi **int** là webcam ⇒ mode `raw`
  (`OpenCvFrameSource`) lẫn `track` (`live_worker`) nhận `"0"` đều báo
  "Không mở được video file: '0'" — người dùng báo 13-11 (tái hiện bằng `TestClient`: xem log): bấm
  "Bật phát" với ô nguồn mặc định là `0`. Nay
  factory tự đổi chuỗi chỉ-gồm-chữ-số → index webcam, **trừ khi** có file/thư mục thật trùng tên
  (`os.path.exists`). Tên số được hiểu theo **CWD của tiến trình** (API chạy theo CWD của uvicorn,
  worker chạy `cd REPO_ROOT`) ⇒ muốn trỏ file tên `0` thì ghi rõ `./0`. Khi thêm nguồn mới, kiểm cả
  hai đầu: HTTP (chuỗi) và CLI (int). Log:
  `docs/task/13-11-2026-live-webcam-nguon-0-tu-web.md`.
- **Relay webcam (`scripts/win_camera_relay.py`): `--fps` là TRẦN, đừng ngủ thêm một `interval` nữa.**
  Đo 13-11: webcam Windows cho ~16,6 FPS ở 640×480 (`scripts/probe_cam_fps.py`, 720p chỉ 10), nhưng
  relay chỉ phát **10,6** vì `sleep(interval)` không trừ thời gian `read()`+`imencode()` ⇒ chu kỳ =
  công việc + interval; sửa bằng mốc **đầu vòng** rồi mới ngủ phần còn lại. Với fake capture
  `read()` 40/80 ms + `--fps 20`: code cũ **11,0/7,6** FPS, code mới **20,0/12,5** FPS (không thể
  “đoán” bằng mắt trên webcam vì số giây thay đổi theo ánh sáng). `/info.fps` phải là **trung bình 1 s**,
  không phải một chu kỳ (một chu kỳ từng báo 21,3 FPS với `--fps 20`). Demo web: nguồn
  `http://<IP-Windows>:8090/snapshot.jpg` (ảnh JPEG rời 2,6 ms/frame), **không** dùng `/video` (MJPEG đắt hơn).

- **Dò nguồn (`GET /api/live/sources`) chỉ được chạy LÚC CÓ REQUEST, không bao giờ trong
  `create_app()`/import.** `src/api/main.py` có `app = create_app()` ở cấp module ⇒ dò ở đó là dò mỗi
  lần import (CI ubuntu không có webcam) và mỗi lần lưu file (`uvicorn --reload`). Đo 13-11: dò nguồn
  lần đầu **74 ms**, trong cache **3 ms** (TTL 5 s), `budget_ms = 1400` (webcam 0,6 s · HTTP 0,8 s).
  `live_busy` phải là **`RUNNING | LOADING`**: `LOADING` là worker `track` đang nạp model 20–240 s và
  **sẽ mở đúng thiết bị đó** — dò webcam lúc này là tranh thiết bị (ca "Device busy" ở trên).
  `available = true` chỉ có nghĩa *"thử được lúc `checked_at`"*, **không** phải "đang chạy": với
  `kind=file` nó chỉ là "file tồn tại, chưa mở thử" — UI phải in kèm bằng chứng (`check`) chứ không
  được in chữ "đã kiểm" trống rỗng. Và **cấm** dùng `fps` do relay tự khai (`/info`) làm FPS trên HUD:
  đo 13-11 relay khai 16,26 FPS trong khi nhịp đổi thật ~19,9/s ⇒ chỉ dùng `measured_fps`/`display_fps`
  của API/worker. Log + plan: `docs/task/13-11-2026-ui-moi-va-tu-dong-do-nguon.md`,
  `docs/plan/13-11-2026-ui-tu-dong-nguon.md`.

- **“Mất dấu” phải tách khỏi “vật đã rời khung” — ô chọn và khung frame phải kiểm bằng ẢNH.**
  Đo 14-11 (đường live, @192, `vos_every 3`, 55 s, 3 lần xen kẽ, `git_dirty_code=false`): ô chai
  `binh1 300,275,150,410` cho `empty` **36,0–36,7 % cả phiên nhưng 1,7–1,8 % khi chai trong khung**
  (hai đoạn `0:110` ∪ `165:262`; riêng đoạn `0:110` là 0,0 %); `binh2 330,330,150,360` cho 22–23 %
  nhưng **0,0 %** trong khung `0:160`. Ô **khuôn mặt**
  (`104,308,209,287`, mặc định cũ của `profile_stages.py`/`benchmark_light_trackers.py`/
  `measure_watchdog.py`) cho drift 0,881–0,884 và **0 % rỗng** — vì mặt luôn ở trong khung. ⇒ dùng
  `scripts/measure_live_relay.py --frame-window dau:cuoi` (artifact có `cua_so_frame.trong_khung` /
  `.ngoai_khung`), **cấm** trích tỉ lệ rỗng cả phiên như “model mất dấu”. Không cần train lại model:
  checkpoint `small` cho 31,1 % rỗng vs `tiny` 31,8 % mà chậm +18 %; `image_size` 256/320 làm
  `drift_iou` **giảm** (0,34–0,36/0,28–0,32) và chậm 1,8–2,5×; `vos_every` 1/2/3 như nhau. Chi tiết:
  `docs/task/14-11-2026-do-lai-bbox-dung-ket-luan-khong-can-train-lai.md`,
  `docs/demo-clip-va-o-chon.md`.

- **Chu kỳ VOS tách theo pha: nút thắt là model + tiền xử lý, KHÔNG phải "chờ frame".**
  Đo 14-11, **3 lần** (1 vòng `binh1`, @192, `vos_every 3`, `git_dirty_code=false`, artifact
  `data/chu_ky_chai_binh1_1vong_lan{1,2,3}_metrics.json`):
  `cycle_ms` **101,5–121,6** · `vos_ms` (model) **83,6–103,1** · `pre_ms` **11,6–13,1** ·
  `post_ms` **0,08–0,98** · `queue_ms` **2,1–75,9** · `idle_ms` **0,01–16,8**.
  ⇒ (a) **KHÔNG** được nói "queue ≈ 0 ⇒ frame không phải chờ": chạy **một** lần từng ra 0,33 ms nhưng
  n=3 cho 2,1–75,9 ms (mẫu cuối, phụ thuộc pha submit ↔ VOS) — n=1 ở đây kết luận sai, đúng cảnh báo
  "n < 2 không kết luận"; (b) kết luận đúng là `cycle ≈ vos_ms + pre_ms` ⇒ tăng tần suất gửi frame chỉ
  làm `queue` dài thêm, còn muốn nhanh hơn phải cắt **model** hoặc **tiền xử lý** (`pre_ms` 12–13 ms);
  (c) `vos_ms` **không gồm** `pre_ms` (đo riêng, `TrackingResult.pre_ms`, mặc định `None` = chưa đo).
- **`vos_every = 1` (đơn luồng) NAY CŨNG đo tuổi mask** (ticket #24, 17-11): nhánh inline
  (`_after_vos`) gọi `_note_mask_age(age = 0, vos_ms, pre_ms, queue_ms = 0, post_ms)` và ghi cả
  `pre_ms`/`post_ms` vào `status.json`; trước đó nó không ghi gì nên HUD im lặng ở đúng cấu hình đã
  dùng cho mIoU fixture. Đo trên máy này (`data/bang_cau_hinh_2026-11-17_every1_metrics.json`,
  `git_rev 3cc0248`, `git_dirty_code false`, `image_size 192`, 3 lần × 60 frame, clip `binh1.mp4`, ô
  chai `300,275,150,410`): **9,33 ± 0,55 FPS phát = nhịp mask** (không có LK lấp), `vos_ms 87,33 ± 4,52`,
  `pre_ms 10,96 ± 1,85`, `mask_age_p95 109,9 ± 9,32` (`age_n 60`). **`FPS phát` của dòng này KHÔNG so
  được với 29,8 của `vos_every ≥ 2`** (hai đường khác nhau), và tuổi mask ≈ `pre_ms + vos_ms + post_ms`
  **không phải** chỉ `vos_ms` — đúng lý do phải tách `mask_age_total_ms`. Đường đơn luồng **không** có
  `drift_iou` (không nội suy LK ⇒ không có cặp VOS ↔ nội suy); đừng "sửa" bằng cách gọi
  `_measure_drift` trong `_after_vos`. Mỗi frame PHÁT (kể cả frame `engine.start()`) ghi **một** mẫu
  ⇒ bảng 15-11 ghi `age_n 59` (60 frame) còn lần chạy lại ra `60` — chênh 1 mẫu là do mẫu của frame
  `start()`, không phải bug.
- **Hai định nghĩa tuổi mask, đừng trộn:** `mask_age_cu_ms` = age + `vos_ms` (**định nghĩa cũ**, số
  trước 14-11 dùng cái này: p95 271–273 ms), `mask_age_total_ms` = queue + pre + vos + post + age
  (**tuổi dữ liệu thật**, từ 14-11). p95 tính **theo từng mẫu** chứ không cộng `vos_ms` hiện tại cho
  cả cửa sổ. So sánh số cũ với số mới phải nêu định nghĩa, nếu không là so hai đại lượng khác nhau.
- **`POST /api/live/start` CHẶN tới khi model nạp xong** (`routes.py` → `live.start()` →
  `WorkerFrameSource.start()` → `_wait_first_frame()`): đo trên máy này **3,4–4,1 s** với checkpoint
  tiny (cache ấm). Đừng đặt timeout 5 s cho request đó — biên chỉ ~1 s, và `cv2`/torch cache lạnh hay
  checkpoint `small`/`base` sẽ vượt; hỏng timeout **không** có nghĩa server chưa dựng phiên (nó vẫn
  dựng sau lưng client ⇒ worker giữ webcam mà không ai gửi stop). `scripts/measure_live_relay.py`
  dùng `timeout=600`, `scripts/demo_preflight.py --full` dùng `max(30 s, --full-timeout)`.

- **Muốn nói "bám ĐÚNG" thì phải chấm mIoU mask vs GT** (`./run miou`, quy trình trong
  `docs/thuoc-do-bam-dung.md`): `drift_iou`/`stability` chỉ là độ tự nhất quán. Quy tắc chấm: GT rỗng
  ⇒ **không chấm**; model rỗng mà GT có vật ⇒ **0,0**; thiếu mask ⇒ *chưa chạy*, không phải bám sai;
  mIoU trên fixture tổng hợp là **cận trên**. Số "chọn cấu hình" lấy từ `./run bangcau`
  (`docs/bang-cau-hinh.md`, **3 lần/cấu hình có `±`**); so hai cấu hình thì dùng `./run ab` (chạy chèn
  kẽ, chênh lệch ≤ `max(std_a, std_b)` ⇒ viết **"không phân biệt được"**).

- **Ngưỡng nhiễu phải lấy THEO Ô CHỌN — số cũ chỉ đúng cho ô khuôn mặt.** Dòng
  "`drift_iou` ±0,004, `mask_age_p95` ±3 ms" (đo 08-11) là của ô phủ **khuôn mặt**. Đo lại trên artifact
  đã commit: ô **chai** (`data/lan2_chai_binh1_lan1..3_metrics.json`, 55 s) cho `drift_iou` 0,444–0,454
  (**±0,010** — gấp 2,5×) và `mask_age_p95` 215,4–221,4 (**±6 ms**); phiên ngắn 11 s
  (`data/chu_ky_chai_binh1_1vong_lan*_metrics.json`) cho **±0,019** và **±32 ms**. Dùng ±0,004 cho ô chai
  là gọi chênh lệch 0,005 thành "khác thật".
- **`measured_fps`/`display_fps` bão hoà ~29,3–29,9 ở MỌI `image_size`** (bảng 9 cấu hình:
  `data/bang_cau_hinh_2026-11-15_metrics.json`) vì LK lấp phần giữa ⇒ **không** dùng nó để chọn cấu hình;
  chọn theo `vos_fps` + `mask_age_p95` (`docs/bang-cau-hinh.md`). Riêng `mask_age_p95` (mean 3 lần, 15-11):
  192 → **390,2 ms** (every 2) / **373,6** (every 3) / **303,6** (every 6); 320 → **603,6** / **656,5** / **707,2**.
  **Nhưng đừng so số p95 giữa hai artifact**: cùng cấu hình 192/3 đo ngày 14-11 cho 315,8 ± 16,4, ngày 15-11
  cho 373,6 ± 97,9 và lần lặp 362,4 ± 59,5 (`data/bang_cau_hinh_2026-11-15_lan2_192va320_every3_metrics.json`)
  ⇒ chênh **~50–60 ms giữa hai phiên** (lớn hơn cả `±` của phiên 14-11). Chỉ so **trong cùng một lần chạy**
  (`./run ab` chèn kẽ), và độ tươi của mask **không** dùng để nói "cấu hình này tốt hơn" khi chênh < `±`:
  192/3 vs 192/6 ở lần đo 15-11 chênh 70 ms < `±` 97,9 ⇒ **không phân biệt được** (lần 14-11 lại xếp ngược
  chiều) — đúng kết luận "`vos_every` không phải nút điều khiển độ tươi của mask".

- **`--image-size` chỉ là YÊU CẦU; `status.json` từ 15-11 echo cả HIỆU LỰC.** `cau_hinh.image_size_yeu_cau`
  vs `cau_hinh.image_size_hieu_luc` (đọc từ `predictor.image_size`, tức giá trị model **thật sự** dùng).
  Đo trên máy này (checkpoint tiny, `git_rev 58bb629`): `--image-size 192` → hiệu lực **192**, `cau_hinh_lech []`;
  **không** truyền `--image-size` → yêu cầu `null`, hiệu lực **1024**, lệch `[]` (null = "không có gì để so").
  Ba trạng thái KHÔNG được lẫn: `image_size_kiem_duoc = false` / hiệu lực `None` = **CHƯA KIỂM ĐƯỢC**
  (worker bản cũ, predictor không khai báo) — **cấm** đọc `cau_hinh_lech == []` thành "đã khớp".
  `scripts/bang_cau_hinh._run_once` (dùng chung `./run bangcau` + `./run ab`) coi lần chạy có hiệu lực khác
  `--sizes`/`--image-size` **hoặc** hiệu lực `None` là **LỖI** (dòng "—", không có số). Đã diễn tập thật bằng
  cách cho `build_overrides` trả `[]`: 2/2 lần bị từ chối, `./run bangcau` thoát mã 1.
  Artifact từ **15-11** trở đi có `cau_hinh` (đo trên cây sạch: `bang_cau_hinh_2026-11-15_metrics.json`,
  `git_rev 96b0c3e`, `git_dirty_code=false`, 27/27 lần chạy có `image_size_hieu_luc` = `--sizes`).
  Riêng `bang_cau_hinh_2026-11-14` + `ab_192_vs_320_2026-11-14` sinh **trước** thay đổi ⇒ **không** có
  `cau_hinh`; đừng trích chúng như "bảng đã tự kiểm cấu hình".


- **Nhãn "bắt đúng/sai" phải do 2 người dán ĐỘC LẬP — nay có UI để dán: `./run labelui`.**
  `tools/label_ui.py` (+ `label_ui.html`) mở trên trình duyệt: chọn phiên đã quay, phím `1` ĐÚNG · `2` SAI
  · `3` MẤT DẤU (vật còn trong khung mà hệ không vẽ) · `4` KHÔNG CÓ VẬT (đã đưa ra ngoài) · `0` BỎ QUA;
  `E` + kéo chuột = vẽ **ô đúng** (`b` cũ vẫn dùng được; `E` **không** ăn khi đang gõ ô tên vì
  `e` có trong hầu hết tên người — đừng đưa `e` trở lại danh sách "phím ăn cả khi ở ô tên"). Nhãn append-only vào `data/nhan/<phiên>.jsonl` kèm `nguoi_gan`/
  `git_rev`/`do_luc`/`t_video`; tổng hợp + mức đồng ý 2 người: `python tools/label_ui.py --tong-hop
  data/<phiên>_metrics.csv`. Hướng dẫn người dán: `docs/cach-gan-nhan.md`.
  Danh tính của một bước là `buoc` (số thứ tự dòng CSV), **không** phải `frame_vos`: `frame_idx` lặp là
  hợp lệ (nguồn file lặp về 0; `data/gpu_metrics.csv` có 50 dòng lặp) ⇒ từ chối CSV đó là chặn phiên thật,
  nên tool chỉ **cảnh báo** và khoá nhãn theo `buoc`.
  Ba điều đã đo phải nhớ: (a) thời điểm bước VOS = **cộng dồn `latency_ms`** rồi **nhân hệ số bù
  `thời lượng video / tổng latency`** (phiên `121456`: 94,76 s vs video 98,0 s ⇒ 1,034; không bù thì
  cuối video lệch ~3 s và nhãn rơi sang bước khác) — nên **nhãn luôn lưu `t_video` thật** để truy ngược;
  (b) `3` và `4` là hai chuyện khác nhau, gộp lại là biến "hệ mất dấu" thành "người dùng cất vật"; (c) UI
  **không nhận nội dung nhãn của người khác** (server chỉ trả nhãn của tên đang hỏi + **số lượng** và tên
  người khác) — nếu không, "2 người đồng ý" chỉ là 1 người dán 2 lần. **Tên người dán là ô trong UI và đi
  cùng từng nhãn** (không phải `--nguoi-gan`; cờ đó chỉ là giá trị điền sẵn) ⇒ 2 người dùng chung 1 server
  vẫn ra `so_nguoi = 2`. **Ô tên trống ⇒ server trả 400**, KHÔNG lấy mặc định (nếu lấy, người thứ 2 xoá ô
  tên là nhãn ghi dưới tên người thứ 1 và ghi đè nhãn người đó). Nhãn nằm trong `data/` và **đã** có ngoại lệ trong `.gitignore` ⇒ `git add
  data/nhan/` (đừng `-f`). Tên người dán được gộp theo NFC + không phân biệt hoa/thường, nhưng đó là
  gộp **chuỗi tên**: tool chứng được "2 tên", **không** chứng được "2 con người" — đừng trích
  "2 người đồng ý" mà không nêu ai ngồi dán. E2E: `./run labeluie2e` (Chrome thật,
  37 mục — đọc số thật ở dòng `PASS n/n` script tự in, đừng ghim số), tự sinh fixture H.264 vào thư mục tạm — `data/*` bị gitignore nên e2e trỏ vào phiên thật sẽ
  đỏ trên clone sạch; **mp4v Chrome không phát được** nên phải qua `transcode_for_web`). Nhãn của người
  khác **không được server gửi về trình duyệt** (chỉ số lượng) — ẩn bằng CSS là "độc lập" giả. Vẫn **không** thay được mIoU mask vs GT: nhãn này là *phán
  quyết*, không phải mask.

- **MỌI SỐ CỦA CỔNG NGHI CÔNG BỐ TRƯỚC 28-11 LÀ CỦA CẤU HÌNH KHÔNG AI SHIP — ĐÃ SỬA 28-11, đọc kèm đủ 5 núm.**
  Bản cũ: `scripts/replay_latch_settle.py` / `scripts/eval_gate_rules.py` dựng `IdentityWatch` **không** truyền
  `round_trip_steps` (mặc định **0**, runtime **2**) và **không có** `tu_ve_do_steps` (mặc định **0**,
  `./run demoip` **17**) ⇒ `7/7` · `4,24 %` · `16,20 %` là số của cấu hình *không ai chạy* **trên pool 26
  phiên thời đó**; cùng cấu hình 0/0 đo trên pool 31 phiên ĐO ĐƯỢC hiện có ra `4,50 %`/`16,11 %` — đổi
  pool là đổi mẫu số, **đừng trộn hai cột**. Nay hai script mặc
  định = cấu hình ship, artifact tự khai `round_trip_steps`/`tu_ve_do_steps`/`khop_cau_hinh_ship` và in CẢNH
  BÁO khi lệch; `cau_hinh_duong` (`cli-demoip` = 2/17 · `khong-tu-do` = 2/0, tức đường web **và**
  `--display` không `--smooth` · `khac`) thay cho một boolean "đang
  ship" trả lời cho hai đường, và `--chi-csv-da-commit` lọc bằng `git ls-files` + payload tự khai
  `nguon_loc`/`so_csv_bi_loc` (thiếu khai thì `lenh` ghi glob đầy đủ mà pool lại nhỏ hơn — đúng P1 mà
  review 28-11 ném ra). `tests/test_replay_latch_settle.py::TestCauHinhShip` (4 test; **2 diễn tập,
  cả 2 đỏ**: hạ mặc định hàm ⇒ 1 test đỏ, hạ mặc định CLI ⇒ 1 test đỏ)
  canh mặc định đó, `tests/test_identity_guard.py::TestHangSoCauHinhShip` canh `DEMOIP_TU_VE_DO_STEPS` khớp
  dòng `--tu-do` trong `run`. Tái lập số cũ phải viết tường minh `--round-trip 0 --tu-do 0`.
  SỐ ĐÚNG (28-11, `git_dirty_code=false`, **chỉ CSV đã commit**: 48 file / **31 phiên ĐO ĐƯỢC / 6 002
  frame**, settle 8 · lost 3): cột "cũ" **ẩn 4,50 %** / chưa-xác-minh **16,11 %** — nhưng đọc kỹ nhãn: đó là
  `round_trip 0 · tu_do 0` **với `lost_reset 3`**, tức KHÔNG phải cấu hình đã công bố 24-11 (mà là
  `lost_reset 0 · round_trip 0 · tu_do 0`). Cấu hình ship **ẩn 4,22 %** (ẩn-khi-còn-mask 3,53 %) /
  chưa-xác-minh **2,92 %**. Máy này còn 20 CSV **chưa commit**
  (51 phiên / 13 196 frame ⇒ 4,58 %/18,28 % → 4,33 %/2,24 %) — **đừng trích**: clone sạch không tái lập được.
  **Tái lập 24-11 ở mức TỪNG FRAME: ĐÃ ĐẠT, 0/117 dòng lệch** (`lost_reset 0 · round_trip 0 · tu_do 0`,
  `scripts/replay_latch_settle.py --glob 'data/demoip_*_metrics.csv'
  --chi-phien data/replay_latch_settle_2026-11-24_metrics.json --settle 0,8,12 --lost-reset 0
  --round-trip 0 --tu-do 0`, artifact `data/replay_latch_settle_2026-11-28_tailap2411_metrics.json`;
  22 phiên đo được/4 346 frame). Đọc **đủ 4 cột** `ẩn / còn-mask / chưa-xác-minh / fire`: settle 0 →
  **1 420 / 1 291 / 0 / 14**; settle 8 → **181 / 147 / 1 239 / 18**; settle 12 → **243 / 205 / 1 177 / 18**
  — trùng khít artifact 24-11 ở cả 39 phiên × 3 settle. Chỉ hai núm (`round_trip 0 · tu_do 0`)
  **KHÔNG** đủ: `lost_reset` mặc định nay là 3 nên ra 940/165/218 (lệch 34 % ở settle 0) — đó là lý do phải
  nêu **đủ 3 núm** khi nói "cấu hình cũ". Bảng luật trên 10 phiên đóng băng / 1 509 frame: `hien_tai` = `cham_noi_theo_dt`
  **6 báo · ẩn 3,71 % · chưa-xác-minh 2,39 % · không-tin-cậy 6,10 % · đuôi 1,33 % · 7/7 ca đúng · vẫn báo ca
  SAI 1/1**; xếp hạng recall KHÔNG đổi (`theo_dt` 3/7 · `van_toc_lich_su` 6/7 · `chi_khi_cham_600` 1/7) ⇒
  "cấm nới ngưỡng" giữ nguyên. **Cái giá phải nói kèm:** `tu_do 17` chính là thứ kéo "chưa-xác-minh"
  16,11 % → 2,92 %, tức mask **tô đặc lại** sau 17 bước bám êm — có thể trên VÙNG SAI; bộ đo này KHÔNG phân
  biệt được (cần nhãn người) ⇒ cấm đọc con số này thành "bám đúng hơn".
- **`--tu-do` (tự về `ok` sau N bước bám êm) từng đếm từ lần cuối KHÔNG có cú nhảy, không phải từ cú nhảy.**
  Bug P0 đo 28-11 trên chính đường demo: `IdentityWatch.update` xử lý cú nhảy ở nhánh `if nhay:` … `return`
  **trước** khối `tu_ve_do` (nơi có `self._on_dinh = … else 0`) ⇒ bộ đếm giữ nguyên giá trị của đoạn bám êm
  **trước** cú nhảy. Máy trạng thái thật (`settle 8 · lost 3 · grace 2 · round_trip 2 · tu_do 17`):
  **20 bước bám êm rồi nhảy 400 px ⇒ `nghi` đúng 1 bước rồi `ok`, `chua_xac_minh` = 0** (thiết kế là 8 bước
  `nghi` → `chua_xac_minh` → `ok` ở bước 17); 5 bước êm rồi nhảy ⇒ tự về sớm **5 bước**. Đúng ca cờ này sinh
  ra để chữa (bám êm rồi trôi sang vùng khác) lại là ca tệ nhất: mask tô đặc trên vùng sai sau 1 frame.
  Nay nhánh `if nhay:` đặt `self._on_dinh = 0`; khoá bằng `tests/test_identity_guard.py::TestTuVeDoSauCuNhay`
  (3 test, **đã kiểm là ĐỎ** khi bỏ dòng đó). Bài học chung: **mọi bộ đếm "đã ổn định N bước" phải reset ở
  nhánh `return` sớm nhất** — đọc cả nhánh `return`, đừng chỉ đọc dòng có phép gán.
- **`track_cos` KHÔNG còn `None` trên đường `--smooth`** (đo 28-11): `src/smooth_display.py:394-408` chấm
  `cos_voi_neo` khi `self._reid is None` ⇒ vào CSV (`demoip_1128-093429`: **765/945** dòng có `track_cos`,
  median 0,687). Chỉ đường **headless** (`live_pipeline.py:270,523`) mới gán cứng `None`. Nhưng nó **vẫn
  không tách được** ca bám nhầm: nghi vs ok = 0,829/0,687 (`093429`, n=1), 0,941/0,889 (`092953`) ⇒ tách
  **1/3 phiên** ⇒ giữ log-only, **cấm** biến thành cổng (cùng kết luận mask-cos 21-11: 0,752–0,989 vs 0,905).
- **Envelope vị trí cho `--tu-do` là DEAD CODE — đừng làm lại.** Đã đo band hình học (0,7–1,6× cỡ ô) trên
  chính bộ đếm này: "17 bước: **0 lần**" trên `1128-074451` (`identity_guard.py:218-224`) ⇒ thêm điều kiện
  chỉ làm bộ đếm không bao giờ đạt ngưỡng, người dùng vẫn phải bấm `c`.

- **Clip "vật rời khung rồi vào lại" ĐẦU TIÊN của repo — và trên đó re-ID THẮNG (93,6 % vs 56,8 %).**
  Đo 29-11 trên `data/test-binh.mp4` (cắt thành `data/tmp_testbinh/chai_vaolai.mp4`, frame 200…1399),
  vật = **chai nhãn tím**, ô `474,258,113,242`, @192, headless, mỗi cấu hình **3 lần** cho số trùng khít
  tới từng số (artifact `data/clip_test_binh_chai_tim_2026-11-29_metrics.json`, **10 dòng**, schema 2,
  mỗi dòng có `lenh`/`git_rev`/`git_dirty_code` (**bool**)/`do_luc`/`phu_mat_n`). Đọc kèm từng dòng:
  2 dòng tại `e445c3a`, 6 dòng tại `c4a5063` (đo lúc `.scratch/` chưa track ⇒ helper cũ ghi **chuỗi**
  `"true (...)"`, giá trị gốc nay ở `git_dirty_code_raw`; theo định nghĩa §6 hiện hành là **code
  sạch**), 2 dòng `demoip` **đo lại** tại `14bc0c5`; cả 10 dòng đã **chấm lại** bằng
  `scripts/cham_o_tren_chai.py` và ra số **y nguyên** (mẫu số `phu_mat_n` = 215/120/430/308).
  Ô phủ **mặt** ≥ 0,5: không re-ID **24/215** bước (max 0,99) → `--reid-cue object` **0/120** (max 0,21);
  mask nằm **trên chai** 56,8 % → **93,6 %**. Diễn biến: chai vắng **115–291** — không re-ID **vẫn vẽ
  mask** (rơi lên mặt), re-ID **không vẽ gì** rồi bắt lại ở bước **294–295** (chai về 292 ⇒ trễ
  **2–3 bước**: hai lần chạy nhích 1 bước vì `confirm=2`, không phải lỗi).
  Bộ cờ **đang ship** làm triệu chứng **nặng hơn**: `--mask-threshold -1.0` ⇒ **32/215** bước phủ mặt
  (mask nở ⇒ ô to; lần chấm đầu ra 33, **đo lại** tại `14bc0c5` ra 32 — chênh 1 bước, đúng mức
  nhích của SAM 2 không tất định; `phu_mat_n` = 215 chứ **không** phải 320). ⇒ Kịch bản "vật rời khung rồi vào lại" **phải** dùng `--reid`; nhưng **đừng** đổi
  mặc định của `./run demoip` vì bảng 2×2 ngày 23-11 trên `binh1`/`be2` (**có GT**) vẫn cho re-ID thua
  (0,4236 vs 0,7794) — chọn cờ theo **kịch bản demo**, không theo một clip.
  **Chưa có mIoU** (clip này không có GT mask): đại lượng ở trên là "ô bao có nằm trên chai" (blob HSV
  nhãn tím, chỉ thấy chai khi nhãn hướng về camera ⇒ **cận dưới**) ⇒ **cấm** đọc thành "chính xác
  93,6 %". `--cong-mat` **chưa đo được trên headless**: `run_live.py:736` làm `--smooth` vô hiệu khi
  thiếu `--display` ⇒ cổng không được dựng, `cong_mat: null`, 4 cột `bam_mat/mat_*` **rỗng 700/700**
  ("cổng bắt 0 lần" ở đây là **chưa đo**); trong `./run demoip` (`--display --smooth`) cổng **có** bật.
  **Nay ĐÃ đo được (29-11), và cổng KHÔNG chữa được triệu chứng một mình.** `scripts/cham_cong_mat.py`
  replay **CHÍNH** `src.face_guard.CongMat` trên CSV đã chạy + clip (**không nạp SAM 2**; nối trạng thái
  y `smooth_display`: `chon()` một lần, mask rỗng ⇒ `kiem(None)`). Trên clip chai tím / bộ cờ demoip
  (artifact `data/cong_mat_demoip_2026-11-29_*_metrics.json`, CSV lưu ở `data/testbinh_1129_lan9/lan10_*`):
  cổng ẩn **7 bước (154–160)** — **bắt đúng 7, ẩn oan 0** nhưng **BỎ SÓT 25/32** bước "ô phủ mặt".
  Lý do: `chua` 0,33–0,55 < 0,6 vì **mặt TO HƠN ô** (ô 181–302 px, mặt ~250×320) — hình học mà lần
  hiệu chuẩn 28-11 **không có** (ở đó `chua` để loại ca ngược: ô to hơn vật, chỉ chạm cằm); 3 bước còn
  lại đạt cả 3 điều kiện nhưng **lẻ từng bước** nên không đủ `so_buoc = 2`. Đường `--reid` trên cùng
  clip: **0 bước ẩn** (không ẩn oan). Hai mẫu số **khác nhau** — `phu` của cổng = phần diện tích **ô**
  bị mặt phủ, còn "ô phủ mặt" của `cham_o_tren_chai.py` có mẫu số là **diện tích MẶT** ⇒ cấm so trực
  tiếp. ⇒ **cổng MẶT không thay được `--reid`** cho kịch bản "vật rời khung rồi vào lại"; **cấm** hạ
  `nguong_phu_mat` theo đúng một clip này (28-11 hiệu chuẩn trên 7 phiên).
  **Bổ sung 29-11 (đo tiếp, cùng clip):** (a) cổng "nghi đổi đối tượng" bắn **0/320** bước trên đường
  KHÔNG re-ID, và **32/32** bước "ô phủ mặt" đều có `mask_area > 0` ⇒ mask SAI **thật sự được VẼ**
  (trước đó mới chỉ suy từ CSV); nguyên nhân: chai rời khung ⇒ mask rỗng **25 bước liền** (115–139) ⇒
  `last_bbox` bị đặt `(0,0,0,0)` nên bước 140 **không có mốc để chấm cú nhảy** ⇒ sau một chuỗi mất dấu,
  vùng mới được nhận **vô điều kiện** (`bbox_area_ratio` chỉ là cột chẩn đoán, `metrics_logger.py:197-206`,
  không ai tiêu thụ). (b) Chạy THẬT `tools/live_worker.py --cong-mat` trên cùng clip cho `bam_mat_n`
  **3**, còn replay theo `smooth_display` cho **7** ⇒ hai tích hợp KHÁC nhau (worker không có
  `--mask-threshold -1.0`, không có re-ID) — **cấm trộn** hai số. (c) Kết quả ÂM TÍNH cho luật diện tích:
  `bbox_area_ratio >= 1,8` ở **11/32** bước phủ mặt nhưng cũng **8/195** bước bám chai ⇒ thêm luật diện
  tích là **báo oan**, đừng làm lại. Artefact `data/cong_mat_demoip_2026-11-29_{khong-reid,co-reid}_metrics.json`
  + 2 CSV `data/testbinh_1129_lan9|10_*`.
  Muốn chấm đúng thì tô GT mask ~11 frame (có chai, chai vắng, và 292–295) rồi `./run miou score`:
  bộ frame + mask của **cả hai** cấu hình đã dump sẵn, lệnh cụ thể ở log
  `docs/task/29-11-2026-do-o-bam-phu-mat.md`.

- **Hai agent dùng CHUNG một working tree thì gate test đỏ GIẢ — muốn kết luận phải chạy trong
  `git worktree` riêng.** Đo 30-11: làn nhanh trong cây chính báo **9 test đỏ** (`test_smooth_display`,
  `test_live_pipeline`) với traceback `inspect.getsource(...)` trả về source của **hàm khác**
  (`assert "_bao_nghi(watch.nghi)" in src` nhận được thân `stop`) — vì phiên khác đang sửa chính các
  file đó trong lúc pytest chạy (linecache đọc lại file đã đổi). Cùng code, chạy
  `git worktree add --detach /tmp/wt <HEAD>` + copy 9 file của mình vào ⇒ **RC=0, 100 %**. Quy tắc:
  khi `git log` nhảy rev giữa phiên hoặc `git status` có file mình không sửa, **đừng** kết luận từ
  làn chạy trong cây chính — dựng worktree rồi chạy lại; và **`git add` theo TÊN file**, không `-A`.

- **Re-ID dài hạn: cắt `boxes[:top_k]` chỉ phủ HÀNG TRÊN của khung — đo được, và đã sửa 30-11.**
  `candidate_boxes()` sinh ô **tỉ lệ trước, hàng sau**; đo trên frame 640×480, `stride_frac 0,5`,
  `top_k = 20`: vật **100×100** cho 348 ô nhưng `boxes[:20]` là **20/20 ô** cỡ 75×75 với `y2 ≤ 113`
  ⇒ phủ **3/9** ô lưới 3×3; vật **150×300** cho 78 ô và `boxes[:20]` **6/9** ô, **không** ô nào của
  tỉ lệ 1,0/1,5. Nay `appearance.spread_select()` bốc **3 lượt** (phủ Ô LƯỚI → phủ CỠ Ô → luân phiên
  theo VÙNG + ưu tiên cỡ ÍT DÙNG của vùng) và khử trùng theo ô; `k = obj_top_k = 20`, 3 tỉ lệ ⇒
  **9/9 ô lưới, phân bố theo cỡ 10/9/1** (cỡ đúng ở **8/9** ô). **Không** phải "mỗi cỡ phủ kín mọi
  ô": cùng vật ở 4 góc, IoU ô gần nhất là **0,54 / 0,29 / 0,34 / 0,25** (với một tỉ lệ: 0,38–0,46)
  ⇒ muốn trùng khít vật ở mọi vị trí phải tăng `obj_top_k` hoặc giảm `stride_frac` (đắt tuyến tính).
  Hệ quả khi đọc số: `cand_sinh_n`/`cand_n`/`cand_ncc_loai` **không so được** với artifact trước
  30-11 vì tập ô được chấm đã khác. `git_rev ee1fd0a` là mốc "trước", `5c2cccf` (worktree, chưa push)
  là "sau".

- **`ncc = -1` có BA nghĩa — cấm dùng cột `ncc` để suy "đường nào đang chạy".** `Step.ncc` là
  `best_ncc`, = −1 khi **không ứng viên nào qua cổng** (xảy ra ở CẢ nhánh prefilter và nhánh lưới);
  `-1` còn là sentinel "bộ sinh lưới không có điểm NCC" (`candidate_boxes()` gán cho mọi ô). Muốn biết
  nhánh nào đang chạy phải đọc **`cand_n` + `cand_ncc_loai`**: 274 dòng LOST của
  `data/tmp_testbinh/lt_base_metrics.csv` có `cand_n = 20` ở **260** dòng và `cand_ncc_loai = 0` ở
  **toàn bộ** ⇒ nhánh **prefilter**; nếu là nhánh lưới thì phải ra `cand_n = 0` + `cand_ncc_loai = 20`.
  Vì sentinel này, `accept_candidate` **bỏ qua** cổng NCC khi `ncc < 0` (bản cũ áp `-1.0 >= ncc_min`
  ⇒ cả nhánh dự phòng là code chết, đo 30-11 bằng test: `cand_sinh_n = 20` mà `cand_n = 0`), và
  `scripts/calibrate_reid.py` **bỏ** dòng `reacquired=1, ncc < 0` (nếu không, trục NCC của phép quét
  ngưỡng bị vô hiệu hoá đúng ở lớp sự kiện đó).

- **"Cos với bộ nhớ cuốn" KHÔNG phải "khớp danh tính" — muốn nói danh tính phải chấm với `NeoDanhTinh`.**
  `_obj_refs` là cửa sổ **8 frame** bị thay liên tục ⇒ cos cao chỉ nghĩa "giống frame gần nhất"; còn
  `NeoDanhTinh.thu()` **ngừng nạp khi đủ `max_anchors`** (khoá bằng `test_neo_khong_bi_ghi_de`) nên
  neo là 3–5 mẫu ĐẦU của phiên và không trôi theo vật. 30-11 đổi `ReIdSession._tin_cay_duoc` sang
  chấm `cos_voi_neo ≥ obj_threshold` (fallback bộ nhớ cuốn chỉ khi neo chưa đủ `MIN_ANCHORS`).
  **Giới hạn phải nói kèm:** neo bất biến ⇒ đổi sáng/đổi góc lớn làm cos tụt dưới ngưỡng và mốc
  tin cậy **đứng yên**; `trusted_center`/`vi_tri_tin_cay` hiện **chưa có người tiêu thụ** trong `src/`.
  Cái bẫy đã đo: `object_signature` chuẩn hoá theo ô nên **tịnh tiến cứng** của cùng vật gần như
  không đổi cos ⇒ test tổng hợp dịch chuyển ô KHÔNG tái lập được "trôi dần"; muốn tái lập phải có nền
  texture (review đo 5/10/20/40 px → 0,951/0,846/0,667/0,500 trên cảnh nền đổi).

- **Harness `scripts/benchmark_reid_longterm.py` (thuần CSV, không nạp model) — 3 luật đọc số.**
  (a) `--vang A:B` là **số FRAME**, được dịch sang chỉ số DÒNG bằng `frame_idx` (dòng bị bỏ publish
  trên đường `--smooth` là chuyện đã đo) và artifact tự khai `cua_so_theo`;
  (b) `cand_sinh_n_tb`/`cand_n_tb` tính **chỉ trên dòng CÓ số** (`cand_sinh_n_n`/`cand_n_n` đi kèm) —
  tính cả dòng trống là 0 cho ra `4,57` thay vì `20,00`;
  (c) `git_rev` trong artifact là của **cây chạy harness**, nên bảng before/after phải đọc
  `git_rev_csv`/`git_dirty_code_csv` lấy từ `<stem>_run_info.json` cạnh CSV; thiếu `run_info` thì ghi
  `None`, **không** bịa rev.

- **Chuỗi `nhan → xac_minh_truot` lặp N lần KHÔNG phải "cổng xác minh yếu" — hai cổng chấm hai LOẠI
  mặt nạ khác nhau với CÙNG một ngưỡng.** Đo 02-12 trên `data/clip_be2.mp4` (vật vắng 253–337, GT
  `docs/gt/vat_be_vaolai`): cổng NHẬN (`_match_object`) chấm descriptor **ô chữ nhật đặc**, cổng XÁC
  MINH (`_verify_ok`) chấm descriptor **mask SAM**, cả hai với `obj_threshold 0.75` ⇒ vùng nền cho
  `box_cos` **0,752–0,784** (qua cổng) và mask-cos **0,630–0,737** (trượt), ca ĐÚNG cho **0,908–0,939**;
  vòng lặp **đúng 3 bước**, lặp 24 lần (f265,268,…,334). Nay `_reacquire` chấm `_mask_cos` NGAY frame
  `engine.start()` (`accept_mask_check`, mặc định bật; **không** áp cho cue MẶT qua `kiem_mask=False`).
  Đo lại 2 lần/nhánh, `git_dirty_code=false` (`data/cong_nhan_mask_2026-12-02_metrics.json`): frame
  TRACKING có mask trong cửa sổ vắng **24 → 0**, `nhan` 26 → **2**, `xac_minh_truot` 24 → **0**,
  `mask_thap` **36**, `reacquired` **giữ nguyên [338, 344]**, **mIoU 0,7793 y nguyên từng frame**
  (7/11 frame GT). **Cái giá phải nói kèm — chi phí TĂNG, không phải trung tính:** số lần
  `engine.start()` **26 → 38 (+46 %)** và `cho_xac_nhan` 27 → 38, vì loại ngay ở cổng nhận thì
  `_confirm`/`_confirm_box` bị reset ⇒ frame sau lại là LOST và vòng FP quay **nhanh hơn** (mỗi vòng
  một `start()` **~70–95 ms** — ĐÍNH CHÍNH 02-12: số "210–280 ms" ở đây không tái lập được ở @192,
  xem bullet "chi phí của việc VỨT kết quả model"). Cổng chặn **VẼ mask sai**, không chặn vòng thử — nhưng chi phí đó **đã cắt
  còn 11 `start()`** bằng `DEFAULT_GOI_LAI_NGHI_BUOC` (bullet cuối §6), đừng trích "+46 %" như số hiện
  hành. `verify_frames` mất phần
  lớn sức phân biệt (cùng đại lượng, cùng ngưỡng, cách nhau 1 frame) — nhưng đó là **tuyến 2 cho
  drift**, ĐỪNG bỏ vì `xac_minh_truot = 0` trên một clip.
  `mask_thap` là giá trị `ly_do` MỚI: đừng cộng nó với `xac_minh_truot` (hai thời điểm khác nhau).
- **"Bộ nhớ âm theo vùng đã bị loại" là SAI trên clip này — ô nền có thể nằm TRỌN trong ô vật thật.**
  Đo cùng clip: 24 ô bị loại rất ổn định (IoU giữa chúng med **0,785**, tâm lệch med **8 px**), nhưng ô
  vật thật khi quay lại **f344** có IoU **0,5006** với một ô bị loại ⇒ ngưỡng chặn 0,5 sẽ chặn OAN vật
  thật (biên **0,0006**). Đừng làm "chặn theo vùng" mà chưa đo IoU với ca đúng.
- **`chai_vaolai` KHÔNG chứng minh recall của cổng nhận-chấm-mask**: `mask_thap = 0` (cổng bắn **0 lần**)
  ở cả 2 nhánh, `reacquired=[294]` cả 4 lần, `tren_chai` 206/217 như nhau ⇒ chỉ là kiểm **không hồi quy**.
- **Chi phí của việc VỨT kết quả model PHẢI vào `elapsed_ms`, và cột đó phải MỘT THANG cho mọi dòng
  LOST.** `metrics_logger.summary` chỉ đưa frame frozen vào `search_mean_ms` khi `latency_ms > 0` ⇒
  `_abandon_reacquire` trả `LostResult.elapsed_ms = 0.0` (dù vừa chạy `engine.start()` cho `mask_thap`
  hay vừa vứt `engine.process()` cho `xac_minh_truot`) làm **đúng những bước ĐẮT NHẤT bị loại khỏi
  thống kê**, còn `search_khong_do_n` đếm chúng là "không đo được". Đo 02-12 trên `clip_be2` (441
  frame, 2 lần, `git_rev ff3657c`, `git_dirty_code=false`, `loadavg_1m` 2,8–3,3; artifact
  `data/chi_phi_bi_vu_2026-12-02_metrics.json`, CSV đã commit + dựng lại bằng
  `scripts/gop_chi_phi_bi_vu.py`): một bước `mask_thap` tốn **123–140 ms** (median, n = 9/lần) so với
  **45–54 ms** của bước tìm lại thường ⇒ `search_mean_ms` **48,7–58,3 → 68,9–80,9** (+41–46 %), hành vi
  **y nguyên** (`mask_thap 9 · nghi 54 · cho_xac_nhan 12 · diem_thap 10 · nhan 2 · reacquired 2`).
  Ba luật đọc số: (a) **mốc là ĐẦU BƯỚC** (`self._t0_buoc`), không phải riêng `engine.start()` — bản
  đầu đo riêng nên dòng `mask_thap` hụt 31–45 % (review vòng 5 bắt; số 96,6/78,5 ms là của thang CŨ,
  đừng trộn); (b) **`search_mean_ms` trước/sau 02-12 KHÔNG so được** — dùng cột
  `search_mean_ms_dinh_nghia_cu` (suy từ chính CSV đó); (c) `[kết quả] mean/FPS` của `tools/run_live.py`
  (mọi frame) và `phuc_hoi_ms` của `scripts/benchmark_reid_longterm.py` **cũng dịch** theo, còn
  `summary.mean_latency_ms` thì KHÔNG (nó loại frozen).
  **ĐÍNH CHÍNH con số 210–280 ms** (AGENTS cũ + log 21-11 + 2 dòng log 02-12): `engine.start()` ở @192
  đo trực tiếp bằng `perf_counter` (2 khối × 6 mẫu, cây sạch) = **64,5–86,0 ms**; qua pipeline
  **75–97 ms** ở thang cũ, và **123–140 ms** cho TRỌN một bước `mask_thap` ⇒ con số 210–280 ms
  **không tái lập được** ở cấu hình demo (có thể của `image_size 320` hoặc lúc máy bận — §6 đã đo ms
  chênh 2–3× theo tải). Vì thế "−71 % số lần `start()`" là số **LẦN**; tính bằng ms thì cứu được
  **3,1–3,5 s/441 frame (~5 % tổng thời gian engine, không phải "~10 s")**. **Bài học kèm:** comment cũ
  ("vì KHÔNG gọi model") sống lâu hơn code — nhánh thêm sau vẫn gọi model rồi vứt; thêm một nhánh
  `return` sớm thì phải hỏi lại MỌI comment nói về chi phí của nhánh đó, kể cả comment ở module khác
  (`metrics_logger.FROZEN_STATES`/`is_frozen`/`summary` — cả ba đều nói ngược và phải sửa cùng lúc).
  Bằng chứng recall-khi-cổng-bắt là `clip_be2` f338/f344 (cổng bắn 36 lần, vẫn nhận đúng cả hai).
  **Có cờ để A/B, đừng dựng `git worktree` nữa:** `--reid-goi-lai-nghi-buoc 0` tái lập hành vi trước
  02-12 **trên cùng một cây** — đo 02-12 (`clip_be2`, 1 lần/cấu hình, `git_rev 1a36ed0`,
  `git_dirty_code=false`): `0` cho `mask_thap 36 / nghi 0 / cho_xac_nhan 38`, `6` cho
  **`9 / 54 / 12`**, `reacquired [338,344]` y nguyên ở cả hai ⇒ trùng khít bảng 2 lần/nhánh. `run_info`
  tự khai `reid_goi_lai_nghi_buoc` (giá trị HIỆU LỰC, `null` khi re-ID tắt) + `reid_ly_do_dem` (đếm
  theo từng `ly_do`; `{}` = đo được 0, `null` = chưa đo). **`reid_ly_do_dem` KHÔNG bằng số dòng CSV:**
  đường **headless** lệch **−1** vì dòng ĐẦU là frame CHỌN Ô (`engine.start()`), có dòng CSV mà không
  qua `ReIdSession.step()` (đo: `""` 353 vs 354 ở cả hai lần); đường `--smooth` thì dòng đó **cũng**
  đi qua `step()` ⇒ offset = **−1 + số lần vòng vẽ bỏ publish** (có thể 0 hoặc dương) — **đừng** coi
  "−1" là bất biến. Khoá `""` = **"không có lý do"**, KHÔNG phải "frame tracking": gồm cả **frame đầu
  của mỗi chuỗi LOST** (đo trên `clip_be2`: `frame_idx` 253 và 342) ⇒ lọc `ly_do==""` để suy "số frame
  đã đi qua vòng tìm lại" thì hụt đúng số chuỗi LOST. **Đừng** lấy bộ đếm làm mẫu số recall. Đường
  **web** chỉ chuyển `--reid` + `--reid-cue` qua allowlist (`src/worker/command.py:91-95`) ⇒ từ web
  cổng nghỉ **luôn** dùng mặc định; `--reid-goi-lai-nghi-buoc` là núm re-ID **duy nhất** chưa có khoá
  YAML (`config.py`/`_cfg_tu_cli`) ⇒ chưa đặt được từ `--config` (ticket, không chặn merge).
- **Provenance tự làm mờ chính nó: `git status --porcelain` trên `/mnt/d` mất 8,7–9,7 s.**
  Đo 02-12: repo có **154** mục untracked (nhiều thư mục frame mask) ⇒ trần `timeout=10` cũ **sát đúng
  số đo**, nên **cùng một cây** mà lần chạy 1 ghi `git_dirty_code: null`, lần chạy 2 ghi `false` — đúng
  loại provenance "khi có khi không" mà `run_info` sinh ra để chống (và `null` đọc như "không phải
  repo"). Nay `_GIT_STATUS_TIMEOUT_S = 60`, test khoá "trần ≥ 30" (diễn tập ĐỎ ở 10 và 1) + "hết giờ
  vẫn trả `(None, None)`, không ném". **Và `_write_run_info` phải gọi `git status` ĐÚNG MỘT lần** cho
  cả cặp: bản đầu gọi `_git_dirty()` **hai** lần ⇒ trần 60 s thành **120 s** ngay trên đường `finally`
  trước khi đóng file ghi (ca 21-11 đã mất cả `run_info` lẫn H.264 vì moov box chưa ghi), và hai lần
  gọi có thể ra cặp KHÔNG NHẤT QUÁN `(True, None)` — trạng thái không có trong hợp đồng `(None, None)`
  (review vòng 4 bắt; test `TestWriteRunInfoGitDirty` + diễn tập ĐỎ: gọi 2 lần, và đảo 2 khoá).
  Kèm: `.git/index.lock` **cũ từ 01-12** làm `git commit` fail giữa
  phiên — gặp thì `ls -la .git/index.lock`, kiểm `ps aux | grep "[g]it "`, rồi xoá (file 0 byte, không
  tiến trình nào giữ).
  **Và `git status` đọc ở CUỐI lượt ⇒ đừng sửa file nào trong lúc đo** (đo 03-12: 2/3 lượt A/B ra
  `git_dirty_code = true` chỉ vì tôi vừa commit vừa sửa `AGENTS.md` trong lúc lượt chạy; lượt thứ ba
  chạy trên cây yên → `false` và **số trùng khít**, nên "bẩn" ở đây là lỗi THAO TÁC, không phải số sai).
  `.scratch/` và `data/` **đã** được bỏ qua (`src/provenance.BO_QUA`) nên ticket/CSV đang ghi không làm
  bẩn — chỉ file được track mới đếm.
- **`_mask_cos` phải trả `None` khi cos KHÔNG HỮU HẠN**: mask 1 px làm `np.cov(ddof=0)` ra **NaN**, và
  `nan < ngưỡng` = `False` ⇒ cổng sẽ **nhận bừa** (bản đầu tiên bị đúng lỗi này). Chỗ guard CÓ tác dụng
  là `_mask_cos`/`_verify_ok`, nên test phải assert **ở đó** (`_mask_cos(...) is None`,
  `_last_verify_cos is None`): chỉ kiểm qua đường nhận thì đột biến bỏ `math.isfinite` vẫn **xanh**
  (đã đo — review vòng 2). `verify_cos` ghi `"nan"` vào CSV cũng bị pandas đọc thành NA ⇒ lẫn với
  "chưa chấm".
- **Dựng `git worktree` "trước" để A/B: 2 bẫy đã sập.** (a) chạy `python /mnt/d/DOAN-NAB/tools/run_live.py`
  từ trong worktree vẫn import `src/` của **cây chính** (script thêm REPO_ROOT *của nó* vào `sys.path`)
  ⇒ hai nhánh ra số **y hệt** và bạn tưởng "không khác gì"; phải `cd <worktree> && <venv>/bin/python
  tools/run_live.py` (đường dẫn **tương đối**). (b) `data/` trong worktree là thư mục THẬT (có file
  track) nên `ln -s` cả `data` bị bỏ qua ⇒ phải symlink từng mục (`data/tmp_testbinh`,
  `data/clip_be2.mp4`). Kiểm bằng `git_rev` trong `<csv>_run_info.json` **của từng lần chạy**, đừng tin
  nhãn thư mục.

- **Nghỉ dò lại sau khi cổng NHẬN loại: −71 % `engine.start()`, `reacquired`/mIoU KHÔNG đổi — nhưng
  biên của ca đúng chỉ 1 BƯỚC.** Đo 02-12 (2 lần/nhánh, nhánh TRƯỚC = worktree `853e220`, SAU = `0505313`,
  `git_dirty_code=false`, artifact `data/nghi_goi_lai_2026-12-02_metrics.json`), `clip_be2` 441 frame,
  @192, `--reid --reid-cue object`: `mask_thap` **36 → 9**, `engine_start` (ước = `mask_thap + nhan`)
  **38 → 11**, `cho_xac_nhan` 38 → 12, `nghi_goi_lai` 0 → **54**, `reacquired` **`[338, 344]` y nguyên**,
  mIoU **0,7793 y nguyên từng frame**, frame tracking có mask trong cửa sổ vắng **0 ở cả hai nhánh**
  (việc CHẶN đã làm ở commit trước — đừng đọc artifact này thành "chặn được mask sai"). Chu kỳ bị loại
  **2 → 8 bước = `DEFAULT_GOI_LAI_NGHI_BUOC` (6) + `reacquire_confirm` (2)**; muốn đọc "bao lâu mới dò
  lại" thì cộng hai số đó, đừng chỉ đọc hằng số. (Cẩn thận: khoảng cách `mask_thap` của nhánh TRƯỚC là
  `[3,2,2,…,2]` — số **3 duy nhất** ở f265→f268 là do **một frame `hinh_hoc` ở f266** chen vào, KHÔNG
  phải chu kỳ; đọc `max(gap)` rồi gọi là "chu kỳ cũ = 3" là sai, review vòng 3 bắt đúng.) **Cái giá
  phải nói kèm:** ca đúng `f338` cách lần bị loại CUỐI `f329` đúng **9 bước > 8** ⇒ lần này không trễ,
  **biên đúng 1 bước** (sàn lý thuyết là 8 vì f337 là `cho_xac_nhan` thứ hai — box nhảy > IoU 0,3 so
  với f336); vật quay lại sớm hơn cửa sổ sẽ nhận lại **trễ tới `N + reacquire_confirm − 1` = 7 bước**
  (~1,1 s ở 6,3 bước/s) — repo **CHƯA có ca thật** đó, cấm phát biểu "không mất recall" chung chung.
  `ly_do = nghi_goi_lai` nghĩa "**CHƯA THỬ**", KHÔNG
  phải "đã thử mà không thấy vật" ⇒ đừng đếm nó vào mẫu số recall. Cổng đặt **SAU** cue MẶT + detector,
  **TRƯỚC** cue vật thể (dời lên trước cue MẶT sẽ khoá luôn khả năng nhận lại bằng khuôn mặt — có test
  khoá chỗ đặt), và **chỉ arm khi lỗi đến từ cue VẬT THỂ** (`nguon="object"`): arm cho cả detector thì
  detector (`detector_every` 3 bước) tự tái-arm trước khi bộ đếm về 0 ⇒ cue vật thể **bị bỏ đói** (đo
  review vòng 3: `_match_object` 59 → 2 lần / 60 bước) — đó là lý do `_reacquire(..., nguon=…)` tồn tại,
  đừng bỏ tham số đó khi thêm cue mới. `goi_lai_nghi_buoc = 0` = tái lập hành vi trước 02-12.
  `chai_vaolai` 2 lần: `mask_thap = 0`, `reacquired = [294]`, `tren_chai 206/206`, ô phủ mặt 0/196 ⇒ chỉ
  là kiểm **không hồi quy**.
- **Cổng nghỉ KHÔNG hoàn toàn "không đổi gì khác" — nó tiêu ngân sách bán kính tìm (ĐÃ CÓ SỐ + A/B
  03-12).** `_lost_age` vẫn `+1` ở mọi bước nghỉ, mà `_filter_by_radius` dùng `_lost_age > search_grow_frames`
  (12) để mở toàn khung. Số của cơ chế (ô 100 px, `search_grow_step` 0,25):
  arm ở `age 2` (sớm nhất có thể) ⇒ lần dò ĐẦU ở **age 9 / bán kính 275 px (2,75×)**, và số **lần ARM**
  còn nằm trong dải hẹp (`age ≤ 12`) là **2** (age 2, 10) thay vì **6** (age 2, 4, …, 12) khi không nghỉ
  ⇒ 275 px nuốt trọn cú nhảy **216 px** và **93 %** cú **295 px** mà dải hẹp sinh ra để chặn ⇒ **đừng
  nói "chỉ đổi chi phí"**. (Đếm **lần ARM**, KHÔNG đếm "số frame chấm ứng viên": cách sau phụ thuộc mốc
  bắt đầu nên hai cột dễ thành hai thước đo — review vòng 8 bắt đúng.)
  **Tiền đề phải nêu, không được bỏ:** arm sớm nhất là `age 2`, KHÔNG phải age 1 (`reacquire_confirm = 2`,
  `test_tien_de_arm_som_nhat_la_age_2`); nếu ai hạ nó xuống 1 thì bảng phải tính lại.
  **A/B trên `clip_be2` (2 lần, `git_rev ed920c7`, `git_dirty_code=false`,
  `data/ab_nghi_ban_kinh_2026-12-03_lan{6,0}_metrics.csv`):** tuổi `_lost_age` tại mỗi lần ARM **bị
  `mask_thap`** là **12, 20, 28, …, 76** (nghỉ 6) và **12, 15, 17, …, 83** (nghỉ 0). **Cẩn thận
  off-by-one:** tuổi phải tính `i − j` (dòng `state = lost` ĐẦU TIÊN là bước TRACKING vừa phát hiện mất
  dấu, KHÔNG phải bước LOST) — bản đầu tôi tính `i − j + 1` và công bố 13/21/… (sai 1, tự bắt khi kiểm
  lại). Với các arm **bị loại** đó: lần dò kế tiếp ở tuổi **13** (nghỉ 0) hoặc **19** (nghỉ 6), cả hai
  **> 12** ⇒ `_filter_by_radius` trả nguyên `pairs` ở **CẢ HAI nhánh** (không phụ thuộc `base`).
  **NHƯNG đừng phổ quát hoá thành "mọi lần arm"** (review vòng 8 bắt): `clip_be2` có **f344 = arm THÀNH
  CÔNG ở `age 2`**, tức nằm trong dải hẹp, mà hai nhánh vẫn trùng nhau — vì arm thành công ở **f338** đã
  reset `_nghi_goi_lai = 0` ⇒ **không bước nghỉ nào bị tiêu**, không phải vì ngân sách bán kính. Đó là
  ca **gần phân biệt** duy nhất trong dữ liệu.
  Kết quả: `reacquired` **y nguyên `[338, 344]`**, `diem_thap 10 = 10`, `nhan 2 = 2`, trong khi số lần
  arm **9 vs 36 (4×)** và `cho_xac_nhan` **12 vs 38**. Cái giá THẬT (không nói "chỉ 4×"): tổng thời gian
  clip **39 360 → 47 450 ms (+21 %)**, riêng cửa sổ LOST 253–344 **3,2×**. ⇒ Trên clip này câu hỏi ngân
  sách **không phân biệt được**, và đó là lý do **GIỮ nguyên hành vi** (`_lost_age` đếm theo FRAME, đúng
  tên + docstring `_filter_by_radius`); lật sang đếm-SỐ-LẦN-DÒ là đổi chất lượng bám mà repo chưa có ca
  phân biệt được (3/107 CSV đã track có `nghi_goi_lai`, 2 phiên/2 rev).
  Khoá bằng `tests/test_reid.py::TestNganSachBanKinhTrongLucNghi` (**4 test**; 5 diễn tập ĐỎ: chèn
  `_lost_age -= 1` vào nhánh nghỉ ⇒ 1, `search_grow_step` 0,25→0,5 ⇒ 1, `search_grow_frames` 12→10 ⇒ 1,
  bỏ clamp đường chéo ⇒ 1, `DEFAULT_REACQUIRE_CONFIRM` 2→1 ⇒ 1). Muốn lật quyết định thì phải có clip
mất-dấu-NGẮN **+ arm bên trong dải hẹp** + vật mồi (ticket `.scratch/nghi-goi-lai/ticket-tieu-ban-kinh-tim.md`).
  Kèm 3 đính chính công thức (đều đã sửa): docstring cũ ghi "nở 0,5×/frame" — hằng số là **0,25** (age 12
  ⇒ 3,5×, không phải 6,25×); `src/reid.py:76` + `src/config.py:74` thiếu `− 1`; và `0,75 ×` là **bán kính**
  (hộp tìm rộng gấp đôi), không phải "vùng tìm rộng 0,75×".

- **Diễn tập đột biến: backup PHẢI nằm trong repo, và phải checksum sau khi khôi phục.** `/tmp` của Git
  Bash trên Windows **không** phải `/tmp` của WSL ⇒ `cp /tmp/x.py src/y.py` trong WSL thất bại **âm
  thầm**, file tích luỹ đột biến qua từng vòng, và một diễn tập "ĐỎ" tiếp theo lại **xanh** vì đột biến
  của chính nó đã bị đột biến trước che mất (gặp thật 02-12: 3/4 diễn tập ĐỎ, lần 4 xanh giả). Quy tắc:
  `cp src/x.py .scratch/x.goc.py` → mỗi vòng `cp` lại từ bản gốc → cuối cùng `md5sum src/x.py
  .scratch/x.goc.py` phải **trùng**, rồi mới chạy lại test để xác nhận xanh.

- **Ba mẫu số của "FPS/độ trễ" không được trộn, và mọi số đo thời lượng ĐI VÀO CSV/`*_metrics.json`
  của phiên live phải dùng `perf_counter()`.** Vá 02-12 (P3 ngay sau đơn vị "chi phí bị vứt") + sửa
  theo review vòng 6, cả ba đều có triệu chứng đo được:
  (a) `Visualizer.consume` VÀ `SessionSummary.note` nay CHỈ ghi mẫu khi `elapsed_ms > 0`. Đo trên CSV
  đã commit (`data/chi_phi_bi_vu_2026-12-02_lan1_metrics.csv`: 441 dòng, **54 mẫu 0** = 54 bước
  `nghi_goi_lai`): cửa sổ 30 mẫu kiểu cũ đạt **52,07 FPS**, lọc mẫu 0 còn **12,73 FPS** (lan2:
  **60,30 → 14,69**) — đó là FPS GIẢ đúng lúc hệ đang MẤT DẤU (bẫy "0 ≠ đo được 0"). Ngược lại bước
  `mask_thap` (**median 123–140 ms**) VẪN vào cửa sổ: HUD tụt lúc dò lại là trung thực. Đừng "sửa"
  bằng cách truyền `state` vào visualizer — đường `--no-reid` không có state nào
  (`src/smooth_display.py:169`, `InferenceWorker.__init__`), và bẫy thật nằm ở chiều ngược lại.
  **Ba đại lượng, ba tên — đừng trộn mẫu:** HUD/`SessionSummary` = mọi bước ĐO ĐƯỢC;
  `metrics_logger.mean_latency_ms` = chỉ frame `tracking`; `search_mean_ms` = chỉ frame đóng băng
  (nay gồm cả bước bị vứt).
  (b) `src/tracker_engine.py` đo `elapsed_ms`/`pre_ms` bằng `time.time()` ⇒ đồng hồ hệ thống nhảy
  (NTP/đổi giờ/VM suspend) làm một frame 90 ms ra **3 600 000 ms**, mà số đó đi vào CSV, `run_info`,
  HUD và ngưỡng watchdog `max(15 s, 4 × vos_ms)`. Nay cả 4 phép đo dùng `perf_counter()`; khoá bằng
  test dùng **đồng hồ giả** nhảy 1 h mỗi lần đọc — và `monotonic()` trong đồng hồ giả **cũng phải
  nhảy**, nếu không đột biến `perf_counter → monotonic` SỐNG SÓT (bản đầu đã bị đúng lỗi đó, review
  vòng 6 P3). Còn `time.time()` hợp lệ ở `src/api/adapters/worker_source.py` (timestamp/deadline/so
  với `st_mtime`). **Nợ cũ NAY ĐÃ ĐÓNG (03-12):** `scripts/build_verifier_dataset.py` +
  `scripts/train_verifier.py` từng ghi `"giay": time.time() - t0` vào `data/verifier_*_metrics.json`;
  nay cả hai dùng `perf_counter()`, khoá bằng
  `tests/test_verifier_dataset.py::TestGiayDoBangDongHoDonDieu` (2 test **HÀNH VI**: đồng hồ giả cho
  `time()`/`monotonic()` nhảy 1 h mỗi lần đọc, còn `perf_counter` là **sentinel** nhảy 0,25 s mỗi lần
  đọc ⇒ `giay` phải bằng đúng 0,2 và phải đọc `perf_counter` **đúng 2 lần**; 5 diễn tập ĐỎ D11–D15 gồm
  ca **nửa vời** "chỉ đổi `t0`" cho `giay` ÂM, cộng ca hard-code `giay = 0.0`). **Kiểm cả repo cùng ngày:** `git grep -n 'time\.time()' 43e0e4b -- src scripts
  tools` = **46 dòng** nhưng chỉ **44 lời gọi** — 1 dòng là comment (`tracker_engine.py:349`), 1 là chuỗi
  cảnh báo (`gop_chi_phi_bi_vu.py:162`); bản sửa bỏ **4** lời gọi ⇒ còn **40**. Phép cộng phải khớp:
  **4** đo thời lượng ĐI VÀO ARTIFACT (2 file verifier — ĐÃ sửa) + **6** timestamp/deadline
  (`worker_source.py`: ts của `confirm.json`, 2 vòng deadline, `time.time() - st_mtime` — phép này **phải**
  wall-clock) + **11** deadline loop của script đo (`measure_live_relay.py` 6, `measure_watchdog.py` 4,
  `run_live.py:83` `updated_at`) + **23** CLI chỉ `print` (`benchmark_sam2_realtime.py` 9,
  `probe_cam_fps.py` 3, `run_samurai_demo_cpu.py` 3, `make_pseudo_masks.py` 2, `sweep_motion_memory.py` 2,
  `check_video_source.py` 2, `demo_tracker_frames.py` 2). Ba nhóm sau **đã kiểm là đúng loại**: phần đo
  thời lượng **đi vào artifact** của 3 script đo (`measure_live_relay`, `measure_watchdog`) và của
  `make_pseudo_masks.py` (`giay_tong`/`ms_moi_mask`) đã dùng `perf_counter`; 23 chỗ còn lại là `print`
  ra màn hình ⇒ **không cùng loại nợ**, nhưng đừng trích "số giây" in ra từ các CLI đó như số đo đơn
  điệu. **Đừng nói "repo chốt `perf_counter`" cho MỌI số đo**: `src/` dùng `time.monotonic()` ở ~20 chỗ
  (`source_probe.py:248`, `smooth_display.py:773`, `api/live.py:361`, `api/adapters/opencv_source.py:153`,
  `visualizer.py:590`…) — `monotonic` cũng **đơn điệu** nên không cùng lỗi; câu đúng phải là "**hai
  script verifier** (số đi vào artifact) dùng `perf_counter`". **Artifact cũ:**
  `data/verifier*_metrics.json` = **6** file (26-11) nhưng chỉ **4** có khoá `giay` (`metrics`, `baseline`,
  `chiaphien`, `phien`; `loao_ngay`/`loao_phien` **không** có) và cả 4 sinh **trước** bản sửa ⇒ `giay` của
  chúng là số của đồng hồ KHÔNG đơn điệu, chỉ dùng làm số tham khảo. **AUC của bộ kiểm nay đã có 3 dòng
  `REGISTRY` + cột CẤM-trích (03-12)** — nhưng `0,7596` **không tái lập được bằng `lenh` trần trong
  artifact**: `data/verifier/manifest.jsonl` trên đĩa **nay** là bản chia NGÀY (val 124 / **0 âm** ⇒
  `kiem_tra_so` chặn). Muốn tái lập phải build `--chia-theo phien` (vân tay `6aee56341fea22ea`) rồi
  train; xem ticket provenance của dataset verifier (`.scratch/verifier/`).
  (c) Artifact mới PHẢI có dòng trong `REGISTRY` của `scripts/so_lieu_bao_cao.py`: bảng
  `docs/so-lieu-bao-cao.md` là chỗ duy nhất có cột "CẤM trích thành", thiếu dòng = con số vào báo cáo
  mà không kèm cảnh báo. **Giới hạn phải nói đúng:** `test_doc_da_commit_khop_artifact` chỉ khoá
  *doc ↔ REGISTRY* (đỏ khi thêm dòng mà không sinh lại doc) — **KHÔNG** có test nào khoá *độ phủ*
  ("artifact mới phải có dòng"); repo đang có 180 `data/*_metrics.json` mà `REGISTRY` **38** dòng chỉ trỏ
  **25** artifact khác nhau (độ phủ **13,9 %**) — đừng đọc "37" thành "37 artifact". Tương
  tự, `tests/test_chi_phi_bi_vu.py` nay so **TOÀN BỘ payload** (bản đầu chỉ so `chi_tiet`/`tom_tat`
  ⇒ câu `canh_bao` nói "engine đo bằng `time.time()`" sống sót qua commit đổi sang `perf_counter`
  mà test vẫn xanh — đúng bài học "test khoá hai khoá thì phần còn lại trôi").
- **AUC của bộ kiểm `verifier` phải đọc kèm CÁCH CHIA — `baseline` và `chiaphien` là CÙNG một partition
  (đã chốt 03-12, ticket "AUC trùng khít" ĐÓNG).** Bằng chứng TRỰC TIẾP, không cần suy luận: artifact
  `data/verifier_metrics.json` (build dataset **14:01**, `fe68b0a`) đã ghi
  `theo_split_va_nhan = {val/0: 57, val/1: 574}` ⇒ dataset mà `verifier_baseline` train 2 phút sau **đã**
  là chia-theo-**phiên**; tính lại bằng **chính** `nhom_cua()`/`tach()` cũng ra val = **631 mẫu / 57 âm /
  574 dương / 6 phiên**, khớp từng bộ ba `(n, âm, dương)` **theo từng phiên** với `val_auc_theo_phien`.
  ⇒ `val_auc` trùng khít `[0,789, 0,6987, 0,7912]` **không phải bug, không phải hai giao thức**: cờ
  `--chia-theo` (mặc định `ngay`) chỉ được thêm ở **`eae5def` (26-11 15:44)** — sau `fe68b0a` (14:00) ⇒
  `verifier_chiaphien` (18:52) chỉ truyền tường minh cái mặc định cũ. **Đừng ghi `1301a29`** (18:34): commit
  đó chỉ sửa `train_verifier.py`, `git log -S"chia-theo"` mới ra `eae5def`.
  Partition là hàm thuần theo **tên**, nhưng **số mẫu** (631/57/574) cần `data/verifier/manifest.jsonl` —
  file **không commit** (`.gitignore`) ⇒ clone sạch không tự đếm lại được, phải đọc `so_mau` trong artifact.
  Cách chia theo **NGÀY** ở `ti_le_val 0,25` cho val = **124 mẫu / 0 âm** ⇒ **AUC không định nghĩa được**
  (≠ "chưa đo"), nên số "cách ly cảnh" phải lấy từ `--loao`: `loao_ngay` **0,5846** chỉ trên **3/9 ngày**
  chấm được (6 ngày 0 mẫu âm; 3 ngày đó cùng một phòng ⇒ vẫn cận trên), `loao_phien` **0,7391** trên 10
  phiên (**9/10** phiên còn phiên cùng ngày ở train; `demoip_1123-162154` là phiên duy nhất của ngày
  `1123` nên không rò). Hai số LOAO là **trung bình CỘNG theo nhóm**, **không** trọng số theo mẫu (trọng
  số theo mẫu: 0,6105 — chi tiết ở log 26-11). Ba dòng `REGISTRY` + cột CẤM-trích đã có trong
  `docs/so-lieu-bao-cao.md` (03-12) ⇒ **cấm** trích `0,7596` thành "hệ bám đúng 76 %" (bộ phân loại trên
  ảnh crop, nhãn **1 người**, val cùng ngày với train).
  `so_lan_chay` của `loao_phien` = **30 = 10 nhóm × 3 seed**, **không** phải số phiên (31) — đừng "truy
  nguyên lệch 1": log 26-11 đã ghi đúng "10 phiên, 30 lần chạy".
  **Tái lập `0,7596` ĐÃ kiểm bằng MÁY (03-12, `git_rev 8ae46da`, `git_dirty_code = false`)** — không suy từ
  số cũ: `build_verifier_dataset.py --out data/verifier_phien_rebuild --chia-theo phien` (vân tay
  `6aee56341fea22ea`, 68,5 s) → `train_verifier.py --manifest … --goc …` (135,3 s) ra `val_auc`
  `[0,789, 0,6987, 0,7912]` **trùng khít** (`data/verifier_{phien,chiaphien}_rebuild_metrics.json`).
  `data/verifier_ngay_rebuild_metrics.json` chứng minh điều ngược lại bằng số: `theo_split_va_nhan`
  **thiếu hẳn khoá `val/0`** (val **124 mẫu / 0 âm**) và vân tay `f6a6839a17deb27f` **trùng** `.dau_van_tay`
  trong `data/verifier/` ⇒ cây ảnh trên đĩa là bản chia-**NGÀY** của lần build 26-11 **18:38 không log** ⇒
  `lenh` trần của `verifier_baseline` (mặc định trỏ vào đó) **không** tái lập được; muốn tái lập phải dùng
  đúng hai artifact `*_rebuild`. Từ 03-12 artifact train **tự khai dữ liệu ĐÃ ĐỌC**:
  `dataset.manifest_sha256` (`9e9f1ee0…`), `so_dong_doc_duoc`, `split_nhom` (tên nhóm từng split ⇒ phân biệt
  chia-ngày vs chia-phiên **bằng số**) và `tham_so_hieu_luc` (tham số ĐÃ PHÂN GIẢI kể cả mặc định —
  `lenh = sys.argv` không có nó, đúng gốc của ticket provenance).

- **`git_dirty_code` từ 03-12 theo MỘT định nghĩa: `src/provenance.la_code_ban` (`BO_QUA = data/ + .scratch/`).**
  Hai script verifier từng tự loại `data/` bằng pathspec `':!data'` nên `.scratch/` bị tính là **code bẩn**:
  cùng một cây, `measure_watchdog.py` ghi `false` còn `build_verifier_dataset.py`/`train_verifier.py` ghi
  `true` ⇒ artifact verifier tự làm mờ provenance của chính nó. **Hệ quả khi đọc số CŨ:** artifact sinh
  trước 03-12 có `git_dirty_code = true` **có thể chỉ vì** `.scratch/` bẩn (ticket, probe script) — đừng
  kết luận "số không tái lập được" từ cờ đó; kiểm `git_rev` + vân tay/`manifest_sha256` thay vì tin cờ.
  Kèm: mỗi script nay gọi `git status` **đúng một lần** cho cả cặp (8,7–9,7 s mỗi lần trên `/mnt/d`, và hai
  lần gọi có thể ra cặp không nhất quán) và payload có `git_dirty_bo_qua` để người đọc biết vùng bỏ qua.

---

## 7. Các repo/model tham khảo

- SAM 2: https://github.com/facebookresearch/sam2
- SAMURAI: https://github.com/yangchris11/samurai
- XMem: https://github.com/hkchengrex/XMem

Cài đặt/cơ chế hydra `model_cfg` của SAMURAI trong repo này: `docs/samurai-setup.md` (cài từ clone mới: `README.md` mục 1).

---

## 7b. Quy trình Git — 1 nhánh/nhiệm vụ, vào `main` qua PR

**Quy ước đầy đủ: `docs/quy-trinh-git.md`** (đọc trước khi bắt đầu phiên làm việc).

- **Không commit thẳng lên `main`.** Mỗi nhiệm vụ = 1 nhánh ngắn hạn (`feat/…`, `fix/…`, `docs/…`,
  `chore/…`) rẽ từ `origin/main`, rebase trước khi push, mở **PR** để người phụ trách review + merge.
- **Hạn chế conflict:** không sửa cùng lúc các file "nóng" (`run`, `AGENTS.md`, `README.md`,
  `requirements.txt`, `tests/conftest.py`, `web/package-lock.json`); thêm mục mới vào **cuối** file;
  logic mới đặt trong **module mới** thay vì nhồi vào file lớn; **không reformat** file không liên quan;
  PR < ~400 dòng diff.
- **Tag:** chỉ tag mốc "demo chạy được", tối đa **2 tag sống** (CLI + web). Tag cũ bị thay thế thì xoá.
- **Nhánh nháp:** tối đa một nhánh `demoip`; mỗi lần làm việc phải rebase lên `origin/main`,
  không merge ngược `main` vào nháp.

## 8. Agent skills

### Issue tracker

Issues/spec/tickets lưu cục bộ dạng markdown trong `.scratch/<feature>/`. Xem `docs/agents/issue-tracker.md`.

### Triage labels

Dùng 5 nhãn mặc định: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. Xem `docs/agents/triage-labels.md`.

### Domain docs

Single-context: một `GLOSSARY.md` + `docs/adr/` ở root. Xem `docs/agents/domain.md`.

---

## 9. Hai quy trình BẮT BUỘC: review độc lập & plan 3 ý kiến

> Hai bước này là **điều kiện hoàn thành**, không phải "nên làm". Thiếu bước nào thì việc đó coi như
> chưa xong — kể cả khi test đã xanh.

### 9.1. Review độc lập sau mỗi vấn đề (trước khi merge)

**Khi nào:** mọi thay đổi chạm code/docs, ngay sau khi `./run lint` + `./run test` xanh và **trước**
khi mở/merge PR. Không review thì không merge (kể cả khi tự merge).

**Ai review:** một agent **độc lập** với agent đã viết code — dùng tool `task` với `agent_type:
reviewer` (không có `reviewer` thì `general` với prompt "chỉ đọc, không sửa"). Cấm tự review bằng
chính phiên đã code rồi coi là đã review.

**Prompt review phải có:** `parent_context` (kiến trúc, ADR liên quan, số đo đã có, trạng thái
lint/test) + `proposed_changes` (danh sách thay đổi kèm tiêu chí nghiệm thu) + phạm vi (commit/PR).
Yêu cầu đầu ra: bảng `[P0 chặn merge | P1 sửa sớm | P2 nên sửa | P3 góp ý] · file:line · bằng chứng ·
cách sửa + test nên thêm`, và **được phép nói "đã kiểm, không phải lỗi"**.

**Xử lý kết quả:**
- **P0**: sửa ngay trong cùng PR, thêm test bắt hồi quy, chạy lại review phần vừa sửa.
- **P1**: sửa ngay nếu ≤ 1 giờ, không thì tạo ticket (`.scratch/<feature>/`) và ghi vào log.
- **P2/P3**: tạo ticket hoặc ghi vào mục "Next steps" của log — **không im lặng bỏ qua**.
- Ghi vào log ngày: ai review, phát hiện gì, đã sửa gì, còn nợ gì (kèm id ticket).

### 9.2. Lập plan bằng 3 ý kiến tranh luận (trước khi làm việc lớn)

**Khi nào:** việc ước lượng > ~4 giờ, hoặc đổi kiến trúc / model / thuật toán / hợp đồng API;
hoặc khi hai phương án đều "có lý" và chọn sai sẽ tốn ≥ 1 ngày.

**Cách làm (2 vòng, không gộp):**
1. **Vòng 1 — độc lập:** gọi **3 agent song song**, mỗi agent một **góc nhìn khác nhau** và **không**
   biết đề xuất của nhau. Ba góc nhìn mặc định:
   - **Chất lượng & số đo** (tracking có thật sự tốt hơn? đo bằng gì?),
   - **Sản phẩm & bằng chứng bảo vệ** (demo/báo cáo/hội đồng cần gì?),
   - **Độ bền & hiệu năng** (race condition, tái lập số đo, test bắt hồi quy).
   Mỗi agent phải trả: bảng `[việc | mục tiêu đo được | cách làm (file/hàm) | nghiệm thu CÓ SỐ | giờ |
   rủi ro]`, **việc KHÔNG nên làm**, và "nếu chỉ chọn 1 việc".
2. **Vòng 2 — phản biện:** gửi cho **cả 3** agent bản tóm tắt của cả 3 đề xuất, yêu cầu: chỉ ra chỗ
   sai/thiếu của hai người kia, chỗ nào mình đổi ý, và **1 phương án hợp nhất**. Đây là bước tạo ra
   tranh luận thật — không được bỏ để tiết kiệm thời gian.
3. **Chốt:** người cha (agent chính) quyết định, nêu rõ **vì sao chọn**, **vì sao bác** phương án
   còn lại (kèm số đo nếu có), và **tiêu chí nghiệm thu có số**.
4. **Lưu:** `docs/plan/DD-MM-YYYY-<slug>.md` theo `docs/plan/_template.md`, gồm cả **điểm tranh chấp**
   và **phương án bị bác kèm lý do** — để sau này không mở lại việc đã bác.

### 9.3. Nếu tool agent báo lỗi

- `Declared subagent skill(s) not found: <tên>` ⇒ frontmatter của agent (trong
  `~/.pi/agent/npm/node_modules/@heyhuynhgiabuu/pi-task/agents/*.md`) khai báo skill **không tồn tại
  trên máy này**. Sửa mapping sang skill đang có (`code-review`, `codebase-design`, `tdd`,
  `verification-before-completion`, `memory`…) hoặc tạm dùng `agent_type: general` với prompt
  "chỉ đọc". **Không được bỏ qua bước review/plan vì lỗi tool.**
- Lỗi backend (`Failed to create herdr execution pane…`) ⇒ thử lại hoặc đổi `agent_type`; ghi lại
  vào log nếu lặp lại nhiều lần.

### 9.4. Checklist kết thúc phiên (đủ mới được báo "xong")

- [ ] `./run lint` xanh
- [ ] `./run test` xanh (và `./run webtest` + `npm run build` + `./run e2e` nếu đụng `web/`)
- [ ] Review độc lập đã chạy (mục 9.1), P0 = 0, P1 có chủ
- [ ] CI GitHub xanh trước khi merge
- [ ] Log `docs/task/…` có kết quả review + quyết định plan
- [ ] Số liệu trong log/README lấy từ file CSV/status.json thật, ghi rõ môi trường đo
- **Cổng "nghi đổi đối tượng" phải CÓ NHỚ, và `track_cos` KHÔNG phân biệt được vùng sai cùng tông.**
  Đo 21-11 (phiên `demoip_1121-121732`): cổng nhảy báo ĐÚNG ở f178 (bám sang **cửa/tường be cùng tông** với
  điện thoại be) nhưng sau cú nhảy chuyển động lại mượt ⇒ cổng **không báo lại**, hệ vẽ mask SAI **65
  frame**. Mask-cos của vùng sai = **0,752–0,989** (median 0,854) so với ca đúng **0,905** ⇒ **không tồn tại
  θ tách được** (0,75 bắt 0/65; 0,85 bắt 43 % nhưng **chặn oan 15 %** frame đúng) ⇒ **đừng làm "cổng cos"**,
  và **đừng trích** "θ bắt được ca máy lạnh" (số 0,51–0,72 của ca đó là **box-cos**, khác đại lượng).
  Nay `src/identity_guard.IdentityWatch` giữ trạng thái nghi (latch) tới khi bấm `r` (chọn lại) hoặc `c`
  (vẫn đúng) và `visualizer` **không vẽ** mask/ô khi nghi. Chi phí đo được: cổng báo **21 lần/2 973 frame
  (0,71 %)** trên 18 phiên; ẩn tới hết phiên mà không ai bấm gì = **34,7 %** frame, **5/18 phiên sạch không
  bao giờ bị ẩn** (`data/identity_latch_chi_phi_2026-11-21_metrics.json`). **Cả hai đường đều có** (web: `bam = "nghi_doi_tuong"` + `nghi_doi_tuong_n` trong `status.json`, nút
  "Vẫn đúng, tiếp tục" ⇒ `POST /api/live/confirm` ⇒ API ghi `confirm.json`, worker đọc rồi **tự xoá**;
  e2e trên Chrome thật kiểm banner + nút + endpoint).
- **`git worktree` KHÔNG tái hiện được CI — muốn kiểm "rev có trên remote không" phải `git clone`.** Đo
  25-11: job `git_rev của artifact` đỏ trên GitHub từ 22-11 nhưng **xanh trên máy dev** (6 rev thấy là
  `lech` vì object rác còn trong `.git`) và **xanh cả trong `git worktree`** (worktree DÙNG CHUNG object
  store). Chỉ `git clone --branch main file://$PWD /tmp/ci` (chỉ copy object REACHABLE) mới ra đúng **5
  CHẾT-MỚI** như CI. Cùng ngày, job `pytest` đỏ vì 2 test `test_bench_gpu_binh2` gọi `main()` với `--clip`
  mặc định `data/binh2.mp4` mà **video bị `.gitignore`** ⇒ xanh ở máy dev, đỏ ở CI. Quy tắc: (a) test
  không được phụ thuộc file KHÔNG commit (tạo fixture trong `tmp_path`); (b) máy này **không có `gh`** ⇒
  đọc CI bằng API công khai (`/commits/<sha>/check-runs`, `/actions/runs/<id>/jobs` cho tên STEP hỏng;
  log tải cần token) và tái hiện bằng `clone`, đừng bằng `worktree`. `main` xanh lại ở `e62c762`.
- **Hai loại "không có rev" là hai chuyện khác nhau**: `chet` (rev từng có, mất do rebase/squash) vs
  `thieu-rev` (artifact schema cũ, **chưa từng khai** `git_rev`; 9 file trước 21-11). Gộp thành một nhãn
  làm allowlist `CHO_PHEP` (khoá `(tên, rev)`) không dùng được vì `rev = None` ⇒ CI đỏ vĩnh viễn ⇒ cổng
  mất tác dụng. Nay `thieu-rev` là nhãn riêng + `CHO_PHEP_KHONG_REV` theo TÊN, **file mới thiếu rev vẫn
  bị bắt** (có test).
- **Làm mượt ô vẽ ra trên CLI: ĐÃ đo trên phiên THẬT (không chỉ mô phỏng).** `--box-smooth-tau-ms 125`
  (`src/box_smoother.py`, `./run demoip` bật sẵn) — đo bằng `scripts/measure_hud_jitter.py` trên video HUD
  (`data/hud_jitter_2026-11-25_lan2_metrics.json`, `git_rev 696dbc4`): ô **đứng yên 8 → 2 frame**, bước nhảy
  tâm **p95 160,8 → 23,0 px**, tỉ lệ bước nhảy < 20 px **57 % → 94 %**. `result.bbox` KHÔNG đổi
  (cổng nghi/metrics/mIoU vẫn dùng số model thật) ⇒ **không** dùng cờ này để giải thích số mIoU.
- **Ánh xạ `frame_idx → giây` phải CỘNG DỒN `latency_ms`, không chia đều.** Phiên `demoip_1125-121456`
  (295 bước / 98,3 s): chia đều cho f141 ≈ 46,6 s nhưng cộng dồn cho **34,9 s** — lệch **12 s** vì các bước
  VOS dài ngắn khác nhau (1291–1771 ms ở f195–197). Mọi kết luận "frame nào ứng với giây nào" (cắt ảnh để
  chấm nhãn!) phải cộng dồn, nếu không sẽ chấm nhãn vào **sai frame**.
- **20 s nét đứt trong một phiên 98 s KHÔNG phải lỗi hiển thị — đọc ảnh trước khi sửa code.** Phiên
  `121456`: cổng báo 1 lần ở f140, `chua_xac_minh` 49 frame ⇒ 19,9 s nét đứt. Ảnh t=46,8 s cho thấy ô nét
  đứt nằm trên **điều hoà/tường** trong khi remote ở giữa khung ⇒ hệ **bám sai** (remote trắng trên nền
  trắng), hiển thị trung thực. Luật round-trip **không** cứu được ca này (không phải "nhảy rồi quay về");
  trạng thái thoát nhờ mask rỗng 3 bước ở f195–197. Bài học: **chọn vật khác màu nền** (phiên `085815`
  dùng thẻ vàng: 6,5 % nét đứt) và vẽ ô **sát vật, đừng ôm bàn tay** (ô đầu phiên này 156×275, cao gấp
  1,8× rộng).
- **Trước khi trích số FPS/latency: kiểm KHÔNG có worker live mồ côi.** Đóng tab web KHÔNG dừng worker
  (`/dev/shm/doan-live`); API chỉ reap khi mở phiên mới **cùng thư mục**, nên CLI không biết. Đo 21-11:
  một worker web bỏ quên ăn **461 % CPU** ⇒ `./run demoip` ra **1484 ms mean / 2821 ms p95** thay vì
  **158/199 ms** (chậm 9×) và cả phiên bị kết luận sai là "model chậm". Nay `tools/run_live.py` in WARN
  kèm pid + `kill -9 <pid>` trước khi mở phiên (`src/proc_pid.find_live_workers`). Kiểm nhanh:
  `ps -eo pid,pcpu,etime,cmd | grep live_worker` và `uptime`.
- **`image_size`: đo được XU HƯỚNG, nhưng CHƯA có ngưỡng nhiễu mIoU ⇒ chưa được tuyên bố "tốt hơn".**
  Đo 22-11 trên T4 (clip `binh2.mp4`, `vos_every=1`, 360 frame, ô chọn suy từ GT frame đầu
  `(334,319,158,568)`, mIoU `binh2_tay` n=8 frame có vật): **0,7644** @192 (99,5 ms/frame) →
  **0,8161** @320 (111,9) → **0,8338** @512 (129,1) → **0,8368** @1024 (**507,4** = 2 FPS).
  `192/320` và `512/1024` đo ở **hai lần chạy khác nhau** (artifact `data/gpu_sweep_...` chỉ còn
  512/1024 — xem bullet dưới), và **mỗi cấu hình mới đo n=1**.
  **Cấm kết luận "cấu hình này tốt hơn"**: repo CHƯA đo ngưỡng nhiễu cho **mIoU mask vs GT** trên clip
  này. Con số 0,022–0,034 từng bị trích cho việc đó là **`iou_mean` (hộp vs GT) trên `binh1`/`b1b`**
  (`docs/task/20-11-...`), **không** phải mIoU trên `binh2_tay`; còn ±0,019 là `drift_iou`. Theo quy
  tắc n=1 ở trên, cả ba so sánh (192→320, 320→512, 512→1024) **đều chưa kết luận được**; muốn tuyên
  bố thì chạy **3 lần/cấu hình** (`./run ab`-kiểu chèn kẽ) rồi mới có `±`.
  **Điều DUY NHẤT chắc chắn từ số này là GIÁ:** 1024 chậm **3,9×** (507 ms = 2 FPS) mà mIoU chỉ nhích
  +0,003 ⇒ **cấm đưa 1024 vào cấu hình nào**; 320→512 đắt thêm 15 %.
  mIoU @192 trên GPU **trùng khít** baseline CPU (0,7644) ⇒ thiết bị không đổi chất lượng phân đoạn
  (thời gian CPU @192 đo được ~100–107 ms/frame, KHÔNG phải "342 ms"). `ms/frame` ở đây GỒM cả nạp
  model ⇒ **cận trên**, không phải `vos_ms`. Cột `binh2_tay2` chỉ có **n=2** frame có vật ⇒ cấm trích
  0,81 của nó như số chắc. Mốc cho Cutie: **phải tự đo được ngưỡng nhiễu mIoU trước**, rồi mới đặt
  mốc (đừng lấy 0,856–0,868 — đó vẫn là số mượn).
- **Cổng "có vật" của SAM 2: `min_obj_score_logits: -1` là TỐT NHẤT — đừng "sửa" cho khớp ngưỡng bộ nhớ.**
  Trong SAM 2 có **hai ngưỡng lệch nhau** cho cùng quyết định: config `min_obj_score_logits: -1`
  (`samurai/.../sam2.1_hiera_t.yaml:126` → zero-hoá mask, `sam2_base.py:398`) nhưng `sam2_base.py:867`
  lại dùng `> 0` để gắn `no_obj_embed_spatial`. Đo 24-11 trên `binh1` (GT `docs/gt/b1`, 12 frame, 5 frame
  GT rỗng, @192, `git_dirty_code=false`) bằng override hydra `++model.min_obj_score_logits`:
  **−1 (mặc định): mIoU 0,7794 · bịa mask 0/5** · **0: 0,7794 · bịa 1/5 (3 408 px)** · **−100 (tắt cổng):
  0,7206 · bịa 2/5**. ⇒ (a) làm hai ngưỡng "khớp nhau" **tạo phantom**, không xoá; (b) cổng **không** che
  một model tốt hơn — nó đang giúp; (c) **cấm** kết luận "model to hơn mất vật là do cổng" (đã thử: base_plus
  vẫn 0,2716–0,2741 khi tắt cổng). Artifact `data/miou_gate_{_‑1,0,-100}_2026-11-24_metrics.json`.
  Cờ `--min-obj-score-logits` giữ lại **chỉ để chẩn đoán**. Và: **mọi A/B đổi cấu hình model phải qua
  `build_overrides()`** — copy file config đã đo được là làm **đổi hành vi** (nội dung y nguyên:
  mIoU 0,6987 → 0,2486).
- **Điểm prompt ÂM không phải "liều thuốc chung": trên clip mà lỗi là mask HỤT, nó làm HỤT THÊM.**
  Đo 22-11 (`scripts/ab_diem_am.py`, so cặp từng frame, điểm âm sinh từ HÌNH HỌC chứ không từ GT):
  trên `binh2` (lỗi đang là **hụt diện tích**) — điểm âm quanh ô ĐÚNG: 192 **+0,0016** (5/8 frame, CI95
  chứa 0 ⇒ không kết luận), 512 **−0,0010** (1/8); mô phỏng "chọn ô rộng tay" (ô nới 1,3×, điểm âm
  trong vành): 192 +0,0088 (2/8, CI95 chứa 0), **512 −0,0744 (2/8, CI95 [−0,2200, +0,0007])**.
  ⇒ **Chỉ dùng điểm âm khi mask TRÀN ra ngoài vật** (ca 21-11 bám sang cửa/tường cùng tông); gợi ý
  trên canvas đã ghi đúng câu đó. **Cấm** viết "điểm âm đã khắc phục bám nhầm" khi chưa có clip tái
  hiện ca 21-11 (repo **chưa có** clip đó). Đây là kết quả ÂM TÍNH có artifact:
  `data/ab_diem_am_2026-11-22_metrics.json`, `data/ab_diem_am_512_2026-11-22_metrics.json`.
- **NGƯỠNG NHIỄU CỦA CHÍNH GT — phải đo THEO TỪNG CLIP, không có số chung.** Đo 24-11 bằng
  `scripts/gt_noise.py` (người tô **lại cùng frame**, intra-labeler). Artifact `data/gt_noise_*_metrics.json`:

  | clip | n frame tô lại | IoU(GT,GT) | ngưỡng "không kết luận" = 1−IoU |
  |---|---|---|---|
  | `clip_be2` (vật be, **đặc** — clip chủ lực) | 2 (f0 0,8697 · f344 0,8847) | **0,8772** | **0,1228** |
  | `clip_tran_nen` (**túi mờ** trên nền trắng) | 3 (f0 0,7693 · f222 0,7757 · f400 0,7200) | **0,7550** | **0,2450** |

  ⇒ (a) chênh mIoU **dưới ngưỡng của chính clip đang đo** thì phải viết **"không kết luận"**; (b) **cấm** so
  chéo hai clip bằng chênh mIoU khi nhiễu hai clip khác nhau (be2 0,12 vs tran_nen 0,25); (c) trên **cùng**
  clip `tran_nen`, các kết luận **giữ được** là Δ > 0,245: tiny vs base_plus (0,6987 vs 0,2716 = **0,427**),
  tiny vs small (**0,442**); còn **phải hạ xuống "không phân biệt được"**: 320 vs 192 (0,028),
  `--mask-threshold` 1,0/2,0 (−0,054/−0,167), mọi refiner biên (≤0,046); (d) bài học phương pháp: **hai lần
  tô cùng frame mà lệch tới 22 % diện tích** ⇒ con số mIoU tuyệt đối phải đọc kèm "GT tự khớp bao nhiêu",
  đừng bao giờ trình bày `mIoU = 0,86` như "độ chính xác 86 %".

- **Muốn so hai cấu hình thì so CẶP theo frame (`scripts/paired_miou.py`), đừng so hai giá trị trung
  bình.** So trung bình cần ngưỡng nhiễu mIoU — repo **CHƯA có**; mọi lần trích trước đây đều mượn của
  đại lượng khác (0,019 = `drift_iou`; 0,022–0,034 = `iou_mean` hộp-vs-GT trên `binh1`/`b1b`) nên
  **đều sai**. Cách đúng: chấm trên **cùng bộ frame** rồi lấy chênh lệch TỪNG frame (khử phương sai
  giữa frame), báo `n`, số frame cùng dấu, mean/median, CI95 bootstrap, sign test chính xác.
  Đo 22-11 (`binh2_tay`, 8 frame chung, hai artifact cùng `git_rev 316c6e8` trong `data/`):
  **192→320** 7/8 dương, mean **+0,0517**, CI95 **[+0,0249, +0,0842]**, sign p **0,070** ⇒ "có khả năng
  thật, CHƯA đạt ngưỡng tuyên bố" (sign test cần 8/8 mới p<0,05); **320→512** 6/8, +0,0176,
  CI [+0,0036, +0,0315], p 0,289 ⇒ **chưa kết luận**; **512→1024** 4/8, +0,0030, CI **[-0,0071,
  +0,0140] chứa 0**, p 1,000 ⇒ **không khác biệt** (bằng chứng ÂM TÍNH, mạnh hơn "chưa đo") mà chậm
  **3,9×** ⇒ **cấm 1024**. Cảnh báo: frame trong một clip KHÔNG độc lập ⇒ p chỉ là chỉ báo; 8 frame là
  rất ít, muốn chốt phải lặp 3 lần/cấu hình. Frame tệ nhất (`163`, 0,746–0,750) **không** tốt lên khi
  tăng `image_size` ⇒ lỗi còn lại không phải do độ phân giải.
- **Gộp artifact nhiều lần chạy: `payload["ket_qua"]` phải được gán SAU khi gộp, và mỗi DÒNG phải mang
  provenance riêng.** Bản đầu gán payload trước rồi gán lại `rows` ⇒ file ghi ra chỉ có cột của đợt
  cuối, còn bảng in ra thì đủ dòng; người đọc tưởng "cùng một lần chạy" và trích số từ một file
  KHÔNG chứa số đó (review độc lập 22-11 bắt đúng, artifact `gpu_sweep_binh2_2026-11-22` là bằng
  chứng: `lenh = --sizes 512,1024` mà log lại trích cả 192/320). Nay: `tao_payload()` chỉ nhận list
  ĐÃ gộp; gộp **từ chối** khi khác `clip`/`o_chon_xywh`/`frames_gt`/`vos_every`/`gt_dirs`/`git_rev`;
  mỗi dòng có `lenh_rieng` + `do_luc_rieng` để đọc đúng nguồn từng số, và file có `schema` (đổi cấu
  trúc `chi_tiet` thì tăng số, không trộn hai lược đồ). Vòng review thứ hai bắt thêm: dòng THÀNH CÔNG
  từng **không có `lenh`** (nên `lenh_rieng` rỗng đúng ở dòng có số), `--max-frames` + `--out` vẫn ghi
  đè được artifact công bố, và mã thoát bị dòng LỖI cũ trong file làm exit 1. Test:
  `tests/test_bench_gpu_binh2.py` (29 case).
- **Trên Colab: `--stop-after-frames` là BẮT BUỘC, và `--stream` phải dùng `Popen`.**
  `tools/live_worker.py` mặc định `loop_files=True` ⇒ thiếu `--stop-after-frames` thì nó **lặp file vô
  hạn**, người chạy thấy "chạy quài" và tưởng model chậm (gặp thật 22-11, 2 lần). Và
  `subprocess.run(stdout=PIPE)` **không stream** (gom hết rồi mới trả) ⇒ im lặng 30–90 s lúc nạp model,
  người chạy bấm Ctrl-C. `scripts/bench_gpu_binh2.py` nay tự đọc `CAP_PROP_FRAME_COUNT` và **NÉM nếu
  không đọc được hoặc ≤ 0** (trước đó `if dung_sau:` lặng lẽ bỏ cờ ⇒ lặp vô hạn trở lại), in log bằng
  `Popen` + luồng đọc riêng (`--timeout` mới thực sự cắt được tiến trình treo mà không in gì), và
  **kiểm `image_size_hieu_luc` == yêu cầu** (None = "chưa kiểm được" ⇒ dòng LỖI, không công bố).
- **`IdentityWatch` latch deadlock: Re-ID reacquire PHẢI reset cổng nghi và cập nhật `last_bbox`.**
  Đo 22-11 (phiên webcam thật `demoip_1122-195623`): chai nước chạm mép phải (`x2=639`) làm SAM 2
  giật ô về giữa ⇒ `IdentityWatch` bật cờ nghi (latch) và ẩn ô. Sau đó Re-ID nhận lại chai nước thành
  công 98% (`reid_score 0.98`, SAM 2 score 22.0) và bám mượt mà suốt 10 s — nhưng người dùng thấy MẤT
  DẤU VĨNH VIỄN vì: (a) `reacquired=1` không reset `watch` và không cập nhật `last_bbox`, (b) nhánh
  `if not switch: last_bbox = bbox` đóng băng `last_bbox` ở tọa độ cũ trước cú nhảy, biến mọi frame sau
  đó thành cú nhảy giả 400 px, khiến visualizer ẩn ô suốt cả phiên. Nay: `reacquired=1` hoặc bấm `c`
  tự động reset `watch` và cập nhật `last_bbox = result.bbox`; khi mất dấu (`mask.any() == False`),
  `last_bbox = (0, 0, 0, 0)` để khi vật xuất hiện lại không bị so với ô cũ từ nhiều giây trước.
- **Trần "mượt" của demo webcam là CÁI CAMERA (16,5 fps), không phải model.** Đo 21-11: relay `/info`
  = 16,53 fps; ảnh `/snapshot.jpg` đổi **16,0 lần/s**; hạ `--width 320 --height 240 --fps 30` vẫn **16,51
  fps** ⇒ giới hạn cảm biến, hạ độ phân giải **không** giúp. Model trên CPU: @192 **102 ms** (9,8 lần/s),
  @160 **75 ms**, @128 **58 ms** (17,3 lần/s) — chất lượng (fixture che, cận trên): mIoU nền 0,913/0,927/
  0,898 và mIoU khi che 50 % 0,861/0,826/0,781. ⇒ Muốn overlay tươi hơn thì hạ `image_size` (**160** là
  điểm cân bằng); muốn hình >16 fps thì phải **đổi nguồn** (điện thoại 30 fps qua `./run phone`, hoặc
  clip). **Đừng hứa GPU free làm mượt live** — Colab/Kaggle không thấy webcam laptop và không có URL
  công khai để relay đẩy ảnh vào; tunnel thêm 50–150 ms/frame.

- **Cổng "nghi đổi đối tượng" báo nghi thì phải kéo theo TÌM LẠI, không chỉ ẩn overlay.**
  Đo 23-11 (phiên `demoip_1123-092343`, remote máy lạnh be trơn): cổng báo đúng ở f264, tầng hiển thị
  ẩn ô/mask, **nhưng** `ReIdSession` vẫn `state = tracking` **48/312 bước (15,4 %)** trên **áo người**
  (score 1,2–4,5; `mask_area` med 43 512 px) ⇒ không vào nhánh mất-dấu ⇒ **Re-ID không được gọi lần
  nào** dù remote ở giữa khung; 47 bước cuối người dùng thấy "không có gì". Nay `IdentityWatch` →
  `ReIdSession.set_suspicious(True)` ⇒ bước kế tiếp **bỏ track + đi tìm lại** (giữ mẫu tham chiếu),
  cờ tự xoá khi nhận lại/`c`/`r`; phím `c` dùng `InferenceWorker.reanchor()` (GIỮ mẫu Re-ID).
  **Cấm** quay lại kiểu "ẩn là đủ". Cờ này cũng là đường **chống nhiễm bộ nhớ**: bước bị nghi không
  nạp mẫu vào `_obj_refs`/neo.
- **Hai cổng nhảy KHÔNG cùng thước đo — đừng thay cái này bằng cái kia.** Cổng hiển thị
  (`identity_guard.search_window_radius`) bị chặn trần **200 px** (0,25×đường chéo khung 640×480);
  cổng nội bộ `reid._is_suspicious_jump` cần **1,5 × đường chéo ô** (ô 127×269 ⇒ **446 px**). Cùng
  phiên 23-11: cổng hiển thị báo ở **204 px**, cổng nội bộ **không bao giờ** báo. Và cả hai đều **mù
  với trôi dần** (ô bò 60–150 px/bước sang máy lạnh/poster/áo) — muốn bắt phải có mô hình chuyển động
  (Kalman/LK), việc > 4 h ⇒ plan 3 ý kiến trước.
- **Phiên 23-11 chốt thêm 3 bằng chứng ÂM TÍNH cho "cổng tự phán quyết":** `ncc` nhận lại ĐÚNG
  0,686/0,687/**0,468** vs ứng viên SAI bị veto 0,472/0,528 (⇒ **cấm** nâng `ncc_min` 0,40→0,55);
  `mask_area` lớn nhất chỉ **2,0×** trung vị (⇒ cổng diện tích không cứu được) và `fill` med 0,77
  (bình thường); `track_cos` vùng sai 0,45–0,79 nằm trong dải ca đúng.

- **Veto mặt phải kiểm HÌNH HỌC, không chỉ "chồng lên ô mặt".** Đo 23-11 (phiên `demoip_1123-095901`):
  remote 103×267 (tỉ lệ w/h **0,39**) giữ ngay cạnh mặt (tỉ lệ 0,78) ⇒ **322 ứng viên bị veto** dù ncc
  0,56–0,71, hệ ngồi "TỰ TÌM LẠI" **160/254 bước (64 %)** trong khi remote **to rõ giữa khung** ở
  t≈16 s (`data/tmp_analyze_1123/b400.jpg`). Nay `_trung_mat` chỉ coi ứng viên là mặt khi **tỉ lệ w/h**
  0,6–1,7× và diện tích 0,4–6,0× của chính mặt đó — dây phân biệt là TỈ LỆ KHUNG, không phải diện tích.
- **Đừng so cosine giữa hai LOẠI mặt nạ khác nhau.** Khi tìm lại, `_match_object` chấm đặc trưng trên
  **ô chữ nhật** (không có mask thật) còn `_obj_refs` là đặc trưng của **mask SAM** ⇒ cosine bị hạ hệ
  thống (đo: đúng vật chỉ 0,68–0,73 < ngưỡng 0,75). Nay có thêm `_obj_refs_box` (mẫu chấm cùng cách) và
  `raw = max(mẫu-mask, mẫu-ô)`. **Chưa chốt** là đủ để vượt 0,75 — phải đo phiên mới; HUD in
  `khop X / can 0.75` là chỗ lấy số để chốt ngưỡng, đừng hạ ngưỡng bằng cảm tính.

- **ĐỪNG lưu "mẫu đặc trưng trên ô chữ nhật" để so với ứng viên khi tìm lại.** Thử 23-11 rồi phải
  REVERT: mẫu-ô gồm cả nền ⇒ `cos(tường, mẫu-ô)` = **0,779** (mẫu-MASK chỉ 0,457) ⇒ vượt ngưỡng 0,75
  và **nhận lại SAI vào tường/cửa** (phiên `demoip_1123-101110`: reacquired f118 cos **0,976** / ncc
  **0,484**, rồi bám tường ~100 bước; `mất dấu 1 %` — chỉ số ĐẸP mà bám sai, `nghi_doi_tuong` 0 dòng).
  Quy luật đọc số: **cos cao + ncc thấp = khớp đặc trưng nhưng không khớp pixel**. Muốn cứu ca "vật
  trong khung mà không nhận lại" thì phải **xác minh bằng mask thật** (re-prompt SAM rồi chấm
  mask-vs-mask), không phải đổi loại mặt nạ của mẫu.
- **Veto mặt: chặn theo HÌNH HỌC là đúng, nhưng nó KHÔNG phải thứ chữa "không nhận lại được".** Sau khi
  nới veto (chỉ chặn ô giống hình mặt), phiên `demoip_1123-101110` có `vetoed = 0` và vẫn bám sai —
  vì cổng chính là cosine. Đừng quy lỗi "không nhận lại" cho veto mà không nhìn `reid_score`/`ncc`.
- **CƠ CHẾ ĐÚNG ĐỂ "TỰ TÌM LẠI" LÀ KHÔNG ĐÓNG BĂNG LAN TRUYỀN — KHÔNG PHẢI RE-ID.** Đo 23-11
  (`data/ab_binh1_*`, `git_rev f065a98`, `git_dirty_code = false`, **3+3 lần chèn kẽ, cả 6 lần giống
  nhau tới 4 chữ số**), clip `data/binh1.mp4` @192, `bbox 300,275,150,410`, 333 frame, chấm
  `./run miou score --gt docs/gt/b1`: **A** (`--reid --reid-cue object --reid-obj-threshold 0.75
  --reid-obj-ncc-min 0.40`) → mIoU **0,4236**, `mất dấu 5/333`, mask NGOÀI GT **43,1 %** (tệ nhất
  **100 %**), f181/f211/f241 = **0,0016 / 0,0 / 0,0**; **C** (không `--reid`, `--lost-after-frames 999
  --lost-score-threshold -99`) → mIoU **0,7794**, `113/333`, ngoài GT **0,6 %**, f181/f211/f241 =
  **0,7994 / 0,8495 / 0,8435**. C **trùng khít** `data/miou_b1_2026-11-20_metrics.json` ⇒ artifact
  20-11 là **lan truyền liên tục**, KHÔNG phải re-ID (đừng trích nó làm "bằng chứng re-ID chạy được").
  ⇒ (a) re-ID **nhận lại SAI** trên clip này, mà HUD lại đẹp nhất từ trước tới giờ (`5/333`): đúng dạng
  "chỉ số đẹp, kết quả sai"; (b) nút thắt thật là **cổng đóng băng** `--lost-after-frames` (mặc định
  **2**): đóng băng thì pipeline **không gọi SAM 2 nữa** ⇒ model mất khả năng tự bám lại và mọi trách
  nhiệm dồn cho re-ID; (c) vì thế 9 commit sửa ngưỡng/mẫu/loại mặt nạ re-ID ngày 23-11 **không thể**
  cứu demo — chúng tối ưu sai cơ chế. Plan + 2 vòng phản biện:
  `docs/plan/23-11-2026-chon-co-che-tu-tim-lai.md`.
- **A/B trên FILE phải chạy thẳng `tools/run_live.py`, TUYỆT ĐỐI không qua `./run view`.** `./run view`
  = `--display --smooth --reid --image-size 384`; `--smooth` trên file dùng `LatestFrameSource` (chỉ giữ
  frame mới nhất) ⇒ **mất frame** và ra số vô nghĩa (lần đầu tôi đo được "mất dấu 36/40" trong khi
  chạy đúng chỉ mất 4/40). Muốn chấm mIoU cho phiên CLI thì dùng
  `--dump-mask-frames 0,30,... --dump-mask-dir <dir>` (thêm 23-11): tên file theo **số frame video**,
  mask RỖNG vẫn ghi, mask `None` thì không ghi file + cảnh báo, có `manifest.json` để `score_miou`
  đối chiếu. Trước 23-11 chỉ `tools/live_worker.py` (đường web) xuất được mask.
- **Telemetry tìm lại: `reid_score = -1` KHÔNG nói được gì; phải đọc `cand_n` + `cos_truoc_cong`.**
  `-1` xuất hiện ở cả ba ca khác nhau: không có ứng viên nào qua prefilter NCC (`cand_n = 0`), ứng viên
  có cos 0,70–0,74 bị ngưỡng chặn (`cand_n > 0`), và cả frame `tracking`. Phiên `095901`: 175/254 dòng
  `-1`, trong đó 170 dòng `ncc = -1` (bộ sinh rỗng) và 5 dòng `ncc` 0,33–0,40 (cổng NCC loại) — nếu
  chỉ đọc `-1` thì kết luận "bộ sinh rỗng" là **suy diễn**, không phải số. Từ 23-11 CSV có
  `cos_truoc_cong` (cos cao nhất chấm TRƯỚC mọi cổng) và `cand_n` (số ứng viên đã chấm); `verify_cos`
  ghi ở **cả** nhánh xác minh thất bại (ca cần soi nhất).
- **Re-ID "bịa mask" khi vật đã rời khung — đo được, 5/5 frame.** Cùng bộ dump với mIoU ở trên
  (`data/ab_binh1_*_lan1_masks/`, 23-11): tại các frame GT **rỗng** (121/151/272/302/332 — vật đã
  cất), nhánh **có re-ID** trả mask **33 199 / 37 574 / 6 385 / 34 696 / 52 056 px** (tường, áo,
  điều hoà), còn nhánh **lan truyền liên tục** trả **0 px ở cả 5 frame**. ⇒ Lý do tồn tại của cổng
  đóng băng ("chống SAM 2 tưởng tượng mask khi vật đã rời khung") **không đúng trên clip này**: thứ
  tưởng tượng mask là re-ID chứ không phải model. Muốn nói "re-ID có ích" thì phải có clip mà vật
  **thật sự rời khung rồi vào lại** + mIoU chứng minh, repo **chưa có** clip đó.
- **Cổng xác minh mask-vs-mask PASS trên vùng SAI — đo trực tiếp, đừng chỉnh ngưỡng cos.** Telemetry
  sau khi sửa (23-11, `data/ab_binh1_reid_lan1_2026-11-23_metrics.csv`, `git_rev 2fb1455`): pipeline
  nhận lại ở f116 (`reid_score` 0,841 · ncc 0,614), rồi `verify_cos` = **0,8707** (f117) và **0,8746**
  (f118) — **PASS** cả hai frame xác minh — mà lần nhận đó vẫn **SAI** (IoU mask vs GT tại f181 =
  **0,0016**). Trước đó f113/f114 có `cand_sinh_n = 14` (bộ sinh đưa ra 14 ô) mà `cand_n = 0` và
  `cand_ncc_loai = 0` ⇒ thủ phạm là **`_filter_by_radius`** (vùng tìm nở dần), **không** phải bộ sinh
  và **không** phải cổng NCC. Hai hệ quả: (a) `cand_n = 0` một mình KHÔNG nói "bộ sinh rỗng" — phải
  đọc kèm `cand_sinh_n`/`cand_ncc_loai`; (b) muốn nói "cổng xác minh chặn được vùng sai" thì phải có
  ca vùng sai mà cổng trả cos **thấp** — repo **chưa có** ca đó, các ca đã đo đều 0,75–0,99.
  Và `verify_cos` nằm ở các frame **SAU** frame nhận lại (`verify_frames = 2`), không phải frame nhận.
- **ĐÍNH CHÍNH 23-11 (sau khi đọc artifact bằng CSV, không bằng mắt) — 4 câu tự viết trước đó đều sai:**
  (a) **"SAM 2 gần như không bao giờ trả rỗng" CHỈ đúng cho `rawrakhung`** (0/652 — cảnh tĩnh có điều
  hoà trắng + poster nên lúc nào cũng có thứ để bám). Trên `binh1` **113/333** frame rỗng (`--no-reid`)
  và `be2` **81/444** ⇒ đừng khái quát từ một clip. Đáng chú ý: binh1 **có re-ID chỉ còn 5/333 frame
  rỗng** — re-ID **lấp** chỗ rỗng bằng mask bịa, nên "ít mất dấu" trên HUD là dấu hiệu **xấu**, không
  phải tốt.
  (b) **"re-ID chậm ~8 frame khi vật vào lại" SAI**: độ trễ **cấu trúc 1 frame** (`reid_reacquire_confirm=2`:
  f344 `state=reacquiring`, `reid_score 0,842` > ngưỡng 0,75, `cand_n=7`; f345 mới `reacquired=1`).
  Cái đo được chỉ là **4 frame GT sau khi vật về đều thấp hơn** (chênh 0,003–0,058).
  (c) **"cổng xác minh LOẠI đúng vật vừa vào" SAI** — không có `vetoed`, không phải veto; nguyên nhân là
  `confirm=2` ở (b). Ngược lại cổng đó **PASS một phantom**: f338 `reacquired=1` (28 181 px) → f340
  `verify_cos = 0,856` → f343 `lost`. ⇒ cổng mask-vs-mask vừa **bỏ sót** vùng sai vừa **chấp nhận** nó.
  (d) **"nhận bừa 1 lần ở f280" thiếu mức độ**: trên `be2` có **25 lần `reacquired=1`**, trong đó **23
  lần nằm trong cửa sổ vắng (253–337) và mỗi lần sống đúng 1 frame**, `mask_area` 257 → **22 202 px**,
  `score` **17,0–18,1** (cao nhất phiên — tức điểm tin cậy *khen* đúng cái sai), `track_cos = None`
  **25/25**. Đây là **mẫu hình**, không phải sự cố lẻ.
  (e) **`track_cos` KHÔNG có mẫu nào trên nhánh `--no-reid`** (`src/live_pipeline.py:237,454` gán cứng
  `None`) và **`None` ở 25/25 frame `_reacquire`** ⇒ mọi kết luận "cos tách được" đo trên nhánh re-ID
  (nhánh đã bị A/B bác), và cos **mù đúng chỗ** re-ID bịa mask. Muốn dùng cos làm cổng thì phải bịt
  hai lỗ này trước rồi **đo lại**.
  (f) **`score` không cùng thang giữa hai chế độ**: frame `engine.start()` cho **17–22**, frame
  `process()` cho **4–10** ⇒ **cấm** dùng một ngưỡng tuyệt đối chung (θ=4,0 cho FP 0,7 % trên clip này
  và **52,8 %** trên clip khác).
- **`--lost-after-frames` (cổng "đóng băng") KHÔNG có tác dụng gì khi KHÔNG bật re-ID** — cơ chế đóng băng
  nằm trong `ReIdSession`, không phải vòng lặp pipeline. Đo 23-11 (cùng clip/GT, @192, `git_dirty_code=false`):
  `binh1` không re-ID **0,7794** ở cả cổng đóng lẫn cổng mở. Bảng 2×2 đầy đủ: `binh1` — không re-ID **0,7794**,
  có re-ID **0,4236**, re-ID + cổng mở 0,7794; `clip_be2` — không re-ID **0,8754**, có re-ID 0,8577,
  re-ID + cổng mở **0,5668** (mask tràn ngoài GT 19,6 %). ⇒ **re-ID không thắng ô nào trong 4 ô**, và "muốn để
  model tự bám lại" = **tắt re-ID**, không phải chỉnh cờ. Từ 23-11 `./run demoip` mặc định `--no-reid`
  (bật lại bằng `--reid`); mặc định của `tools/run_live.py` KHÔNG đổi để artifact cũ tái lập được.
  Đường lui: tag `demo-ok-23-11` + nhánh `backup/demo-ok-23-11`.
- **Cổng "nghi đổi đối tượng" từng là CÔNG TẮC TẮT VĨNH VIỄN khi không có re-ID.** Đo phiên thật
  `demoip_1123-144505`: latch bật ở f144 rồi không có gì xoá (`reacquired_count=0`, `reselect_n=0`) ⇒
  **50/194 frame = 25,8 % phiên TRẮNG hoàn toàn** dù vật vẫn rõ trong khung (ảnh giây 20,5). Trước đó re-ID
  nhận lại thành công sẽ reset latch; tắt re-ID là mất luôn cơ chế đó. Nay "nghi" vẽ **ô NÉT ĐỨT vàng + nhãn
  NGHI** (`visualizer.ve_o_net_dut`), **không** tô mask/quỹ đạo, ở CẢ hai đường (`visualizer.render`,
  `live_tracking._annotate`); `no_evidence` (ô do LK suy diễn) vẫn ẩn sạch theo luật 21-11. Cấm quay lại
  "ẩn sạch khi nghi" mà không có cơ chế reset.
- **`--record` ghi 1 frame cho mỗi frame HIỂN THỊ ⇒ video NGẮN hơn thực gian**. Đo phiên `demoip_1123-144505`:
  suy luận thật **30,76 s** nhưng `_web.mp4` = **625 frame @30 fps = 20,83 s** (nhanh **1,48×**); diễn tập live
  (model 100 ms, hiển thị 20 fps, 6,08 s) cho **2,27 s** = thiếu **62,7 %**. Nay `Visualizer._write()` giữ nhịp
  theo đồng hồ thực (`int((now-t0)*fps)+1`, lặp frame đang vẽ, trần `_MAX_LAP_FRAMES=60` + **REBASE** khi vượt
  trần), và cờ `pace_realtime` **chỉ bật cho nguồn LIVE** (`tools/run_live._la_nguon_live`): nguồn file phải ghi
  1:1 đúng fps clip (clip 333 frame = 11 s, không phải 29 s). Đo lại sau khi sửa: **4,6 %** sai lệch.
  Cấm trích "quỹ đạo theo thời gian thực" từ một video ghi trước 23-11 mà không kiểm thời lượng.
- **HUD từng in "MẤT DẤU — TỰ TÌM LẠI" khi `--no-reid`** — hứa một việc hệ không làm được, và câu đó đi vào
  video nộp bài. Nay `visualizer.lost_banner_text(tu_tim_lai)` chọn câu theo khả năng THẬT, `reid_enabled` được
  set ở cả `smooth_display` và `live_pipeline`; mặc định `False` (không biết thì không hứa). Khi thêm đường
  vẽ mới: phải đi qua `lost_banner_text`, đừng viết chuỗi mới.
- **Số hiệu năng chỉ được trích theo TỈ LỆ, không trích ms tuyệt đối làm số công bố.** Đo 23-11 trên cùng
  một code, máy có `loadavg` 6,2–8,2 (agent khác chạy `pytest`/`npm`): file **201–223 ms**, relay **211–393 ms**;
  lúc máy rảnh (`loadavg` 1,5–4,3) cùng code cho **206/303 ms** và **293/321 ms** — tức **2–3× chậm hơn** số
  lưu trữ (87–103 ms) chỉ vì trạng thái máy. Vì thế `run_info.json` từ 23-11 ghi `loadavg_1m`/`cpu_count`/
  `live_workers_khac`; **thiếu `loadavg` thì con số không được vào báo cáo**. Cũng đừng trích
  "live chậm 1,8× so với file" — hai số đó lấy từ hai artifact khác ngày, `n = 1`, và hôm nay đo chèn kẽ
  **không tách được**.
- **`--smooth` (đường `./run demoip`) KHÔNG có LK** — `grep light_tracker src/smooth_display.py` = 0; LK chỉ
  ở `live_tracking` (đường web/worker). Câu trong mục này *"live 108 ms mà hình vẫn 30 FPS là nhờ luồng riêng
  + LK"* **chỉ đúng cho đường web**. Với CLI, overlay là kết quả VOS gần nhất vẽ lên frame mới, và nhịp vẽ thật
  là **20,3 tick/s** vì `smooth_display.py` ngủ `1/30 s` **sau** khi đã làm việc (16 + 33 ms) — chính là gốc
  của "video nén 1,48×" trước ngày 23-11. Đừng tối ưu LK cho demo CLI; đừng hứa 30 FPS cho CLI.
- **Vòng đọc nguồn cũ chạy hết tốc lực: relay ảnh JPEG 16 fps bị đọc 263–293 lần/s.** Đo 24-11 trên relay
  thật: `LatestFrameSource` đọc **263 lần/s** cho nguồn 16 fps ⇒ 18 lần giải mã JPEG vô ích mỗi khung,
  1,6 MB/s loopback, **0,36 lõi (8 % của 4,3 lõi)**. Nay `LatestFrameSource` có trần đọc (CLI: `--smooth` đặt **30 lần ĐỌC nguồn/giây** — **KHÔNG phải 30 FPS
  hiển thị**: nhịp vẽ vẫn ~20 tick/s, xem bullet `--smooth` ngay trên). Trước đó (nguồn live 30, nguồn file `None`) và
  ngủ theo **mốc đầu vòng**; đo lại: **60 lần/2 s = 30/s**. Nguồn **file** còn đọc **715 lần/s** (giải mã clip
  20 lần, ffmpeg mở 8 luồng tranh torch) — chưa sửa, cần quyết "skip hay block".
- **CỔNG "NGHI ĐỔI ĐỐI TƯỢNG" BÁO ĐÚNG 7/7 CA ĐÃ KIỂM — ĐỪNG NỚI NGƯỠNG, LỖI THẬT LÀ **BỎ SÓT** (24-11).**
  Người dùng báo *"vật đi nhanh quá thì bị nghi"*, nhưng đọc video HUD (`_web.mp4`) của 3 phiên có sự kiện
  cho thấy **6/6 lần báo là ĐÚNG**: `144057` chọn **thìa GỖ** (`prompt_bbox=[397,79,491,462]`), người dùng
  rút thìa gỗ xuống rồi đưa **thìa NHỰA trắng** vào ⇒ SAM 2 bám thìa nhựa ⇒ **danh tính đã đổi**; `141352`
  cùng kịch bản; `144226` báo khi **tay người khác** vào khung. Nên **mọi luật "giảm số lần báo" đều giảm
  RECALL**, đo trên **10 phiên đóng băng / 1 509 frame** (`data/eval_gate_config_list.json`, artifact
  `data/eval_gate_rules_2026-11-24_metrics.json`): bắt ca đúng — hiện tại **7/7**; `theo_dt` **3/7**;
  `van_toc_lich_su` **6/7** + không-tin-cậy 26,57 %; `theo_dt_va_dien_tich` **2/7**; `chi_khi_cham_600`
  **1/7**, `_900` **3/7**, `_1200` **4/7**, `_1500` **5/7**. ⇒ **cấm nới trần 0,25 / thêm luật hình học**
  (biên quyết định chỉ **0,937 → 1,019** = 8 % ngưỡng, và cổng **mù** với dịch chuyển 127–172 px của
  `141352` f7/f12/f16/f17 — mask tô đặc trên tóc/mặt mà không cảnh báo; **8/38** lần vật hiện lại sau mất
  dấu cách **> 200 px**, gồm **248,9 px** ở ca 21-11 #178 và **303,8 px** ở `110536#142` — nhưng sửa chỗ
  đó là tạo báo oan thật vì 2/8 ca là "vật ra khỏi khung rồi về"). Nhãn do **1 người** dán trên video HUD
  (frame báo KHÔNG vẽ mask theo thiết bại) ⇒ muốn TRÍCH phải có người thứ 2.
  Hệ quả thao tác: **demo phải khoá kịch bản KHÔNG đổi vật** (đừng đưa thìa thứ hai vào), và `c` là đường
  thoát duy nhất khỏi `chua_xac_minh` khi `--no-reid` (nay Caps Lock không còn làm `c`/`r`/`q` im lặng nhờ
  `live_pipeline.chuan_hoa_phim`). Plan + 2 vòng phản biện: `docs/plan/24-11-2026-cong-nghi-bao-oan.md`.
- **`--trajectory-seconds` là WALL CLOCK — với nguồn FILE nó đổi nghĩa (đọc kèm khi trích số).** 5 s wall ở
  6,3 bước/s = 31 frame video = **1,05 s clip 30 fps**; ở 9 bước/s = 45 frame = 1,5 s clip. Với `./run demoip`
  (live) wall ≈ video nên đúng; với `./run video` thì "5 s quỹ đạo" **không** phải 5 s của clip ⇒ khi báo cáo
  phải ghi "cửa sổ wall clock" và cấu hình máy. Trần số điểm tự nới theo cửa sổ (24-11) nên 30 bước/s × 5 s
  vẫn đủ 150 điểm.
- **"Quỹ đạo 100 điểm" KHÔNG phải "quỹ đạo theo thời gian".** Cùng 100 điểm = **16 s** ở 6,3 bước/s nhưng
  **32 s** ở 3,1 bước/s ⇒ đại lượng đổi nghĩa theo tốc độ máy. Từ 24-11 có `--trajectory-seconds` (cắt theo
  mốc thời gian của từng điểm); `./run demoip` dùng **5 s**.

- **Cổng "nghi đổi đối tượng" PHẢI TỰ HẠ MỨC — ẩn tới hết phiên là bug, không phải an toàn.**
  Đo 24-11 (phiên `data/demoip_1124-125109`, 246 frame, @192, re-ID TẮT): cổng báo **ĐÚNG** ở f137 (ô
  nhảy sang **tóc người**, vật là cái thìa trắng — kiểm bằng ảnh), rồi hệ **tự bám lại đúng cái thìa**
  ở t≈40 s… mà màn hình vẫn in "NGHI ĐỔI ĐỐI TƯỢNG" suốt tới cuối ⇒ **109/246 = 44,3 % phiên** không
  có mask (94 frame trong đó mask VẪN CÒN ⇒ "chi phí ẩn" đúng nghĩa 38 %). Nguyên nhân đọc từ code:
  latch chỉ được xoá bằng `r`/`c`/`reacquired` ⇒ **re-ID tắt thì nó là công tắc tắt vĩnh viễn**. Nay
  `IdentityWatch` có **3 trạng thái**: `nghi` (KHÔNG vẽ mask) → sau `settle_steps = 8` bước bám ổn định
  **có mask** → `chua_xac_minh` (VẪN vẽ nhưng **viền nét đứt, không tô, không quỹ đạo** + câu xin xác
  nhận, `c` xoá được) → `r`/`c`/reacquire ⇒ `ok`; cú nhảy mới ⇒ về `nghi`.
  Replay `scripts/replay_latch_settle.py` trên **22 phiên ĐO ĐƯỢC / 4 346 frame** (artifact
  `data/replay_latch_settle_2026-11-24_metrics.json`, `settle_steps = 0` = hành vi cũ): ẩn
  **32,67 % → 4,16 %** frame (khi còn mask: **29,71 % → 3,38 %**), **28,51 %** frame chuyển sang "chưa
  xác minh"; riêng phiên 1124: **44,3 % → 10,6 %** ẩn + 33,7 % chưa xác minh. **ĐỪNG trích 20,17 % →
  2,57 %** (số cũ): mẫu số đó trộn 17 phiên thiếu cột `mask_area` (2 695 frame) mà ở đó cổng **không
  thể** bật — đúng bẫy "0/None ≠ đã đo"; script nay in `so_phien_do_duoc`/`so_frame_do_duoc` + `pct_frame_an_co_mask` và thoát 1
  nếu không có phiên nào đo được hoặc `git_rev` không đọc được.
  **Cấm** hạ mức thành "tin cậy" (ca 21-11 bám sang cửa/tường be CÙNG TÔNG: chuyển động sau cú nhảy
  lại mượt ⇒ tự bỏ nghi = vẽ mask SAI 65 frame) và **cấm** đếm bước ổn định khi mask rỗng. Cột CSV
  `nghi_doi_tuong` vẫn nghĩa **"frame này ĐANG ẨN mask"**; `chua_xac_minh` là đại lượng KHÁC (có trong
  `status.json` **và** `GET /api/live/status`: `chua_xac_minh`, `chua_xac_minh_n`) — đừng cộng gộp hai
  cột rồi gọi là "tỉ lệ nghi". Thêm field mới vào `status.json` thì phải đi đủ **6 chỗ**: `LiveTelemetry`
  + `LiveStatus` + `telemetry()` + `live.status()` + `LiveStatusResponse` + `routes._live_status` —
  ngày 24-11 `chua_xac_minh` (và cả `nghi_doi_tuong` từ 21-11!) **chết ở `routes._live_status`** mà
  e2e (mock route) lẫn allowlist (chỉ so TÊN khoá của schema) vẫn xanh. Log:
  `docs/task/24-11-2026-cong-nghi-tu-ha-muc.md`.
- **ĐÃ CÓ bằng chứng LIVE cho cơ chế tự hạ mức (24-11, phiên `demoip_1124-141352`, 87 frame / 21,1 s,
  `git_rev e18b953`, re-ID TẮT, `loadavg 1,41`):** cổng báo **2 lần** (f29, f42) và mỗi lần **đúng 8
  frame** ẩn (f29–36, f42–49) rồi tự chuyển "chưa xác minh" ⇒ **16/87 = 18,4 %** frame ẩn. Hành vi CŨ
  trên chính CSV đó = **58/87 = 66,7 %** (`scripts/replay_latch_settle.py --settle 0`), tức phiên này
  sẽ mất **2/3** buổi demo. Replay `--settle 8` ra **16 frame** = **trùng khít** số live ⇒ mô hình
  replay đúng và state machine chạy thật trên đường live. Ảnh tự kiểm: t=9,6 s "CHUA XAC MINH" (ô trên
  vùng SAI — đúng ca 21-11, trung thực), t=11,2 s "NGHI", **t=12,6 s ô quay lại ĐÚNG cái thìa** (vẫn
  nhãn chưa xác minh), t=14,5 s chỉ còn 1 banner "MẤT DẤU" (hết cảnh 2 banner chồng). `settle 8` ở
  phiên này = **1,94 s** (nhịp VOS 4,12 bước/s) ⇒ con số "1,3–1,8 s" phải nói kèm nhịp VOS.
  Số hiệu năng phiên này: mean **232 ms** / p95 348 ms, hiển thị 19,3 FPS, CPU 440 % — **KHÔNG** phải
  máy bận (loadavg 1,41) mà chính pipeline (`--smooth`) ăn 4,4 lõi; headless cùng clip ra 98 ms ⇒
  đừng so hai đường. Còn thiếu: `chua_xac_minh_n` cho đường CLI (ticket #47) — hiện chỉ đếm được qua
  `nghi_doi_tuong` + replay.
- **"VẬT RỜI KHUNG RỒI VÀO LẠI" KHÔNG PHẢI "ĐỔI ĐỐI TƯỢNG" — cổng nghi từng tự khoá phiên tới hết buổi.**
  Người dùng báo 24-11 (phiên `demoip_1124-193026`, 404 frame, `git_rev 14140ca`): *"ra khung ~10 s, đưa
  vào lại thì bị nghi, từ đó không nhận diện lại nữa"*. Đọc CSV: **15 frame `mask_area=0` liền**
  (f248–262) → f263 mask đầu tiên chỉ **559 px** (`bbox_area_ratio 0,346` × tham chiếu = **mẩu rác**) →
  f264 mask thật 24 100 px ⇒ cổng chấm "tâm nhảy 209 px" **giữa mẩu rác và vật** ⇒ báo nghi ⇒ latch
  (re-ID TẮT nên **không có đường xoá**) ⇒ **132/404 = 32,7 %** phiên chỉ còn ô nét đứt "chưa xác minh".
  Nay `IdentityWatch` có `lost_reset_streak` (**3** bước vắng liền = vật đã rời khung ⇒ lần có mask kế
  tiếp là **phiên bám mới**: `reset()` về `ok` + `reacq_grace_steps` (**2**) bước đầu **miễn chấm nhảy**),
  và cờ `vua_bao` để đường in cảnh báo **không tự chấm lại** (`_switch_warning` từng gọi
  `is_suspect_switch` lần 2 ⇒ sửa state machine mà console vẫn in WARN + banner). Ngưỡng 3 vì 1–2 frame
  rỗng là **nhấp nháy** (ca đúng `125109#137` chỉ vắng **1** frame) ⇒ **giữ nguyên 7/7 ca báo đúng**.
  Đo (`data/eval_gate_rules_2026-11-24_metrics.json`, 10 phiên đóng băng/1 509 frame): chưa-xác-minh
  **11,33 % → 4,24 %**, không-tin-cậy **15,04 % → 7,95 %**, ca đúng **7/7**; `--lost-reset 0` là cờ tái
  lập hành vi cũ. Toàn pool (`data/replay_latch_tai_bam_2026-11-24_metrics.json`, 26 phiên đo được/5 180
  frame, `settle 8`): chưa-xác-minh **29,77 % → 16,20 %**, và hành vi `settle 0` **34,54 % → 20,50 %**.
  Phiên được báo: **1 lần báo → 0**, 132 frame chưa-xác-minh → **0**. **BIÊN CỦA NGƯỠNG 3 RẤT MỎNG:**
  ca đúng đã biết sát ngưỡng là `125109#137` (**vắng 1** frame; f136 có mask nên mốc đặt lại ⇒ ngưỡng
  2 vẫn giữ). Phiên `121732` **cũng** có **2 frame rỗng liền** (f176–177, đọc từ CSV) — nhưng ca đó
  **KHÔNG tái lập được** bằng replay (`fire: 0` với mọi luật: CSV không có cột `nghi_doi_tuong` và
  f178 là `reacquired=1` ⇒ đường CLI đi `watch.reset()`) ⇒ **chỉ là ví dụ biên, cấm trích** "ngưỡng 2
  mất ca đúng". Biên được khoá bằng `TestBienCuaNguongVang` (**tổng hợp**: ô của ca thật, chuỗi dựng)
  — đổi `>=` thành `>` hoặc hạ ngưỡng là test đỏ. **Đánh đổi phải nói kèm:** sau khi vật rời khung rồi vào lại, hệ **TIN** vùng
  mới — "một vật khác đi vào" thì không phân biệt được nếu không có re-ID. **CÒN HỞ:** cùng phiên được
  báo, ô bám sang **tường trống** ~130 frame mà cổng **không** báo (trôi dần — đúng kết luận 23-11) ⇒
  cần cơ chế khác (verified re-anchor / Cutie), **đừng** nới ngưỡng. **ĐƯỜNG WEB PHẢI ĂN THEO BƯỚC VOS,
  KHÔNG theo frame phát:** `live_tracking` gọi cổng mỗi vòng phát mà `vos_every=3` ⇒ cùng một kết quả VOS
  lặp ~3,5 lần (29,8 FPS hiển thị / 8,5 VOS mỗi giây) ⇒ mọi ngưỡng đếm-theo-bước co lại 3,5 lần và grace
  hết hạn **trước** bước VOS kế (ca f263→f264 **vẫn** bị chấm trên web). Nay `IdentityWatch.update(...,
  buoc_moi=)` + `live_tracking._watch_seq` chỉ đẩy cổng khi **seq VOS đổi** — review độc lập 24-11 bắt
  P1 này, số §4 (replay CLI) **không** phát hiện được. Log:
  `docs/task/24-11-2026-vat-roi-khung-khong-bi-nghi.md`.
- **BƯỚC VOS DÀI BẤT THƯỜNG LÀM CỔNG BÁO OAN — nới theo THỜI GIAN chỉ khi bước > 0,5 s.** Người dùng
  báo 25-11 (phiên `demoip_1125-084425`): *"sao nó lag dữ vậy, đưa vật vào 1 hồi mới có bỏ đỏ"* — log
  **6 frame / 10,4 s, mean 2004 ms** (bình thường 137–141 ms). Tách hai chuyện: (a) **lag là môi trường,
  không phải regression**: cùng commit, 15 phút sau, headless cùng clip = **137 ms** (n = 15);
  `loadavg_1m 2,02`, `live_workers_khac 0`, `image_size 192` ⇒ nghi Windows Update/Defender lúc 8h45 —
  **`loadavg` của WSL KHÔNG thấy tiến trình phía Windows**, muốn chắc phải xem Task Manager;
  (b) **lỗi thật bị phơi ra**: ngưỡng cổng tính **px/BƯỚC**, nên `f3` báo oan vì tâm nhảy **239 px** >
  trần **200 px** — mà 239 px trong **851 ms** chỉ là **281 px/s** (tay đi bình thường). Nay
  `identity_guard` có `DT_CHAM_BI_THUONG_S = 0,5` · `TOC_DO_TOI_DA_PX_S = 1500` · `TRAN_CHAM_RATIO =
  0,35`: **chỉ khi `step_seconds > 0,5 s`** mới `radius = max(base, 1500 × dt)` với trần `0,35·diag`, và
  **không** áp dụng khi người dùng tự siết `--max-jump-ratio`. Ba đường runtime đo `step_seconds` bằng
  **`time.monotonic()`** giữa 2 lần đẩy cổng (KHÔNG dùng `elapsed_ms`: ở frame nội suy LK đó là `lk_ms`).
  Đo (`data/eval_gate_rules_2026-11-25_metrics.json`, `git_rev 3591f19`, `git_dirty_code=false`): nhóm 10
  phiên đóng băng **y hệt** luật cũ (6 báo, chưa-xác-minh 4,24 %, **7/7** ca đúng — bước của chúng
  131–352 ms < 500 ms nên luật **không kích hoạt**); phiên 25-11 `fire=[3] → []`. Đây **KHÔNG** phải nới
  trần vô điều kiện (24-11 đã đo 0,25→0,30 làm **mất** ca đúng `092343#264`, đuôi 146→159). Hệ quả phải
  nói kèm: máy rất chậm thì bán kính chạm trần 280 px ⇒ **mất độ nhạy** cổng với cú nhảy < 280 px/bước.
  Log: `docs/task/25-11-2026-lag-2004ms-va-cong-bao-oan-khi-may-cham.md`.
- **Ánh xạ bước→frame: cộng dồn `latency_ms` VẪN HỤT — phải nhân hệ số bù `n_frames/(tổng_latency × fps)`.**
  `latency_ms` chỉ là thời gian ENGINE, không gồm đọc frame / vẽ overlay / ghi ⇒ tổng latency luôn nhỏ
  hơn thời lượng bản ghi. Đo 28-11 trên 7 phiên đã ghi (`scripts/do_cong_mat.py`): hụt **1,8 s**
  (`1127-220109`) … **7,4 s** (`1128-074451` = 6,4 % phiên) ⇒ nửa sau phiên chấm nhãn/mặt trên **sai
  frame**. Cùng luật đã có ở `tools/label_ui.py`; nay artifact ghi `ti_le_bu` (1,050–1,073) để đọc số
  biết đã bù chưa. Hệ quả đã đo: bảng "cổng MẶT" đổi **cả hai chiều** khi bù (bám mặt 13,9 % → 18,5 %,
  21,0 % → 31,3 %; chai dầu 3,3 % → 1,4 %) ⇒ **cấm** so bảng cũ/mới mà không nêu `ti_le_bu`.
- **`mask_area` KHÔNG dùng được để A/B "có/không cổng" trên `data/clip_be2.mp4` — nhiễu giữa hai lần
  chạy cùng cấu hình lấn át.** Đo 28-11 (`scripts/kiem_tich_hop_cong_mat.py`, cây sạch `git_rev
  93936d1`, engine MỚI mỗi lượt): **hai lượt KHÔNG cổng** đã khác `mask_area` ở **441/441 bước**, và
  tổng diện tích có **hai chế độ** (≈7,2 triệu vs ≈16,6 triệu px) tuỳ lượt (lượt thấp = SAM 2 mất vật
  sớm). Thứ khẳng định được chỉ là cổng **bắn 0 lần** trên clip không có mặt (`bam_mat_n = 0`, ẩn 0
  bước ở cả 3 lượt). Muốn chốt "cổng không đổi số" phải khoá `torch` deterministic hoặc bật/tắt cổng
  ở tầng VẼ trong **cùng một lần chạy**. Artifact: `data/cong_mat_tich_hop_2026-11-28_metrics.json`.
  Kèm: worker `tools/live_worker.py` **mặc định TẮT** cổng MẶT (script đo spawn thẳng worker), đường
  web bật tường minh `--cong-mat` qua `worker_source.start()`; `run_info` ghi `cong_mat` (bật không),
  `cong_mat_hieu_luc` (`None` = chưa dò lần nào, `False` = thiếu/hỏng model ⇒ cổng CÂM) và `bam_mat_n`
  (`None` = cổng không bật, KHÔNG phải "đo được 0"). Log: `docs/task/28-11-2026-cong-mat.md`.
- **Cờ mới phải đi hết đường tới `web/src`, và cổng tự tắt thì phải tự khai.** Hai lỗi thật của 28-11
  (review web, vòng 3): (a) `bam_mat` sống đủ 7 tầng `stats → status_payload → adapter → LiveTelemetry →
  live.status() → routes → schemas` rồi **dừng ở HTTP** — `grep -rn bam_mat web/src` = **0**, nên `bam`
  vẫn `'tracking'` ⇒ panel web in "đang bám" trong khi ảnh **trống**; nay `bamMatLine` + banner + nút
  `confirm`. (b) `CongMat.chon()` tắt cổng cho **CẢ PHIÊN** khi ô CHỌN phủ ≥ `NGUONG_IOU` một mặt, nên
  `cau_hinh.cong_mat = true` + `bam_mat_n = 0` đọc y như "cổng bật, chưa gặp mặt" ⇒ nay echo
  `cong_mat_tat_do_o_chon`. Hai hệ quả khác đã sửa: `cong_mat=False` (tham số, không phải `None`) từng
  thành `False.chon(...)` → `AttributeError` → `state = error` (giết phiên), và `models/face/*.onnx` bị
  `.gitignore` nên `./run democheck` vẫn PASS trên máy **câm** cổng — nay có mục `model mặt (cổng MẶT)`
  (cảnh báo). **`bam_mat_n + nghi_doi_tuong_n + chua_xac_minh_n` KHÔNG cộng được** thành "tỉ lệ ẩn":
  `bam_mat` ép `chua_xac_minh = False`, còn `nghi_doi_tuong` từ 23-11 vẫn VẼ ô nét đứt.
- **Một khoản chi phí mới phải được TRỪ khỏi đúng pha đã đo nó — nếu không, đại lượng có HAI định
  nghĩa.** 28-11: cổng MẶT chấm YuNet (**~5 ms/bước**: `yunet_ms` **10,22** đo trên cây sạch, dò 1
  trong 2 bước — con số **14,5 ms/bước / 28,9 ms mỗi lần dò** là lần đo trên máy BẬN, **cấm trích như
  hằng số**) **bên trong** cửa sổ `post_ms` ở đường CÓ luồng
  (`_store_vos`: `bat_dau_post` → `_cap_nhat_danh_tinh` → tính `post_ms`), nhưng đường đơn luồng
  (`_after_vos`) đo `post_ms` **trước** khi gọi cổng ⇒ `mask_age_total_ms`/`p95` của artifact trước/sau
  28-11 lệch ~5–14,5 ms/bước (tuỳ tải máy) mà không ai khai. Nay `_cap_nhat_cong_mat` đo
  `self._cong_mat_ms` và `_store_vos` trừ ra (`max(0, …)`); **từ vòng 5 `status.json` có `cong_mat_ms`**
  (chi phí bước gần nhất, `null` = cổng tắt/chưa chấm) **+ `cong_mat_tat_do_o_chon`** (cổng bị tắt vì ô
  CHỌN phủ mặt — khác "cổng bật, chưa gặp mặt" ở chỗ `bam_mat_n = 0` giống nhau); test
  `test_chi_phi_cong_khong_lot_vao_post_ms` (cổng giả sleep
  25 ms ⇒ `post_ms` < 15 ms) — **đã kiểm là ĐỎ khi bỏ phép trừ**. Cùng lý do `dump_ms` đã bị trừ từ
  ticket #26: `cycle_ms`/`queue_ms` vẫn chứa dump của lần trước, đừng nói chúng "đã sạch".
  Kèm: cổng **không được đếm bước khi mask rỗng** (`CongMat.bo_qua()` xoá `_dem` nhưng giữ
  `cho_phep_bam_mat` — `reset()` thì xoá luôn quyết định "được phép bám mặt" của người chọn ô).

- **Triệu chứng "đưa vật ra khỏi khung → bám sang MẶT" đã ĐO ĐƯỢC: 3,90 % số bước, không phải cảm tính.**
  Đo 29-11 bằng `scripts/do_bam_sang_mat.py` (thuần `cv2` + YuNet, **không nạp SAM**: dựng ô từ
  `center_x/center_y/bbox_w/bbox_h`, chấm `diện tích(ô∩mặt)/diện tích(MẶT) ≥ 0,5` trên chính frame
  `_web.mp4`, ánh xạ bước→giây cộng dồn `latency_ms` rồi nhân `ti_le_bu`): **27/48 phiên · 820 mẫu ·
  32 mẫu phủ mặt = 3,90 %** (19 mẫu trong đó model vẫn trả mask), artifact
  `data/do_bam_sang_mat_2026-11-28_metrics.json` (`git_rev 2747538`, `git_dirty_code=false`).
  Toàn máy (thêm 20 CSV **chưa commit**) là **43/68 · 1 385 mẫu · 9,17 %** — **đừng trích** số đó từ
  clone sạch. Tách "chọn mặt" (ô **đầu** đã phủ mặt, hợp lệ) khỏi "trôi sang mặt": pool này có **0 phiên
  chọn mặt** ⇒ 32/793 = **4,04 %** là trôi thật. Phiên tệ nhất `demoip_1127-220002` **21/40 = 52,5 %**;
  ảnh kiểm bằng `data/tmp_bam_mat/anh.py` (bước 25 và 144, vật là **điện thoại**) cho thấy ô **đã phình
  sang mặt từ bước 25** rồi nằm trọn trên mặt ⇒ trôi bắt đầu sớm, không phải "nhảy" một lần.
  **Ba điều cấm suy diễn:** (a) đây là **baseline TRƯỚC** khi cổng MẶT chạy trên đa số phiên, **không**
  phải "cổng có ích"; (b) `mask_area > 0` là diện tích **model trả**, không phải thứ được VẼ, và **không
  CSV nào có cột `bam_mat`** (0/93 file) ⇒ muốn đo hiệu quả cổng phải thêm cột per-step trước; (c) "ô
  phủ mặt" ≠ "bám sai" — người dùng có thể cố ý chọn mặt, nên phải tách bằng bước đầu.

- **`mat_phu/mat_chua/mat_tam` (thêm 29-11) là số DÁN LẠI ở NỬA số bước — nay CSV tự khai bằng `mat_moi`.**
  `CongMat(moi_buoc=2)` chỉ dò YuNet mỗi 2 lần gọi rồi dùng lại danh sách mặt của bước trước ⇒ cột "từng
  bước" thực chất là trạng thái dán lại (ca `binh2`: `mat_phu = 0,626` mà dò lại trên chính frame đó ra
  `phu_mat = 0,0`). Đo 30-11 (replay `CongMat` trên clip chai tím, `--moi-buoc 1` vs `2`, artifact
  `data/cong_mat_moi_2026-11-30_demoip-*_moi{1,2}_metrics.json`): **118/236** bước là dán lại
  (`demoip-khong-reid`), **71/141** (`demoip-co-reid`) ⇒ chấm recall **chỉ được** dùng bước `mat_moi = 1`
  (`scripts/do_hieu_qua_cong_mat.py` đếm riêng `*_dan_lai` và in `recall_gop` = mẫu số gộp, để so được với
  số công bố trước 30-11). Trên **clip này** dán lại KHÔNG đổi phán quyết: `moi_buoc 1` và `2` cùng cho
  **7 bước ẩn (154–160)** và `đạt thô 10` ⇒ con số 7/32 đã công bố không phải artefact dán lại (nhưng vẫn
  là con số của tiêu chí KHÁC, bullet dưới).
- **"Bỏ sót 25/32" là so HAI TIÊU CHÍ, không phải 25 lần bỏ sót — và hạ `chua` xuống 0,5 cũng không cứu.**
  Đo 30-11 (`data/cong_mat_theo_buoc_2026-11-30_metrics.json`, `git_dirty_code = false`, `git_rev` đọc
  **trong** file, 12 lượt): 32 bước là "∩/diện tích **MẶT** ≥ 0,5" của `cham_o_tren_chai.py`, còn luật cổng đòi thêm
  `chua ≥ 0,6` (phần **MẶT** nằm trong ô) ⇒ chỉ **10/32** bước đạt luật, **22 bước bị TIÊU CHÍ chặn**
  (`chua` 0,26–0,55 — mặt TO HƠN ô). Trong 10 bước đạt luật, cổng ẩn **7**; 3 bước không ẩn là **140, 268**
  (lẻ từng bước, chưa đủ `so_buoc = 2`) và **153** (bước chờ xác nhận) ⇒ đại lượng đúng để phát biểu là
  **7/10 bước đạt luật**, còn đại lượng triệu chứng vẫn là **32/215 bước ô phủ mặt mà cổng KHÔNG ẩn** —
  **cấm** đọc "25/32" thành recall của cổng. Đường cong ngưỡng (`tam ∧ phu ≥ 0,5 ∧ chua ≥ X`, mặt dò tươi):
  `X = 0,5` → **14** bước, `0,6` → **10**, `0,7/0,8/0,9` → **1** ⇒ hạ `chua` không chữa được triệu chứng
  (muốn bắt phần lớn 32 bước phải xuống dưới 0,55 — đúng ca ngược mà hiệu chuẩn 28-11 dùng `chua` để loại),
  **cấm** hạ ngưỡng theo một clip. Cột **đuôi**: đoạn ẩn duy nhất dài **7 bước liền** (không phải nhấp nháy)
  ⇒ cổng nhả là HUD tô đặc lại đúng trên mặt ở bước kế. Đường `--reid`/`reid-object`: **0** bước đạt luật,
  **0** ẩn trên cả 5 lượt (141–329 bước chấm) ⇒ cổng MẶT không thay được `--reid`. Log:
  `docs/task/30-11-2026-mat-moi-va-cham-lai-cong-theo-buoc.md`.

- **Mọi cột của MỘT bước phải lấy từ `StampedResult`, KHÔNG từ `worker.bam_mat()`/`do_gan_day()`/`track_cos()`…**
  Đường `--smooth` từng đọc khoá **sau** khi publish, mà publish xong worker chạy `kiem()`/re-ID cho kết quả KẾ
  TIẾP ⇒ dòng CSV của bước N mang số của bước **N+1** (có từ 28-11 cho `bam_mat`; **đo** 30-11: 3/13 dòng của
  một phiên khoẻ lệch ở 9 cột re-ID), và HUD (`:548` cũ) với CSV (`:597` cũ) có thể lệch nhau. Nay
  `StampedResult` chốt `bam_mat` + `gan_day` + `reid` (9 khoá) **một khoá, một chỗ** lúc publish; bước KHÔNG
  chấm cổng ghi `{}` = "chưa chấm" (không phải số nhớ từ bước trước), và `moi is None` ⇒ `mat_n` ghi **TRỐNG**
  (`n_mat = 0` của `_gan_day_rong()` là "danh sách mặt RỖNG", không phải phép đo).
  CSV có cột **CUỐI** `buoc_seq` (= `StampedResult.seq`) ⇒ 4 cột cổng MẶT của dòng đến từ CÙNG một lần suy
  luận. **`buoc_seq_lech > 0` KHÔNG phải "race quay lại"**: `buoc_seq` sinh từ cùng stamp nên dòng lệch cũng
  mang đúng số của nó — đại lượng đó chỉ đo "vòng hiển thị BỎ một lần publish" (chuyện bình thường khi vẽ
  chậm hơn suy luận, vd 250 ms/bước), `n < 2` ⇒ chưa kết luận. Khoá hồi quy của race là test tầng worker
  (`tests/test_smooth_display.py::TestCongMatChotTheoBuoc` + `TestDongCsvKhopBuoc` monkeypatch 8 accessor của
  worker thành `raise`), **đã diễn tập ĐỎ**: bỏ snapshot ⇒ **3** test đỏ; bỏ nhánh "không chấm ⇒ `{}`" ⇒ 1 đỏ;
  ghi `mat_n` thẳng ⇒ 1 đỏ.
  Kèm: `run_info` đường CLI nay có `cong_mat_hieu_luc` (`True` có model · `False` cổng **CÂM** · `None` =
  chưa dò tới YuNet lần nào), `cong_mat_cham_n` = **số bước WORKER đã HỎI cổng**
  (`InferenceWorker.cham_cong_n()` — đếm cùng nguồn với `hieu_luc`, KHÔNG đếm ở vòng hiển thị: đếm ở
  vòng đó thì `hieu_luc = true` + `cham_n = 0` vẫn xảy ra, đúng vẻ ngoài "thoát trước khi chọn ô";
  review 30-11 P2-1). Hệ quả phải đọc kèm: nó có thể **LỚN HƠN `processed`** (không bị chặn bởi nhịp
  vẽ và `None` = **không có cổng / chưa đo** (KHÔNG phải "0 bước"). Còn
  `cong_mat_tat_do_o_chon` = ô CHỌN **đã từng** phủ mặt ⇒ cổng bị tắt. Đọc đúng ba khoá đó:
  `cong_mat: false/null` ⇒ cổng không bật; `true` + `cham_n = 0` ⇒ phiên thoát **trước khi chọn ô**;
  `true` + `cham_n > 0` + `hieu_luc = null` ⇒ cổng **sống nhưng chưa bước nào dò tới YuNet** (mask rỗng /
  ô suy biến — đúng ca mà ticket cũ ghi nhầm là "không thể"; chỉ xảy ra khi `chon()` **chưa chạy**, tức
  `_can_chon_cong = False` — `chon()` gọi `detect()` nên phiên chọn ô bình thường có `hieu_luc` ngay); `true` + `hieu_luc = true` + `bam_mat_n = 0`
  ⇒ **chưa gặp mặt** *hoặc* **cổng đã bị tắt vì ô chọn phủ mặt** ⇒ phải đọc `cong_mat_tat_do_o_chon` mới
  tách được. `cham_n` là số bước **worker đã HỎI cổng**, **không** phải số bước dò được mặt (cấm
  dùng làm mẫu số recall) và **không** phải số bước vòng hiển thị đã tiêu thụ.
  Đường **headless** cho cả ba khoá `None`, không phải `0`/`False` (review 30-11, P2-C + P3 vòng 4/5).
  Log: `docs/task/30-11-2026-chot-so-cong-mat-theo-dung-buoc.md`.

- **Cổng XÁC MINH của re-ID phải chấm bằng BỘ NHỚ CUỐN, KHÔNG phải NEO — đã đo, đừng "sửa" lại.**
  `_verify_ok` chấm `best_match(self._obj_refs, sig)` (cửa sổ 8 frame) chứ không phải `cos_voi_neo`;
  nghe ngược trực giác (bộ nhớ cuốn "tự so với chính nó") nhưng đó là thứ đang cắt phantom. Đo
  02-12 trên `data/clip_be2.mp4` (441 frame, GT `docs/gt/vat_be_vaolai` có `gt_rong` 258/270/300),
  **2 lần/nhánh, số trùng khít**: bản **NEO** để **74/85** frame vẫn vẽ mask trong cửa sổ vật vắng
  253–337 (chuỗi liên tiếp **73** frame) và nhận lại đúng ở **f348**; bản **bộ nhớ cuốn** chỉ
  **25/85** (chuỗi **1**) và nhận lại đúng ở **f344**. Nguyên nhân: `track_cos` (cos với neo) của
  **vùng tường** ở f270 = **0,952**, f336 = **0,934** (ngưỡng 0,75) ⇒ cổng NEO **PASS** vùng sai, đúng
  kết luận 21-11 "mask-cos vùng sai 0,752–0,989, không tồn tại θ tách được"; còn cos với bộ nhớ cuốn ở
  f266 = **0,636** < 0,75. Artifact `data/verify_neo_2026-12-02_metrics.json` (7 dòng, mỗi dòng có
  `lenh`/`git_rev`/`do_luc`/`loadavg_1m`; `git_dirty_code = true` ở MỌI dòng vì worktree dùng symlink cho
  `models/data/samurai` ⇒ **phân biệt nhánh bằng cột `nhan`**, đừng bằng `git_dirty_code`). Log:
  `docs/task/02-12-2026-cot-ly-do-va-bac-cong-xac-minh-bang-neo.md`.

- **Cột CSV `ly_do` (02-12) trả lời "cổng NÀO giết ứng viên cuối cùng" — và nó cho thấy FP sinh ở cổng
  NHẬN, không phải cổng xác minh.** Trên `clip_be2` (2 lần chạy, trùng khít): `nhan` 26 · `xac_minh_truot`
  24 · `cho_xac_nhan` 27 · `diem_thap` 10 ⇒ chuỗi `nhan → xac_minh_truot` lặp **24** lần (cổng nhận cho
  tường lọt với cos **của bộ nhớ cuốn** ≥ 0,75, cổng xác minh dọn 1 frame sau). Muốn bắt FP **tại lúc
  nhận** thì sửa `_match_object`/`_confirm`, **không** phải `_verify_ok`. `ly_do` là telemetry thuần:
  thêm cột không đổi hành vi (26 `reacquired`, 25/85 frame, `mIoU 0,7793` — **trùng khít** bản trước khi
  thêm cột). **TRỐNG có BỐN nghĩa** (frame TRACKING / cue MẶT / detector chưa `_confirm` / "có ô mà không
  cổng nào đếm được") ⇒ **đừng** lọc `ly_do == ""` thành "frame không tìm lại"; đó đúng là ca FN cột này
  sinh ra để phơi. Tên `ly_do` cũng tồn tại ở `shown.csv` (cổng LK) và `status.json` (`suc_khoe.ly_do`) —
  ba nghĩa khác nhau.

- **ĐƯỜNG QUỸ ĐẠO ĐÃ BỊ XOÁ HẲN KHỎI HUD từ 03-12 (lượt 2); "nghi đổi đối tượng" đổi VÀNG → ĐỎ.**
  Người dùng yêu cầu hai lần: lần đầu "bỏ cái đường tím đi" (⇒ đổi mặc định sang TẮT), lần hai
  "bỏ hết các đường tím đi theo vậy đi cho đở dựt" (⇒ **xoá code vẽ**). Trạng thái hiện tại:
  `Visualizer.render` **không còn** khối `cv2.polylines`/`cv2.circle`; `live_tracking._annotate`
  **không còn** vòng `cv2.line`; `_COLOR_TRAJECTORY` **đã xoá** khỏi `src/visualizer.py`.
  `show_trajectory`, `max_trajectory`, `trajectory_seconds` (và API `max_trajectory`) vẫn tồn tại
  nhưng là **NO-OP cho HUD** — giữ để lệnh/artifact/UI cũ không vỡ; test khoá đúng điều đó
  (`test_co_show_trajectory_la_no_op`, `test_bat_co_cung_KHONG_ve_duong_tim_tren_web`). Điểm vẫn
  được THU vào `_trajectory`/`_trail` vì `scripts/make_trajectory_media.py` dựng **ảnh quỹ đạo
  offline cho báo cáo** (yêu cầu 5 của đề cương) ⇒ **đừng xoá phần thu điểm** khi dọn code.
  **Còn nợ, phải nói kèm khi ai hỏi "đã hết giật chưa":** lý do người dùng đưa ra là "cho đỡ giựt"
  nhưng **CHƯA đo** mức giảm (`scripts/measure_hud_jitter.py` phải chạy trước/sau trên cùng phiên);
  đã bỏ được một phép vẽ polyline mỗi frame, không chứng minh được nhịp phát tăng.

- **Màu/nét của ô cảnh báo (03-12):** Người dùng yêu cầu
  bỏ "đường tím" và chuyển ô nét đứt cảnh báo sang đỏ. Đổi ở 4 tầng phải cùng lúc, nếu không HUD
  và artifact nói hai chuyện:
  (a) `Visualizer.__init__(show_trajectory=False)` + `config.DEFAULTS["show_trajectory"]=False` +
  `configs/default.yaml: show_trajectory: false`; `--hide-trajectory` **giữ nguyên** để lệnh cũ tái
  lập được. (`--show-trajectory` vẫn parse được nhưng là **no-op** — xem bullet "ĐƯỜNG QUỸ ĐẠO ĐÃ
  BỊ XOÁ HẲN" ở trên.)
  (b) đường worker (`src/live_tracking.LiveTrackConfig.show_trajectory=False`) — trước 03-12 nó
  **luôn** vẽ `cv2.line(..., (255,0,255))` cứng trong `_annotate`, không có cờ nào; nay đọc
  `self._cfg.show_trajectory`. Điểm vẫn được THU vào `_trail` (rẻ) để bật lại không phải sửa chỗ ghi.
  (c) `_COLOR_NGHI` (0,215,255) → **(0,0,255)**: ô nét đứt và "nghi"/"chưa xác minh" giờ CÙNG màu đỏ
  với `_COLOR_BOX`; thứ phân biệt là **nét đứt vs nét liền**, không phải màu.
  **Hệ quả phải nói kèm:** `scripts/measure_hud_jitter.py` dò màu ⇒ `pct_net_dut` (đếm vàng) **luôn
  0** trên video quay từ 03-12, còn `pct_o_do` gộp cả ô đặc lẫn nét đứt. Đoạn mã đó đã ghi rõ giới
  hạn; muốn đo lại phải đổi phép dò sang "mật độ pixel đỏ" (nét đứt thưa hơn ô đặc) chứ đừng đọc
  `pct_net_dut` như số của video mới.
  (d) Câu chữ ở `web/src/live.ts`, `src/api/schemas.py`, `docs/demo-ngay-mai.md` **bỏ** chữ "màu vàng"
  (nếu không, lần đổi màu sau lại làm câu này sai). Test khoá: `test_mac_dinh_khong_ve_quy_dao`
  (CLI) + `test_bac_co_thi_ve_lai_quy_dao` (đối chứng dương); các test cũ kiểm "kênh G > 180" đã đổi
  sang "kênh R > 200".
  **3 lỗ mà review độc lập (03-12) bắt được — loại lỗi "cờ tồn tại nhưng không có đường đi":**
  `live_tracking` viết cứng `(255,0,255)` thay vì `_COLOR_TRAJECTORY`; `build_live_worker_command`
  **không có** tham số quỹ đạo ⇒ `--show-trajectory` của worker là cờ chết với phiên spawn từ web;
  và khi **cả hai** cờ cùng truyền thì `_cfg_tu_cli` trả `True` còn `main()` AND với `not hide` ra
  `False` (hai câu trả lời cho một câu lệnh — chốt: HIDE thắng ở CẢ hai chỗ). Bài học chung: thêm
  một cờ CLI thì phải đi hết **argparse → config layer → từng hàm dựng lệnh → nơi tiêu thụ**, và
  mọi cờ mới cần một test "bật được" chứ không chỉ test "mặc định tắt".

- **"Mất dấu rồi bám vào MẶT": nguyên nhân là dải `score ∈ (−1, 0]`, không phải cổng MẶT — đã sửa 04-12
  ở TẦNG ENGINE.** Đo phiên thật `demoip_1204-083301` (269 bước, `--no-reid`, `--cong-mat` bật):
  **23/201** frame có mask vẽ ra là ô phủ khuôn mặt, và **23/25** frame có `score ≤ 0` là ô phủ mặt;
  `score` ô phủ mặt **−0,54…−1,00** so với ô đúng vật **trung vị 3,85 / p05 0,76** (tách hoàn toàn).
  Ba tầng nhân quả, đừng chỉ sửa tầng đầu:
  (a) SAM 2 chỉ zero-hoá mask ở `min_obj_score_logits = **−1**` (`sam2_base.py:398`) ⇒ dải (−1, 0]
  vẫn trả mask dù model không tin có vật;
  (b) `--lost-score-threshold` chỉ được đọc trong `src/reid.py:774` (`ReIdSession.step`) nên đường
  `./run demoip --no-reid` **không đọc** — cờ chết trên đúng đường demo;
  (c) **vì sao "vá tầng vẽ" là vô ích** — `sam2_base.py:677-679` lọc ký ức bằng `obj_score > 0` rồi
  **luôn** thêm frame ngay trước: `if frame_idx-1 not in valid_indices: valid_indices.append(...)`
  (BỎ QUA bộ lọc) ⇒ frame mặt vẫn vào bộ nhớ và nuôi frame sau. Phiên trên lặp **11 chu kỳ**
  "bám mặt 1–7 bước → mất → bám mặt" đúng khớp cơ chế này.
  **Cách sửa đã ship:** `--min-obj-score-draw` (mặc định **`None` = TẮT** ở `tools/run_live.py`, bật
  `0` trong `./run demoip`) — `TrackerEngine._propagate_one` **vứt mask** khi
  `mask.any() and score <= ngưỡng`, đặt ở ENGINE để CLI/web/có-không-re-ID đi qua CÙNG một luật.
  Vì sao không đặt ở tầng vẽ: mask sai vẫn bị nạp vào ký ức (mục c).
  **Cấm trích "giảm X %" từ phép đo đã làm:** phép A/B đầu tiên chạy trên `demoip_1204-083301.mp4` —
  đó là **video ĐÃ VẼ HUD** (mask/ô in sẵn) nên model bám vào chính vết vẽ; số "6,4% → 1,1%" là của một
  thí nghiệm hỏng. Muốn có số phải quay **clip THÔ** rồi chạy `scripts/ab_min_obj_score.py --ghi` /
  `--chay`. Hai frame `f60`/`f152` có `score ≤ 0` mà `mat_phu = 0` (nghi vật thật bị cắt mép khung) ⇒
  xem ảnh trước khi nâng ngưỡng khỏi 0.
  Kèm: **cùng một lỗi "cờ chết" đã mắc HAI lần** (`show_trajectory` 03-12, rồi `min_obj_score_draw`
  04-12): thêm khoá vào argparse là chưa đủ — `_cfg_tu_cli` phải có khoá đó, nếu không
  `merge_cli_overrides` bỏ qua im lặng. Mỗi cờ mới cần test "cờ ĐI ĐƯỢC vào config", không chỉ test
  "parser nhận".

- **`NGUONG_PHU_MAT` GIỮ 0,6 — đã đo việc hạ xuống 0,5 và nó KHÔNG có tác dụng (04-12).** Người dùng
  yêu cầu hạ sau khi thấy phiên `demoip_1204-100103` còn 4 frame ô phủ mặt; đã hạ, đo, rồi **revert**.
  Số đo trên **7 phiên / 2 850 bước có số của cổng** (`mat_phu`/`mat_chua`/`mat_tam` trong CSV):
  `chua ≥ 0,6` ẩn **297** bước; `chua ≥ 0,5` ẩn **301** — chênh **+4 bước (+1,3 %)**. Chỉ **2/7 phiên**
  đổi (`1201-183633` 0→2, `1204-083301` 6→8); **5 phiên còn lại y hệt**, gồm cả 2 phiên người dùng vừa
  test (`100103`, `102259` — cả hai 0 bước ở CẢ hai mức).
  Lý do cổng không bắt thêm được: nó cần **`SO_BUOC_XAC_NHAN = 2` bước LIÊN TIẾP**. Phiên `100103`
  chỉ có 4 frame phủ mặt **rải rác** (không cặp nào liền nhau) ⇒ hạ `chua` xuống 0,3 vẫn 0 cặp. Muốn
  cổng bắt được thì phải hạ `SO_BUOC_XAC_NHAN` (đo 28-11: báo oan `223612` 0,5→0,8 %, `074451`
  0,4→0,7 %) hoặc dùng luật khác — **cả hai đều cần đo nhiều phiên trước khi đổi**.
  Cái giá của 0,6 đã có bằng chứng: báo oan `223612` 3,6 %→0,5 %, `074451` 3,3 %→0,7 % là **nhờ** 0,6.
- **Phiên `demoip_1204-102259` (bút bi) KHÔNG phải lỗi cổng MẶT — là lỗi ĐỘ PHÂN GIẢI + ô chọn sai.**
  File có **2 đoạn** liên tiếp (frame_idx reset 1 lần): đoạn 0 = 288 bước (bút bi) **183/288 = 63,5 %**
  bước ô phủ mặt; đoạn 1 = 432 bước (remote) **109/332 = 32,8 %**. Nhưng cổng đã ẩn **287 bước** —
  **giống hệt nhau ở `chua` 0,6 và 0,5** ⇒ cổng đã làm hết việc của nó; ô vẫn phủ mặt vì **ô quá TO**.
  Ảnh kiểm: bút bi chỉ ~15×60 px nhưng ô đỏ **50×214 … 100×214** ⇒ ô nuốt cả bàn tay + một phần mặt
  (`mask_area` 1 500–18 000 px cho vật ~900 px). Ở `image_size 192`, bút bi còn **~4,5×18 px** — model
  gần như không thấy nên bám vùng texture mạnh nhất gần đó (tay/mặt) với `score` CAO (3–19, không âm)
  ⇒ `--min-obj-score-draw 0` **không chặn được** (nó chỉ chặn khi model KHÔNG tin có vật).
  Hệ quả đọc số: **đừng dùng vật < ~40 px ở `image_size 192` để đánh giá cổng/bám**; muốn bám vật nhỏ
  phải lên 320 (chậm 1,8–2,5×) và đo lại 3 lần, hoặc vẽ ô SÁT vật (đừng ôm bàn tay).
  Kèm: `ti_le_thoi_luong` của phiên này là **0,884** (video 80,2 s vs nhịp phát 90,8 s) vì 720 bước
  nhưng **1 887** lần vẽ (2,6 frame/bước) — phiên có ≥2 đoạn thì tỉ lệ này không còn nghĩa "đúng nhịp".

- **`--box-smooth-tau-ms` phải chọn theo NHỊP BƯỚC VOS, không phải một số cố định (đo 04-12).** Quy
  luật đo được: τ nên ≈ **0,4–0,8 × một bước VOS**. Vượt **1×** bước thì ô **trễ tích luỹ**, đuổi
  không kịp, hiệu số vượt ngưỡng SNAP (`0,25 × đường chéo`) ⇒ **SNAP liên tục và cú nhảy còn TO
  hơn** — đúng nghịch lý đã đo, nên "tăng τ cho mượt" là sai hướng nếu tăng quá tay.
  Mô phỏng chính dãy ô của 2 phiên, **đã đối chiếu với bản ghi thật** (cùng cấu hình τ=125 trên
  `demoip_1204-104530`: mô phỏng max 202,40 px vs đo thật **201,65** ⇒ lệch 0,75 px; p95 lệch 2,5 px
  ⇒ mô phỏng dùng được để chọn τ, không cần quay lại chỉ để quyết định):

  | phiên | nhịp | frame hiển thị/bước | τ=125 | τ=250 | τ=400 |
  |---|---|---|---|---|---|
  | `104530` (320, bút bi) | 3,14 bước/s (1 bước 318 ms) | 7 | p95 17,6 · max **202,4** | p95 13,6 · max **32,4** ← chọn | p95 10,8 · max 19,3 (1,26× bước) |
  | `100103` (192, remote) | 9,09 bước/s (1 bước 110 ms) | 3 | p95 18,8 · max **40,6** ← chọn | p95 14,6 · max 28,6 | p95 11,5 · max **206,2** ← tệ hơn |

  ⇒ τ đúng cho 192 (125) lại là τ tệ cho 320 (202 px), và ngược lại. Vì thế `run` (case `demoip`)
  dò `--image-size` trong `$*`: **320 → τ=250**, không truyền gì → chèn `192` + τ=125, **mức khác
  (160/512…) giữ nguyên của người dùng và τ=125** (chưa đo nên không đoán).
  Bẫy đã sập khi làm: bản đầu luôn chèn `${_size:-192}` ⇒ `--image-size 512` bị **NUỐT thành 192**
  (bắt được nhờ diễn tập 5 tổ hợp cờ trước khi commit). `run_info` ghi `box_smooth_tau_ms` nên
  kiểm được phiên chạy đúng τ nào; muốn tái lập số cũ thì truyền tường minh.
  **Chưa đo trên bản ghi thật ở 320/τ=250** — con số 32,4 px là mô phỏng (dù mô phỏng đã khớp thật ở
  τ=125). Muốn trích vào báo cáo thì phải ghi 1 phiên 320 với τ=250 rồi chạy `measure_hud_jitter`.

- **320 KHÔNG đáng cho demo CPU này — A/B đo 04-12 trên `clip_be2` (có GT), 2 vòng chèn kẽ.**
  192 vs 320 (cùng `vos_every=3`, `--no-reid`, bbox `197,136,134,254`, 441 frame; artifact
  `data/ab_2026-12-04_1207_metrics.json`):
  `vos_ms` **108,25 ± 14,07** vs **301,4 ± 53,17** (chênh 193 ms, ngưỡng nhiễu 75 ⇒ **192 tốt hơn**);
  nhịp mask **7,95 ± 1,63** vs **2,35 ± 1,63** lần/s (⇒ **192 tốt hơn**); FPS phát không kết luận
  được (bị chặn trần); tuổi mask p95 chênh 843 ms nhưng nhiễu 1 465 ms ⇒ **không phân biệt được**.
  Chất lượng: mIoU **0,8465 @192** vs **0,8271 @320** nhưng **chỉ n=2 frame GT** (`docs/gt/be2_lan2`
  có đúng frame 0 và 344) ⇒ **chấm chỉ để tham khảo, KHÔNG kết luận được**. Mask ngoài GT 4,4 % → 1,9 %
  (mask "gọn" hơn ở 320, không phải "đúng" hơn).
  ⇒ 320 chậm **2,8×**, mask thưa **3,4×**, mà **không** cải thiện mIoU ⇒ cái người dùng gọi là "lag" ở
  320 chính là **nhịp mask 2,35 lần/s**, không phải τ. Và 320 **cũng không cứu vật nhỏ**: bút bi vẫn bị
  ô 35×204 nuốt cả tay (xem bullet `demoip_1204-102259`) — vật nhỏ cần **ô vẽ SÁT**, không phải model
  phân giải cao.
  **Giữ nhánh 320** trong `run` làm tuỳ chọn (kèm τ=250 đã đo): nó sẽ đáng thử lại **nếu có GPU** —
  Colab T4 đo được 49,6 ms/frame (≈6× rẻ hơn) nên 320 ở đó rẻ hơn nhiều trên CPU này. **Mặc định vẫn
  192**; đừng đổi mặc định khi chưa đo trên GPU.
