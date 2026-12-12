# Ngày 12-12-2026 — Thanh tua video upload để TÌM FRAME CÓ VẬT

## 🎯 Mục tiêu
Người dùng: *"video upload để nó tracking thôi, khi video có các thanh tương tác với video như tua qua
gì đó nha, để tìm frame có vật á"*.

Hai việc: (1) thêm thanh tua cho video upload, (2) nêu rõ ràng buộc tốc độ. **Không** tăng tốc upload
(vì `run_live.py` không có LK — đổi `vos_every` sẽ làm mask cũ ở 2/3 frame, sai khi chấm điểm).

## 📥 Input
- `web/src/App.tsx` bước 2 chỉ render `<SelectionCanvas src={previewUrl(jobId)}>` = **frame 0 duy nhất**.
- `src/api/adapters/cv2_probe.py:34` `frame_jpeg(index)` đã đọc được frame bất kỳ (nhưng UI không gọi).
- Backend **không có** endpoint trả tổng số frame ⇒ UI không có số để vẽ slider.
- Đo (12-12): upload 400 frame @192 = **49,0 / 50,4 / 50,1 s** — chậm hơn realtime ~3×.

## 🔨 Công việc đã thực hiện

### 0. Đo TRƯỚC khi thiết kế (quyết định kiến trúc)
| đại lượng | số đo | ý nghĩa |
|---|---|---|
| `frame_jpeg()` mỗi lần gọi | **6,8 – 17,0 ms** | mở lại `VideoCapture` mỗi request vẫn chấp nhận được cho thao tác người |
| `CAP_PROP_FRAME_COUNT` trên `clip_be2` | **444** | khớp **chính xác** với đếm bằng cách đọc hết 444 ⇒ tin được |
| seek tới frame 10/100/250/400 | **đúng từng frame** | `CAP_PROP_POS_FRAMES` không lệch keyframe trên H.264 này |

### 1. Backend: `probe_info()` (ports & adapters, ADR-0005)
- `src/api/ports.py::VideoProbe.probe_info` — port mới, trả `{frames, fps, width, height}` hoặc `None`.
- `src/api/adapters/cv2_probe.py::probe_info` — hiện thực bằng `VideoCapture`. Trả **`None` khi
  `frames <= 0`** (file hỏng/đang ghi): trả `{"frames": 0}` thì UI vẽ slider 1 nấc và người dùng tưởng
  video rỗng — đúng bẫy "0 ≠ chưa đo" của AGENTS §6.
- `src/api/service.py::video_info` + `schemas.VideoInfo` + field `video` trong `JobStatusResponse`
  (**không** endpoint riêng: UI cần ngay khi có job, và nó không đổi trong vòng đời job ⇒ thêm
  request chỉ làm UI chậm).
- `routes._to_status_response(view, video=...)`; đọc `probe_info` **có bọc `try/except`** — video hỏng
  không được làm sập cả endpoint trạng thái (mất cả tiến trình lẫn nút bấm vì một slider).

### 2. Frontend: `timeline.ts` (hàm thuần, test vitest)
`maxFrameIndex` (frames−1), `canScrub` (≥ 2 frame), `clampFrame` (nhận cả CHUỖI từ `<input range>`),
`formatTimecode`, `frameLabel`. Kẹp biên ở MỘT chỗ: sai một đơn vị (`frames` vs `frames-1`) là người
dùng kéo tới cuối mà không bao giờ thấy frame cuối — lỗi im lặng.

### 3. Frontend: `components/FrameTimeline.tsx`
Slider theo **SỐ FRAME** (không theo giây — `fps` danh nghĩa của video VFR có thể sai), nút ±1/±10,
nhãn `frame N / tổng · m:ss`. **Không render gì** khi `canScrub` sai.

## 📤 Output / Kết quả
- **E2E Chrome thật: PASS 75/75** (trước phiên này 71), gồm 5 mục mới:
  - `video thật ⇒ HIỆN thanh tua`
  - `nhãn nói rõ frame hiện tại / tổng` — `frame 0 / 19 · 0:00`
  - `kéo thanh tua đổi số frame` — `0 → 5`
  - **`kéo ĐỔI ẢNH thật`** (so bytes screenshot, không chỉ so số)
  - `canvas vẫn đúng cỡ 160×120 sau khi tua`
