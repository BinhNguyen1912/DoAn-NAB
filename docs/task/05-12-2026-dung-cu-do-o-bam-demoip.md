# Ngày 05-12-2026 — Dụng cụ đo ô bám sát trên demoip (trace + scorer + nguồn phát theo nhịp)

## 🎯 Mục tiêu
- Triển khai **P0/P1 của plan `docs/plan/05-12-2026-demoip-box-bam-sat-vat.md`** trong một worktree RIÊNG (người dùng đang cho agent khác chạy trên cây chính): tạo phép đo "ô vẽ ra có bám sát vật trên chính frame đang hiển thị không".
- **Không** làm: train model, bật tracker bù chuyển động, đổi τ mặc định, hay tuyên bố đã chữa triệu chứng.

## 📥 Input
- Plan đã chốt 05-12 (3 góc nhìn + phản biện + 3 vòng review độc lập), cụ thể mục "Protocol đo", "Cây quyết định", "Tiêu chí nghiệm thu".
- Code đọc: `src/smooth_display.py` (LatestFrameSource, InferenceWorker, run_smooth_display), `src/visualizer.py`, `src/live_pipeline.py`, `tools/run_live.py`, `src/video_source.py`, `src/provenance.py`.
- Nhánh mới `feat/box-latency-trace`, worktree `.scratch/box-latency-trace/checkout` **rẽ từ `origin/main` (bdeaf15)** — cố ý **không** chứa các sửa đổi dirty của cây chính (τ60, raw recorder mới) để kết quả kiểm chứng thuộc về HEAD sạch.
- Clip sẵn có để chạy thử: `data/clip_be2.mp4` (640×480, 30 fps, 444 frame), ô `197,136,134,254`.

## 🔨 Công việc đã thực hiện

### 1. `src/box_trace.py` (MỚI) — ghi dấu chuỗi ảnh→kết quả→lần vẽ
- Một dòng JSONL cho mỗi lần publish và mỗi lần render; mốc thời gian `perf_counter_ns` **cùng một đồng hồ**.
- Fail-open: lỗi đĩa/JSON chỉ cảnh báo một lần rồi tắt trace, không giết phiên.
- `None` ≠ `0`: `BoxTrace(path=None)` là TẮT và `summary()` trả `{"bat": False}`.

### 2. `src/smooth_display.py`
- `LatestFrameSource`: thêm `_ts_ns` + `_seq` và `latest_stamped()` trả `(frame, seq, ts_ns)` **trong MỘT lock** (đọc `latest()` rồi hỏi `seq` là hai trạng thái khác nhau ⇒ trace ghi ảnh A trong khi model ăn ảnh B).
- `InferenceWorker`: nhận `trace_path`, thêm `_epoch` (tăng mỗi start/reanchor/clear) + `epoch()`; publish ghi `vos_seq/input_seq/input_ts_ns/infer_ms/bbox/mask_area/score/bam_mat/epoch`.
- `run_smooth_display`: nhận `trace_path`; mỗi lần vẽ ghi `input_seq/input_ts_ns/vos_seq/vos_epoch/worker_epoch/drawn/bbox_model/bbox_draw/hidden_*`. Ghi cả khi **không có visualizer** và cả ở nhánh `mode="select"` (nếu bỏ, mẫu số all-visible mất đúng những frame người xem thấy trống).
- `summary.box_trace` = số đếm trace; **`None` khi trace tắt**.

### 3. `src/visualizer.py`
- Ghi lại quyết định của **chính lần vẽ này** (`dang_an`, `dang_nghi`, `dang_chua_xac_minh`) để trace đọc `drawn` từ sự thật của khung hình, không suy lại từ bbox.

### 4. `tools/run_live.py`
- Cờ `--box-trace PATH` + vào `_cfg_tu_cli` (khoá `box_trace`) + `run_info` echo; chỉ có tác dụng khi `--smooth` (ngược lại in cảnh báo và bỏ).
- `_finish_metrics(..., trace=...)` in một dòng `[metrics] trace: N kết quả, M lần vẽ (K có ô)`.