- `./run lint` sạch · `./run webtest` **125 passed** · `npm run build` OK ·
  `./run test` **2869 passed**, 7 deselected (464 s).
- **Diễn tập ĐỎ**: cả 5 mục E2E mới đều đỏ khi tắt `FrameTimeline` (đã chạy bản `false &&` → PASS,
  bật lại → các mục mới xuất hiện và xanh).

**File thay đổi:**
- `src/api/ports.py`, `src/api/adapters/cv2_probe.py`, `src/api/service.py`, `src/api/schemas.py`,
  `src/api/routes.py` — `probe_info` + `VideoInfo` + field `video`.
- `web/src/timeline.ts` (mới), `web/src/timeline.test.ts` (mới, 17 test), `web/src/api.ts`
  (`VideoInfo`), `web/src/components/FrameTimeline.tsx` (mới), `web/src/App.tsx`, `web/src/styles.css`.
- `tests/test_api_routes.py` (+2 test hành vi), `scripts/e2e_web.js` (+5 mục).
- `tests/test_api_routes.py` cũng cập nhật shape hợp đồng (`video` là field mới, giá trị `null` với
  fixture video giả).

## 🐞 Vấn đề gặp phải & cách xử lý

### BUG THẬT do E2E bắt: ô chọn ra **24×24** thay vì 48×48 (đúng một nửa)
Đây là bài học đáng ghi nhất phiên này, và nó xảy ra **hai lần với hai nguyên nhân khác nhau**:

1. **Lần 1 — `key` trên `SelectionCanvas`.** Tôi đặt `key={previewUrl(jobId, frame)}` "để buộc dựng lại
   khi ảnh khác cỡ". Đổi `key` giữa lúc kéo ⇒ React **remount** canvas ⇒ `mouseup` rơi vào phần tử mới,
   mất mốc `mouseDown`. Ô ra 48×9 rồi 24×24.
   **Sửa:** bỏ `key`. Canvas đã tự nạp lại ảnh trong `useEffect` (theo dõi `src`).
2. **Lần 2 — vị trí thanh tua.** Đặt thanh tua **TRƯỚC** canvas ⇒ thêm một hàng nút đẩy canvas xuống
   đáy khung nhìn ⇒ trình duyệt hiện **scrollbar dọc** ⇒ trang hẹp ~15 px ⇒ `canvas { width: 100% }`
   co lại **giữa lúc đang kéo chuột** (rect lúc `mouseDown` khác lúc `mouseUp`).
   **Sửa:** đặt thanh tua **SAU** canvas (chiều cao khối không đổi trước khi canvas được vẽ), + CSS
   khoá `min-width:0`/`max-width:100%`/`width:100%` cho range (bề rộng mặc định của
   `input[type=range]` là **129 px CỨNG**, `flex-basis:0` một mình không thắng được nó).

**Cách tôi tìm ra (ghi lại vì lần sau nhanh hơn):** bọc `<FrameTimeline>` trong `{false && ...}` ⇒
E2E **PASS** ⇒ thủ phạm là component đó, không phải test. Rồi thử đặt nó xuống dưới canvas ⇒ PASS
⇒ là vị trí, không phải nội dung.

**E2E là thứ duy nhất bắt được** — cả 2 lần đều xanh ở vitest (hàm thuần đúng) mà sai ở trình duyệt
thật. Đúng lý do AGENTS §5 bắt buộc `./run e2e` trước khi báo xong với thay đổi UI.

### Test tôi viết sai kỳ vọng (không phải code sai)
`formatTimecode(443, 30)` — tôi kỳ vọng `0:14`, thực ra `443/30 = 14,77 s` ⇒ làm tròn `0:15`. Đã sửa
**test**, không sửa code (code đúng: hiển thị theo giây nguyên như trình phát video thật).