### 5. `scripts/measure_box_alignment.py` (MỚI) — scorer
- Đọc trace + GT theo `input_seq`; chấm **ba tầng**: lỗi tâm của ô model so GT ảnh model ăn, lỗi tâm của ô VẼ so GT frame đang hiển thị, `alignment_loss_all_visible`.
- `_per_slot` chỉ chứa slot **có ô** ⇒ so cặp tự động trên GIAO hai nhánh (ẩn ô xấu không được tính là bám sát hơn).
- Decision margin `C − 0,70×B` cho ngưỡng −30 %; baseline ≈ 0 ⇒ `inconclusive` (0→0 không phải "giảm 30 %").
- `frame_pair_gap_am_n` đếm gap ÂM (không clamp), `false_overlay` + `false_overlay_streak_max` khi vật vắng.
- Artifact có `git_rev/git_dirty/git_dirty_code/git_dirty_bo_qua/lenh/do_luc` (git status gọi MỘT lần).

### 6. `scripts/replay_paced.py` (MỚI) — nguồn phát theo nhịp thực
- Bọc video file thành nguồn `read()` chờ theo **mốc đầu vòng**; `--he-so` để mô phỏng máy chậm; tự gọi `tools/run_live.main()` với argv còn lại.
- Phải vá **ba** chỗ (`src.video_source`, `tools.run_live`, `src.smooth_display`) vì cả ba đều `from src.video_source import open_video_source`. Bản đầu chỉ vá `run_live` ⇒ nguồn paced **không được dùng**, `input_seq` nhảy 340 frame trong 0,6 s (đo được, xem mục 5).
- Bỏ token `--` mà `parse_known_args` giữ lại (argparse 3.14) — nếu không, `run_live` thoát mã 2 dù lệnh in ra trông đúng.

### 7. `scripts/va_trace.py` (MỚI) — in lệnh A/B, KHÔNG chạy model
- Đọc geometry video rồi in 2 dòng lệnh (τ60 vs τ0) qua `replay_paced` + `--box-trace`, kèm dòng chấm điểm.

### 8. `tests/test_box_trace.py` (MỚI, 15 test)
- Trace: tắt ⇒ None không tạo file; schema publish/render; `drawn=False` vẫn có dòng; lỗi ghi không giết phiên; `ms(None) is None`.
- Scorer: fixture **ẩn 20/100 ô xấu** ⇒ all-visible loss KHÔNG tốt lên và so cặp không `pass`; gap âm đếm riêng; thiếu GT ⇒ `n=0`; vật vắng mà vẽ ô ⇒ đếm false overlay + streak.
- Margin: GT1 `0,10→0,06` cho margin −0,01 (pass) và GT2 `0,14→0,10` cùng Δ −0,04 nhưng margin > 0 (fail) — đúng counterexample của audit.
- Cờ CLI: `--box-trace` vào `_cfg_tu_cli`, không truyền ⇒ `None`; `va_trace.lenh_ab` sinh lệnh có `replay_paced` + τ khác nhau.
- Không đổi hành vi: bật trace ⇒ `processed` bằng tắt trace; tắt ⇒ `box_trace is None`.
- `PacedVideoSource`: 10 frame @20 fps phải mất ≥0,35 s và không mất frame.

## 📤 Output / Kết quả

**Trạng thái: dụng cụ đo đã xong và có test; CHƯA có kết luận nào về τ / triệu chứng.**

| Kiểm chứng | Kết quả |
|---|---|
| `./run lint` | All checks passed |
| `./run test` (làn nhanh, worktree riêng) | **2748 passed, 2 skipped, 7 deselected** (488 s, sau 5 vòng review) |
| Smoke thật với SAM 2 tiny @192 trên `clip_be2` | `publish 2, render 14, so_render_co_o 2`; `age_data_ms 762,9`; bbox_draw khớp bbox_model |
| Scorer trên trace smoke giả lập | in đủ 3 tầng + `frame_pair_gap_am_n` + false overlay; exit 0 |
| Chứng minh nguồn paced có tác dụng | `FileVideoSource` 231 read/s vs `PacedVideoSource` 30,3 read/s (cùng 120 frame) |

**Số A/B thu được nhưng KHÔNG dùng được** (2 vòng, `--max-frames 12`, `clip_be2`):
- `infer_ms p50`: vòng1 τ60 200,0 vs τ0 206,2; vòng2 τ60 259,5 vs τ0 122,1 ⇒ **hai vòng xếp ngược chiều nhau**.
- Tuổi dữ liệu p50: vòng1 327 / 341 ms; vòng2 **502 / 218** ms.
- Nguyên nhân: `loadavg` lúc đo **2,83 / 2,71 / 1,88** (agent khác đang chạy) ⇒ nhiễu giữa hai lần lớn hơn cả chênh lệch giữa hai cấu hình. Theo AGENTS §6: **không kết luận** khi n≥2 mà hai vòng xếp ngược chiều.

Liệt kê file thay đổi (worktree `feat/box-latency-trace`):
- `src/box_trace.py` — MỚI: bộ ghi trace JSONL.
- `src/smooth_display.py` — `latest_stamped`, epoch, trace publish/render.
- `src/visualizer.py` — ghi lại trạng thái vẽ của lần render gần nhất.
- `src/live_pipeline.py` — `InteractiveSummary.box_trace`.
- `tools/run_live.py` — `--box-trace`, echo `run_info`, in số đếm khi kết thúc.
- `scripts/measure_box_alignment.py` — MỚI: scorer 3 tầng + margin.
- `scripts/replay_paced.py` — MỚI: nguồn phát theo nhịp.
- `scripts/va_trace.py` — MỚI: in lệnh A/B.
- `tests/test_box_trace.py` — MỚI: 15 test.

### 9. Sửa theo review độc lập (commit `feaf9c1`)

| Mức | Lỗi | Sửa |
|---|---|---|
| P1 | Lỗi model chấm GT của frame **render** thay vì GT của `p["input_seq"]` | tra `gt[p["input_seq"]]`; test: pub input 5 + render input 8 |
| P1 | `stamped_epoch = worker.epoch()` lúc render ⇒ luôn bằng `worker_epoch` | `StampedResult.epoch` chốt lúc publish |
| P1 | `so_cap` không sàn mẫu ⇒ `pass` ở n=10 | `MIN_SLOTS = 30` ⇒ dưới sàn `inconclusive`; test 5 slot |
| P1 | Dòng JSON hỏng bị bỏ **âm thầm**; `BoxTrace._ghi` không lock (2 thread ghi) | trả `so_dong_hong` + cảnh báo; thêm `threading.Lock` |
| P2 | `box_trace` không có trong `DEFAULTS`/`run_info` | thêm cả hai |
| P2 | `drawn` gộp cả nét đứt "chưa xác minh" | tách `drawn` / `drawn_tin_cay`; thêm `Visualizer.o_da_ve` |
| P2 | `render_seq = summary.processed` (trùng khi vẽ lặp) | đếm riêng `so_lan_ve` |
| P2 | `occluded` không đếm, streak false-overlay bắc qua đoạn bị che | `slot_gt_occluded` + cắt chuỗi |
| P3 | `p50_delta` thực chất là mean; `false_overlay_n = 0` khi không có frame absent | đổi tên `mean_delta`; trả `None` |

**Ba bug do chính mình gây ra khi sửa, đều đã bắt và sửa:** (1) thêm `with self._lock` **lồng** trong khối publish ⇒ **deadlock** (faulthandler chỉ đúng dòng); (2) `_co_o` dùng trước khi gán ⇒ `UnboundLocalError`; (3) `continue` đặt sai chỗ ⇒ streak false-overlay reset mỗi frame.

**Phát hiện thêm khi viết test (quan trọng):** khi "nghi", `visualizer.dang_an` là **True** nhưng nhánh vẽ ô **nét đứt** vẫn chạy ⇒ suy "có vẽ ô" từ `dang_an` là **sai**. Nay `Visualizer.o_da_ve` là cờ riêng, trace đọc thẳng cờ đó.

Sau sửa: `./run lint` đạt; `./run test` **2735 passed, 2 skipped, 7 deselected** (722 s); overhead trace **9,1 µs/dòng** (2000 dòng = 18 ms trên `/mnt/d`) ⇒ không đáng kể so với bước VOS ~100 ms.

### 10. Vòng review 2 (commit `5efa233`) — đóng 2 P2 + 4 P3

| Mức | Lỗi | Sửa |
|---|---|---|
| P2 | Scorer **vẫn chỉ dùng `drawn`** ⇒ ô nét đứt vào phép so bám sát | `drawn_tin_cay` quyết định `err_ve`/`_per_slot`; `drawn` giữ cho all-visible và `so_render_co_o` |
| P2 | `_ve_o` không bao giờ True ⇒ `drawn_chua_xac_minh` luôn False | dùng `_co_o and visualizer.dang_chua_xac_minh` |
| P3 | `per_slot` khoá `input_seq` còn p50 đếm mỗi render ⇒ lệch đơn vị | khoá theo `render_seq` khi có |
| P3 | `box_trace` từ YAML không bị chặn khi thiếu `--smooth` | chặn sau merge config |
| P3 | Counter tăng ngoài lock; `close()` ngoài lock ⇒ "tắt trace" giả | cả hai trong lock |
| P3 | Thiếu test chống đột biến | thêm 5 test `TestChongDotBien` |