### `cmd.exe`/Chrome Windows: không debug được Playwright từ WSL
`./run e2e` lái Chrome **Windows** qua `cmd.exe`, còn `playwright` trong `web/node_modules` không có
browser bundled ⇒ không chạy được probe trực tiếp trong WSL. Nên phải dùng phương pháp loại trừ
(bọc `false &&`, đổi vị trí) thay vì đo trực tiếp `boundingBox`. Ghi lại để lần sau khỏi mò.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Chưa làm "tự tìm frame có vật"** (người dùng nói *"để tìm frame có vật"*). Hiện chỉ có tua
      tay. Ba hướng đã cân nhắc, cần người dùng chọn:
      (a) **lưới thumbnail** mỗi N giây (rẻ: `frame_jpeg` 7–17 ms/frame, 20 ảnh ≈ 0,3 s) — thấy được
      vật ở đâu;
      (b) chạy detect trước bằng `_auto_selection` (YOLO-World) trên vài frame mẫu — đắt, cần job riêng;
      (c) đọc `metrics.csv` của job cũ để nhảy tới frame có `mask_area > 0` — chỉ dùng lại được cho
      video đã xử lý.
- [ ] **Chưa tăng tốc upload.** Cần người dùng quyết vì `run_live.py` KHÔNG có LK: đổi `vos_every=3`
      làm 2/3 frame phát lại mask cũ ⇒ nếu video đó dùng để chấm `mIoU` thì số liệu mất nghĩa.
- [ ] Số đo `frame_jpeg` là **n=5 mỗi mốc**, một phiên, chưa có `±`. Nếu cần trích vào báo cáo thì
      chạy lại 3 lần.
- [ ] `vos_every` trong `TrackParams`/schema vẫn là **cờ chết** (UI có ô nhưng `build_command` không
      chuyển xuống). Nên hoặc nối (kèm cảnh báo ở UI), hoặc **xoá khỏi schema** để không ai tưởng nó
      có tác dụng.

## 📚 Tài liệu tham khảo
- `docs/adr/0005-*.md` — ports & adapters (lý do `probe_info` vào port chứ không gọi cv2 từ route).
- `AGENTS.md` §5 (E2E bắt buộc cho UI), §6 (bẫy "0 ≠ chưa đo"), §9.2 (plan 3 ý kiến — đã gọi nhưng
  3 agent đều timeout/lỗi trên máy này nên tôi tự đo và tự quyết, ghi rõ ở log này).
- `docs/task/12-12-2026-upload-cham-hon-realtime-3x.md` — đo tốc độ upload (nền của quyết định
  *không* đổi `vos_every`).

---

## 🔴 Bổ sung (sau 3 ý kiến độc lập) — thanh tua MỘT MÌNH là LỪA DỐI

Ba agent được gọi song song (theo AGENTS §9.2) đều timeout/lỗi trên máy này; một phiên trả về muộn
và bắt được **lỗi P0 thật** mà tôi đã ship. Ghi lại đầy đủ vì đây là bài học lớn nhất.

### Lỗi: pipeline áp ô lên **frame 0**, không phải frame người dùng đã tua tới
`live_pipeline` gọi `engine.start(frame, bbox)` với frame **vừa `read()`** — tức frame ĐẦU TIÊN.
Không có `--start-frame` ở bất kỳ đâu. Nên: tua tới frame 800, vẽ ô ở đó, bấm "Bắt đầu bám" ⇒ ô bị
áp lên **frame 0**, **không lỗi, không log**.

**Chứng minh bằng ảnh** (`.scratch/tb_0_vs_200.jpg`, cắt từ `data/test-binh.mp4` 1517 frame):

| frame 0 | frame 200 |
|---|---|
| **KHÔNG có chai** — chỉ có người | **có chai tím** trên tay |

Trùng với `docs/colab-chay-3-vat.md` đã ghi đúng ca này từ trước. Nên thanh tua tôi vừa ship là
**nửa tính năng nguy hiểm**: nó cho người dùng trỏ vào một frame mà hệ sẽ bỏ qua.

### Đã sửa: chuỗi `start_frame` đi hết đường
```
web/src/api.ts  selectObject(jobId, bbox, startFrame)
  → SelectRequest.start_frame            (src/api/schemas.py)
  → JobService.select(..., start_frame)  (ghi vào job.params)
  → _ALLOWED_INT_PARAMS["start_frame"]   (src/worker/command.py)
  → tools/run_live.py --start-frame
  → FileVideoSource(start_frame=N)       (seek CAP_PROP_POS_FRAMES)
  → run_info.start_frame
```
**Kiểm bằng máy, không chỉ đọc code:**
- `open_video_source("data/test-binh.mp4", start_frame=200).read()` trả **đúng** frame 200
  (so pixel với `cv2` seek trực tiếp: **bằng nhau**).
- `build_command(params={"start_frame": 200})` chứa `--start-frame 200`.
- 3 test mới `TestStartFrameDiHetDuong`; **diễn tập ĐỎ 2/2** (bỏ khỏi allowlist → đỏ; bỏ seek → đỏ).

`run_info.start_frame` phải ghi vì mọi `frame_idx` trong CSV/mask-dump là **tương đối** so với mốc
này — thiếu nó thì `./run miou score` ghép mask với GT **tuyệt đối** ⇒ so lệch frame.

### Đã sửa thêm: đường upload đang mặc định chạy cấu hình đã bị bác
`web/src/components/UploadForm.tsx` để `reid: true` trong khi:
- `./run demoip` (CLI) tắt re-ID từ 23-11 — bảng 2×2 trên clip **có GT**: `binh1` mIoU **0,4236** có
  re-ID vs **0,7794** không; re-ID bịa mask 5/5 frame vật đã cất.
- `./run demoip-reid` bị **khoá cứng `exit 2`** hôm nay sau khi người dùng tự chạy và báo *"khi mất
  dấu nó nhận diện tùm lum"*.

⇒ Đường web đang chạy đúng cấu hình đã bị bác. Đổi `reid: false`, và nhãn checkbox nay **nói rõ đánh
đổi** (mIoU 0,78 → 0,42, có thể nhận SAI vùng khác) thay vì chỉ "Bật tái nhận diện".

### Chưa làm — cần người dùng quyết
| việc | vì sao chưa làm | chi phí |
|---|---|---|
| **Lưới thumbnail "tự tìm frame có vật"** | người dùng nói "để tìm frame có vật"; hiện chỉ tua tay | 2–3 h (rẻ: `frame_jpeg` 7–17 ms/ảnh) |
| Tăng tốc upload (`vos_every=3`) | `run_live.py` **không có LK** ⇒ 2/3 frame phát lại mask cũ; nếu video dùng chấm `mIoU` thì số liệu mất nghĩa | 1 h |
| `Semaphore` + resize cho `/preview` | video 4K × 40 request song song = **6 899 MB** ⇒ OOM giết uvicorn (đo bởi agent) | 2 h |
| Test round-trip `frame_jpeg(index=N)` trên clip **VFR** | agent đo: trên VFR đổi tốc độ, seek sai **11/20** vị trí mà `cap.get()` vẫn báo đúng ⇒ **hỏng im lặng**; repo chưa có fixture VFR | 3 h |

**Gate sau khi sửa:** lint sạch · `webtest` 125 passed · `npm run build` OK · e2e **PASS** ·
pytest nhóm liên quan xanh. Commit `ae2e818`.

---

## ✅ Kiểm chứng P0 bằng SAM 2 thật (vòng review 2)

Review độc lập thứ hai đo đúng chỗ tôi chỉ suy luận. Chạy lại để có số của chính phiên này
(`data/clip_be2.mp4` + GT `docs/gt/be2_lan2`, `@192`, **n=1/cấu hình**):

| ca | ô chọn | mask_area | **mIoU** |
|---|---|---|---|
| A | ô suy từ **GT f0** áp lên f0 | 23 225 px | **0,8742** |
| B | ô suy từ **GT f344** áp lên **f0** (ca người dùng tua, KHÔNG `start_frame`) | 70 664 px | **0,2951** |
| C | ô f344 + **`start_frame=344`**, chấm vs GT f344 | 90 529 px | **0,8516** |

⇒ Vá của tôi đưa **0,2951 → 0,8516 (+0,5564)**, gấp **4,5×** ngưỡng nhiễu GT của chính clip
(`1 − IoU(GT,GT) = 0,1228`) ⇒ **khác THẬT**, không phải nhiễu. Đây là bằng chứng định lượng rằng
`--start-frame` không phải "thêm cho đủ" mà là thứ quyết định tính năng có nghĩa hay không.

**Giới hạn phải nói kèm:** `n = 1` mỗi cấu hình, và GT `be2_lan2` chỉ có **2 frame** (0 và 344)
⇒ chỉ so sánh **trong cùng phiên**; cấm phát biểu "chất lượng tuyệt đối 85 %".