**Diễn tập đột biến đã chạy (mỗi cái ĐỎ như mong đợi):** `MIN_SLOTS = 0`; scorer dùng `drawn` thay `drawn_tin_cay`; xoá `drawn`/`bbox_draw` ở call site.

**Diễn tập KHÔNG đỏ (ghi trung thực):** bỏ `with self._lock` trong `BoxTrace._ghi` — test 2 thread vẫn xanh vì **GIL** làm thao tác `write()` một dòng nhỏ gần như nguyên tử trong CPython. Lock vẫn giữ (đúng cho ngữ nghĩa, và để không phụ thuộc GIL), nhưng **không** được nói "test đã chứng minh lock cần thiết".

Sau vòng 2: `./run lint` đạt; `./run test` **2740 passed, 2 skipped, 7 deselected** (401 s); smoke SAM 2 tiny @192: publish 4 / render 14, `bbox_draw` khác `bbox_model` (đúng: ô VẼ vs ô MODEL).

### 11. Vòng review 3 (commit `c28302f`) — đóng P2 còn lại + 3 P3

| Mức | Lỗi | Sửa |
|---|---|---|
| P2 | Khoá slot bằng `render_seq` **một mình** ⇒ hai phiên lệch nhịp ghép "lần vẽ i" của A với frame **nguồn khác** của B | khoá `(input_seq, render_seq)` + lọc `sa[k].input_seq == sb[k].input_seq` |
| P3 | Test epoch là **tautology** (`ep1 = first.epoch` rồi assert lại chính nó); `epoch` mặc định 0 nên bỏ `epoch=_epoch_buoc` vẫn xanh | `assert ep1 >= 1` |
| P3 | Chỉ có ca KHÔNG vẽ ⇒ bỏ riêng `bbox_draw=` vẫn xanh (mặc định None) | thêm ca CÓ vẽ, assert `bbox_draw == bbox_model` khi τ tắt |
| P3 | Docstring test 2 thread khai sai (nói lock được chứng minh) | sửa: chỉ canh "không mất/không hỏng dòng", **GIL** làm đột biến bỏ lock vẫn xanh |
| P3 | Counter tăng ở lần acquire lock thứ hai ⇒ `summary()` có thể hụt 1 dòng | đếm trong cùng lock với lần ghi |
| P3 | Ô nét đứt bị chấm `all_vis = 1.0` như "không vẽ" ⇒ không phân biệt được | công bố `so_render_net_dut` |

**Diễn tập đột biến vòng 3 — 4/4 ĐỎ:** khoá về `render_seq`; bỏ lọc `input_seq`; xoá `epoch=_epoch_buoc`; xoá riêng `bbox_draw=`.

Sau vòng 3: `./run lint` đạt; `./run test` **2744 passed, 2 skipped, 7 deselected** (399 s).

### 12. Vòng review 4 (commit `316def5`) — đóng P2 "render_seq toàn cục" + 3 P3

| Mức | Lỗi | Sửa |
|---|---|---|
| P2 | `render_seq = so_lan_ve` là bộ đếm **toàn cục** nhưng khoá so cặp là `(input_seq, render_seq)` ⇒ hai phiên lệch **1 lần vẽ** mất **hết** cặp ⇒ `slot_chung_n < 30` ⇒ A/B **vĩnh viễn** `inconclusive` | `render_seq` = lần vẽ thứ k **của frame đó**; giữ `render_seq_toan_cuc` cho chẩn đoán |
| P3 | Test chặn `box_trace` là **mirror test** (chép lại logic `main()`) ⇒ diễn tập vô hiệu | tách hàm thuần `_chot_box_trace(cli, cfg, smooth)` rồi test 3 nhóm trường hợp |
| P3 | Còn 1 tautology (`assert first.epoch == ep1`) | thêm `moi.epoch > ep1` cho lần publish kế tiếp |
| P3 | GT suy biến (diện tích 0) cho `nan` lọt `per_slot` ⇒ `mean_delta = NaN`, artifact ghi literal `NaN` | lọc khỏi `per_slot`, đếm `slot_gt_suy_bien`, `mean_delta = None` khi hết mẫu, `json.dumps(allow_nan=False)` |