### Vá thêm: một test của tôi pass **vì lý do sai**
`tests/conftest.py::FakeProbe` **không có** `probe_info` ⇒ `service.video_info` ném
`AttributeError` ⇒ route nuốt thành `video=None` ⇒ `assert body["video"] is None` **xanh** dù
adapter giả thiếu method. Tức test đó chứng minh **không gì cả**.
Đo: `isinstance(FakeProbe(), VideoProbe)` trả **False** trước khi vá.

Đã vá + thêm 2 **đối chứng dương**:
- `test_video_info_di_duoc_toi_HTTP_khi_co_du_lieu` — probe trả dict ⇒ HTTP trả dict y nguyên.
- `test_preview_index_di_duoc_toi_probe_qua_HTTP` — `?index=7` phải tới được probe (trước chỉ có
  test tầng service; thiếu tầng HTTP thì bản sửa sai bỏ `index` vẫn xanh, và thanh tua sẽ **luôn
  hiện frame 0** dù người dùng kéo đi đâu).

Diễn tập ĐỎ **2/2**, checksum khôi phục trùng.

### Đính chính một câu SAI của tôi
Tôi từng nói *"`vos_every` trong schema là cờ chết của đường upload"*. Kiểm lại:
`TrackParams` (upload) **không có** field đó; `vos_every` là của `LiveStartRequest` (**live**) và
nó **chạy thật** qua `build_live_worker_command --vos-every`. Cái có thật là:
`tools/run_live.py` không có cờ `--vos-every`, và dòng 1353 đọc
`getattr(args, "vos_every", None) or 1` trên thuộc tính **không tồn tại** ⇒ luôn ghi 1 (provenance
tình cờ đúng, không phải do quyết định).

---

## ✅ Hoàn tất yêu cầu gốc: "**tìm** frame có vật" (không chỉ tua mù)

Thanh tua cho tua, nhưng người dùng vẫn phải tự dò. Yêu cầu là **tìm**. Nay có **lưới ảnh mẫu**.

### Chọn lưới ảnh, KHÔNG chọn "tự detect" — vì đo được

| hướng | chi phí đo được | kết quả |
|---|---|---|
| **Lưới 16 ảnh mẫu** | **239 ms / 645 KB** | người dùng THẤY vật ở đâu, bấm là nhảy tới |
| YOLO-World "tự tìm" | **327 ms/frame** ⇒ 400 frame = **131 s** | trên `clip_be2` trả **0 box** với 3 mô tả ⇒ quét 131 s để ra gợi ý **SAI** |

⇒ Lưới ảnh rẻ hơn ~500× **và** không bao giờ sai (người dùng tự quyết).

### Backend
- `service.thumbnails(job_id, count=16)` — trải đều trên `[0, frames-1]` bằng **số nguyên**
  (không float ⇒ hai lần gọi cùng tham số cho cùng bộ index). Trả `None` khi không đọc được video,
  khác `[]` = "đọc được nhưng không lấy nổi ảnh" — hai ca này UI phải xử khác nhau.
- `GET /api/jobs/{id}/thumbnails?count=16` → JSON base64 **kèm `index` từng ảnh**. Trả base64 chứ
  không multipart vì UI cần biết ảnh nào ứng frame nào; trả ảnh thô thì client phải tự suy, lệch
  một nấc là người dùng bấm ảnh frame 200 rồi vẽ ô trên frame khác — đúng lỗi vừa vá ở `--start-frame`.

### Frontend
`components/FrameStrip.tsx` — lưới ảnh, bấm ⇒ nhảy slider tới `index` của **backend** (không tự suy
từ vị trí). Có nhánh lỗi hiện **lý do** thay vì im lặng mất tính năng. CSS dùng `grid auto-fill`
(không `flex-wrap`: số cột sẽ đổi theo bề rộng và ảnh nhảy hàng khi thanh tua xuất hiện).

### Kiểm chứng
- 2 test HTTP mới: index trải đều `[0,20,40,60,80,100]` trên 101 frame; video hỏng ⇒ `items: []` +
  `ly_do` (không 500, không lưới rỗng câm lặng).
- **3 mục e2e mới**: lưới hiện · đếm được **16 ảnh** · **bấm ảnh frame 19 ⇒ thanh tua nhảy đúng
  `frame 19 / 19`**.
- **E2E bắt một lỗi của chính test**: `isVisible()` gọi ngay khi component còn đang fetch ⇒ `false`
  ⇒ **đỏ OAN** (backend đã trả đủ 16 ảnh). Sửa: `waitFor({state:'visible'})` + in chẩn đoán lý do
  (`lỗi="…" · đang-tải=N`) để lần sau khỏi mò.

**Gate:** lint sạch · `webtest` 125 · `npm run build` OK · **e2e PASS 78/78** (trước 75) ·
pytest API xanh. Commit `1c170ad`.

---

## Chốt: việc chọn tiếp theo (người dùng giao quyết)

Trong 3 việc còn lại, tôi chọn **chặn kéo slider làm nghẽn server** — vì nó là việc **duy nhất có
thể làm chết buổi demo**, hai việc kia chỉ chậm:

| việc | đánh giá | quyết |
|---|---|---|
| Tăng tốc upload | `run_live` không có LK ⇒ mask cũ 2/3 frame, sai khi chấm mIoU | **KHÔNG làm** |
| Cache ảnh preview | chỉ chậm; lưới ảnh vừa thêm đã giảm nhu cầu kéo | để sau |
| **Kéo slider nghẽn server** | **4K: 153,8 ms + 32 MB RAM/request, 30 request/giây kéo ⇒ threadpool 40 token nghẽn ⇒ `GET /api/jobs` (poll 1 s) chậm ⇒ UI đứng** | **LÀM** |

### Đo trước khi sửa
| cấu hình | thời gian | JPEG | RAM/request |
|---|---|---|---|
| 4K, **không** resize | 149,5 ms | **5 276 KB** | **+32 MB** |
| 4K, resize ≤ 960 | 147,2 ms | 175 KB | — |

**Đọc đúng số này:** resize **KHÔNG làm nhanh** (chênh nằm trong nhiễu — nút thắt là mở file +
decode 4K, không phải encode). Nó cứu **dung lượng 30×** và **RAM**. Muốn nhanh thì phải **cắt số
request** ⇒ debounce. Comment trong code đã sửa để không hứa "nhanh hơn".

### Bốn tầng đã sửa (thiếu một tầng là lỗi im lặng)
1. `cv2_probe.PREVIEW_MAX_SIDE = 960`; `max_side=0` để **tắt** (giữ hành vi cũ).
2. `route preview` trả header `X-Video-Width/Height` = cỡ **VIDEO GỐC**. **Bắt buộc**: ô chọn tính
   bằng pixel gốc (service kiểm bằng `probe_size`); nếu UI lấy `naturalWidth` (= cỡ ảnh đã co) thì
   trên video 4K ô lệch **4×** — và lỗi đó **im lặng**: ảnh trông đúng, ô vẽ đúng chỗ người dùng
   thấy, chỉ bbox gửi lên là sai.
3. `SelectionCanvas` đọc header đó (HEAD trước khi gán `src`, lùi về `naturalWidth` nếu server cũ).
   Thêm `onerror` handler: trước đây preview lỗi ⇒ hiện "Đang tải khung hình…" **vĩnh viễn** ⇒
   người dùng tưởng app treo.
4. `FrameTimeline` debounce **120 ms**; nút ±1/±10 đi **ngay** (một cú bấm = một request).

### Logic đặt ở đâu — và vì sao
Debounce nằm ở `timeline.taoBoGop` (**hàm thuần**), không trong component: repo **không có**
`@testing-library/react`/jsdom (kiểm `web/package.json`) ⇒ logic trong component là **logic không
ai canh**. Test đầu tiên tôi viết bằng testing-library đã **đỏ** vì đúng lý do đó.

### Kiểm chứng
- **+4 test vitest** (129 tổng): "30 lần kéo → **1** request", "huỷ hẹn cũ", "`huy()` thắng cú kéo
  dở", "gọi lại sau khi đã chạy thì hẹn mới".
- **+2 test HTTP**: resize đúng (cạnh dài ≤ 960) **và** header cỡ gốc `1200×300`; `max_side=0` thì
  **không** resize.
- **Diễn tập ĐỎ 2/2**, checksum khôi phục trùng.

**Gate:** lint sạch · `webtest` **129 passed** · `npm run build` OK · **e2e PASS** · pytest API xanh.
Commit `08b4b3c`.