**Bài học quan trọng (đã ghi vào test):** test đếm `render_seq` **phải dùng nguồn phát theo nhịp**. Viết bằng nguồn file thuần thì `LatestFrameSource` đọc hết clip trong ~0,1 s và chỉ còn **một** frame để vẽ — test "xanh" mà không chứng minh gì. Đây đúng là bẫy đã làm hỏng phép A/B đầu tiên.

**Diễn tập đột biến vòng 4 — 2/2 ĐỎ:** trả `_k = so_lan_ve`; đặt `if False:` ở nhánh chặn trace.

Sau vòng 4: `./run lint` đạt; `./run test` **2747 passed, 2 skipped, 7 deselected** (407 s).

### 13. Vòng review 5 (commit `d02c202`) — P2-1 + P2-2 + P3

| Mức | Lỗi | Sửa |
|---|---|---|
| P2-1 | `center_error_model_p50` lấy từ `err_model` **không lọc NaN** (khác `err_ve`). GT suy biến (đường chéo 0) → `_pct` trả NaN → `json.dumps(allow_nan=False)` **ném ở cuối phiên** → mất artifact sau cả lượt A/B | lọc NaN + đếm `center_error_model_nan_n` |
| P2-2 | `_chot_box_trace` chỉ chặn theo `smooth`; trace chỉ nối ở `_run_display` **và** `--smooth` (headless `run_tracking` không nhận `trace_path`) ⇒ `smooth_display: true` từ YAML + headless vẫn khai đường dẫn trong `run_info` mà không ghi file | hàm nhận thêm `display`, chặn đủ cả hai, nói rõ thiếu cờ nào |
| P3 | `assert first.epoch == ep1` còn tautology | bỏ (đã có `moi.epoch > ep1`) |

**Diễn tập đột biến:** bỏ lọc NaN ⇒ test `TestNaNTrongArtifact` **ĐỎ**; `_chot_box_trace` với `if False:` ⇒ **ĐỎ** (vòng 4).

**Lỗi của chính mình khi viết test NaN:** fixture đầu dùng GT `[50,50,50,100]` (rộng 0, cao 50) — đường chéo **vẫn > 0** nên **không** sinh NaN, test xanh oan. Phải là **điểm** `[50,50,50,50]` mới có đường chéo 0.

Sau vòng 5: `./run lint` đạt; `./run test` **2748 passed, 2 skipped, 7 deselected** (488 s).

## 🐞 Vấn đề gặp phải & cách xử lý

| Vấn đề | Bằng chứng | Xử lý |
|---|---|---|
| Scorer so cặp vẫn `pass` khi ẩn ô xấu | test fixture ban đầu `assert 'pass' != 'pass'` đỏ | Gốc: slot ẩn vẫn vào `_per_slot` với `err=1.0`. Nay chỉ slot **có ô** vào `_per_slot`; all-visible loss vẫn phạt 1.0 |
| Fixture margin tính sai vì bbox lệch chéo | `p50_margin_30` ra 0,14 thay vì −0,01 | bbox test lệch theo cả x và y trong khi GT vuông ⇒ chia đường chéo; sửa fixture dịch **đúng** `d*diagonal` theo trục x |
| `latest_stamped` unpack 4 giá trị | `ValueError: not enough values to unpack` trong thread | đổi về 3 giá trị `(frame, seq, ts_ns)` ở cả hai chỗ gọi |
| `_stamped` bị xoá khỏi `__init__` khi thêm `_epoch` | `AttributeError: '_stamped'` làm 1 test đỏ | khôi phục `self._stamped = None` |
| Nguồn paced không có tác dụng | `input_seq` nhảy 340 frame / 0,6 s ⇒ vẫn đọc hết tốc lực | vá cả `src.smooth_display.open_video_source` (module thật sự mở nguồn) |
| `--` còn trong argv sau `parse_known_args` | `replay_paced.py: error: unrecognized arguments: -- …` | bỏ token `--` đầu tiên của phần còn lại |
| Trace rỗng khi phiên chưa có kết quả | smoke lần 1: `so_render 0` | ghi cả nhánh `select` và cả khi không có visualizer |
| Đã định thêm lệnh `./run vaitrace` rồi **revert** | `run` là file "nóng" (AGENTS §7b) | giữ nguyên `run`; dùng trực tiếp `scripts/va_trace.py` |

### 14. ĐO THẬT lần đầu trên máy rảnh (05-12, `git_rev ebae06c`)

Máy đã rảnh: WSL `loadavg 0.09`, Windows CPU **7,7 %**, **đang cắm sạc** (BatteryStatus 2). Chạy 3 vòng chèn kẽ τ60 vs τ0 trên `data/clip_be2.mp4` (60 bước/lần, `--image-size 192`, ô `197,136,134,254`), nguồn **phát theo nhịp** qua `scripts/replay_paced.py`.

**Kết quả — độ lệch ô VẼ so ô MODEL** (đại lượng KHÔNG cần GT; không phải độ chính xác):

| Vòng | τ=0: p50 · p95 · số lần lệch | τ=60: p50 · p95 · số lần lệch |
|---|---|---|
| 1 | 0,0000 · 0,0000 · **0/143** | 0,00397 · 0,0463 · **104/139** |
| 2 | 0,0000 · 0,0000 · **0/146** | 0,00289 · 0,0461 · **112/144** |
| 3 | 0,0000 · 0,0000 · **0/147** | 0,00416 · 0,0470 · **104/146** |

⇒ **τ=0 vẽ đúng ô model 100 % số lần**; τ=60 vẽ lệch ở **72–78 %** số lần, p95 lệch **0,046 đường chéo ô model**. Đây là phần trễ **do bộ làm mượt tự thêm**, không phải do model.

**Tuổi dữ liệu** (`render − input_ts` của chính kết quả) — ba vòng **trùng khít**, τ không đổi tuổi:

| | τ=0 | τ=60 |
|---|---|---|
| p50 | 169 / 171 / 171 ms | 160 / 168 / 171 ms |
| p95 | 216 / 223 / 232 ms | 212 / 222 / 219 ms |
| `infer_ms` p50 | 97,5 / 99,3 / 99,4 | 94,0 / 98,7 / 99,5 |

⇒ chênh giữa τ0 và τ60 **nằm trong nhiễu**; bộ làm mượt chỉ đổi **ô vẽ**, không đổi tuổi kết quả. Đúng như thiết kế (`result.bbox` không bị sửa).

**Cảnh báo trung thực:** `loadavg` leo 1,09 → 1,58 → 2,34 → 2,20 → 2,95 → 2,64 **trong lúc chạy** (6 lượt nối tiếp, tự chính mình). Số `infer_ms`/tuổi dữ liệu vì thế **không dùng** để so cấu hình; chỉ phần lệch ô (tỉ lệ 0/143 vs 104/139) là **không phụ thuộc tải**.

**Chưa kết luận được:** τ nào bám *đúng vật* hơn — vẫn cần GT. Con số trên chỉ nói τ=60 vẽ ô **khác** ô model nhiều hơn, không nói ô nào sát vật hơn.

Artifact: `data/box_ab_real_v{1,2,3}_tau{0,60}_2026-12-05_metrics.json` (6 file, `git_rev ebae06c`, `git_dirty_code false`, `gt: null`).

## 📌 Việc cần làm tiếp (Next steps)
- [x] Chạy A/B khi máy rảnh (3 vòng chèn kẽ) — **đã làm**, xem mục 14; phần "lệch ô vẽ vs ô model" đã có số.
- [ ] Vẫn cần **GT** mới kết luận τ nào bám đúng vật (mục 14 chỉ đo trễ do làm mượt).
- [ ] Tạo GT theo `input_seq` cho một clip (≥100 frame nguồn phân biệt, có đảo hướng/dừng) rồi chấm bằng `measure_box_alignment.py`.
- [ ] Chỉ sau hai việc trên mới quyết định có làm P3 (bù chuyển động) hay không.
- [ ] Review độc lập trước khi mở PR; **chưa push** (máy không có credential/`gh`).
- [ ] Cân nhắc mở rộng: `--box-trace` cho đường web (`live_tracking`) — hiện chỉ có CLI `--smooth`.

## 📚 Tài liệu tham khảo
- `docs/plan/05-12-2026-demoip-box-bam-sat-vat.md` (protocol, gate, counterexample).
- `AGENTS.md` §6 (0 ≠ đã đo; A/B phải nêu ngưỡng nhiễu; loadavg), §7b (file nóng).
- `docs/adr/0002-giu-laptop-cpu-demo-live-colab-cho-offline.md`.
- `docs/task/05-12-2026-chan-doan-demo-lag-cham-bam-lau.md` (số cũ, không trộn).
