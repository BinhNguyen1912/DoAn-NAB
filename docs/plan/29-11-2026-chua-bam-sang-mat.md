# Plan 29-11-2026 — Chữa "ô bám trôi/phình sang MẶT"

> Quy trình §9.2: 3 ý kiến **độc lập** (không biết nhau) → **phản biện chéo** → người cha chốt.
> Ba agent chạy bằng tiến trình `pi -p --tools read` riêng (tool `task` không có trong phiên này).
> Bản đầy đủ vòng 1: `.scratch/plan_v1_{chat_luong,san_pham,do_ben}.md`.

## 🎯 Câu hỏi cần quyết

Đưa vật ra khỏi khung / để vật cạnh mặt ⇒ hệ **không mất dấu** mà bám sang **khuôn mặt** hoặc nền.
Triệu chứng đo được (`scripts/do_bam_sang_mat.py`, artifact `data/do_bam_sang_mat_2026-11-28_metrics.json`):
**27/48 phiên · 820 mẫu · 32 mẫu phủ mặt = 3,90 %** (bỏ mẫu đầu: 32/793 = 4,04 %), phiên tệ nhất **21/40 = 52,5 %**.
Hiện có 2 thứ chặn: `IdentityWatch` (cổng nhảy, 7/7 ca đúng, **mù với trôi dần**) và `CongMat` (cổng MẶT,
**chỉ chặn triệu chứng**, và **câm** trên clone sạch vì `models/face/*.onnx` bị gitignore).
Câu hỏi: **nên làm gì tiếp để trả lời được "cổng/cơ chế X có chặn được không" bằng số**, mà không
làm mất 7/7 ca đúng và không vượt ~40 ms/bước còn dư?

## 🧭 Ba góc nhìn (vòng 1 — độc lập, không biết nhau)

### A. Chất lượng & số đo
Chọn **V1+V2**: ghi `mat_phu/mat_chua/mat_tam` mỗi bước **trên frame NGUỒN** rồi chấm lại toàn pool
bằng **đúng tiêu chí của cổng**, kèm ngưỡng nhiễu của chính phép đo (2 cấu hình YuNet). Ba lỗi của
phép đo hiện tại: (a) pool "3,90 %" **rỗng ca bệnh** — 17/48 phiên bị loại vì CSV trước 21-11 thiếu
`bbox_w/bbox_h`, trong đó có `1120-224057`, `1121-075227` (hai phiên **chọn ô trùm mặt**, tiền đề của
`face_guard.py`) ⇒ `so_phien_chon_mat = 0` là artefact của lược đồ CSV; (b) **tiêu chí khác cổng**
(`∩/diện tích MẶT ≥ 0,5` vs `tam ∧ phu ≥ 0,5 ∧ chua ≥ 0,6`, 2 bước liền); (c) 3 ca dương tính cao
nhất nằm trên **ánh xạ thời gian tệ nhất** (`ti_le_bu` 0,677 / 0,805 / 0,760).
**Cấm** so trước/sau bằng `_web.mp4`: sau khi cổng ship, mask không còn đè mặt ⇒ YuNet dò **tốt hơn**
⇒ số phủ mặt **tăng giả tạo**.

### B. Sản phẩm & bằng chứng bảo vệ
Chọn **một phiên `./run demoip` THẬT** đúng kịch bản "vật → bỏ ra ngoài → mặt vào đúng chỗ → vật về",
40 s, có `bam_mat` per-step, rồi chấm chéo offline (`do_cong_mat.py`) trên **hai đường độc lập**.
Lý do: `bam_mat_n > 0` **chưa từng** xuất hiện trong file đã commit; bảng "cổng MẶT 13,9 %→…" phủ 7
phiên mà `git ls-files data/demoip_112{7,8}*` chỉ có **4 file, 0 CSV** ⇒ không tái lập từ clone sạch.
Nếu cổng **không** bắn trong phiên đó thì **đó là kết quả** — ghi nguyên, cấm câu "cổng đã chữa được".

### C. Độ bền & hiệu năng
Chọn **D1 — trọng tài giữa 2 cổng**: `IdentityWatch.update` **không nhận** `bam_mat` ⇒ bộ đếm
`_settle` (8 bước) và `_on_dinh` (`--tu-do 17`) vẫn chạy trong lúc cổng MẶT đang ẩn; đo được
**13/32** mẫu phủ mặt **đã ở trạng thái `nghi`**, run dài nhất **6 mẫu liên tiếp** (≥ ~48 bước VOS) và
cổng MẶT **bật 17 lần thì tắt lại 12 lần (70,6 %)** ⇒ khi mặt rời ô, HUD **tô đặc lại + vẽ quỹ đạo**
trên vùng sai mà không còn cảnh báo. Kèm D2 (ghi nguyên liệu ra CSV) và D3 (cổng phải **tự khai CÂM**
trên clone sạch). **Cấm** cổng theo diện tích/aspect/fill làm latch: đo trên chính artifact,
`area_ratio ≥ 3,0` chỉ bắt **9/32** mà oan 3,7 %, và **41 %** mẫu phủ mặt có `area_ratio < 1,5`.

## ⚔️ Tranh chấp (vòng 2 — phản biện chéo)

1. **"Đo trước" vs "sửa trước"** — C muốn sửa state machine (D1) ngay (0,7 h, +0 ms); B và (một phần)
   A nói **chưa ai chứng minh cái hại đó tồn tại** ("13/32 ở `nghi`" là *suy diễn* vì mẫu 1/40 bước
   **không phân giải nổi** cổng cần 2 bước liền) ⇒ sửa bây giờ là sửa mù.
2. **"Đóng băng" (`tin_duoc=False`) là ý SAI về ngữ nghĩa** — reviewer B bác: đóng băng bộ đếm thì
   phiên **không bao giờ** tự về `ok`/`chua_xac_minh` khi vùng bám còn chồng mặt ⇒ biến `--tu-do`
   thành công tắc tắt (đúng lỗi 24-11 đã phải sửa: **44,3 %** phiên trắng). Phải là **reset/veto có
   lối ra**, không phải đóng băng.
3. **"3,90 %" không phải tỉ lệ** — đo trên đường cong ngưỡng: `chua ≥ 0,5` → 32 mẫu; `≥ 0,6` → 29;
   chồng mặt bất kỳ (> 0) → **123 (15,0 %)** ⇒ mọi câu "cổng giảm 3,90 % → x %" phải nêu tiêu chí.
4. **`phu`/`chua` bị đảo nghĩa trong chính bản sửa của tôi** — `phu` = phần **Ô** bị mặt phủ (`inter/a_o`),
   `chua` = phần **MẶT** nằm trong ô (`inter/a_mat`), ngưỡng 0,5 / 0,6. Đã sửa ở `metrics_logger.py`
   + docstring `do_hieu_qua_cong_mat.py`.
5. **Một phiên là giai thoại, không phải tỉ lệ** — A phản đối lựa chọn của B; B phản đối ngược lại
   ("tỉ lệ trên nhãn do chính agent tạo không kiểm được tại chỗ"). Chốt: **cả hai đều cần**, nhưng
   **thứ tự** là đo được lặp lại trước, phiên thật sau (phiên thật cần **người** ngồi trước camera).

## ✅ Quyết định

**Việc 1 (ĐÃ LÀM đêm 29-11) — ghi nguyên liệu cổng MẶT ra CSV từng bước.** `face_guard.CongMat.do_gan_day()`
+ 4 cột **ở CUỐI** `CSV_HEADER` (`mat_phu`, `mat_chua`, `mat_tam`, `mat_n`) + `_record_from` + `smooth_display`.
Vì sao chọn: **cả 3 góc nhìn đều đưa nó vào top** (A: V1; B: điều kiện của V1/V2; C: D2), nó **không
đổi một dòng hành vi** (không thể làm mất 7/7), **0 ms/bước**, và nó xoá đúng 3 lỗi của phép đo hiện
tại: không cần `_web.mp4`, không cần `ti_le_bu`, và tiêu chí **chính là** tiêu chí cổng.
**Nghiệm thu đo được:** (i) `40/40` bước có mask có `mat_phu` khác rỗng (đo thật trên `clip_be2`,
`--frames 40`, `image_size 192`); (ii) chấm lại offline từ `mat_*` tái lập **đúng chuỗi `bam_mat`**
(test `test_replay_offline_tai_lap_dung_chuoi_bam_mat`); (iii) TRỐNG ≠ `0.0` (test CSV).

**Việc 2 (kế tiếp, chưa làm) — chấm lại toàn pool theo TỪNG BƯỚC bằng tiêu chí cổng** (`--max-mau 0`,
dùng `phan_bi_phu`, in **đường cong ngưỡng**, commit **bảng nhãn từng bước**) để có `pct_gate` +
`sai_so_mau` + `pct_tu_tat`. Đây là M1 của C và V2 của A.

**Bác (và vì sao):**
- **D1 "đóng băng bộ đếm khi `bam_mat`"** — bác hình thức đóng băng (tranh chấp 2: không có lối ra ⇒
  lặp lại lỗi 24-11). Giữ lại **ý đúng**: khi vùng bám đang bị cổng MẶT coi là "không phải vật" thì
  bộ đếm "ổn định" **không được cộng** — nhưng đó là việc **sau Việc 2**, khi có số chứng minh cửa sổ
  hại tồn tại (≥ 3 phiên, ≥ 8 bước/đoạn). Hiện **chưa** có số đó ⇒ sửa bây giờ là sửa mù.
- **Cổng theo diện tích/aspect/fill** — bác kèm số: bắt 9/32, oan 3,7 %, và 41 % mẫu phủ mặt **không**
  phình (`area_ratio < 1,5`) ⇒ sai cơ chế.
- **"Cổng MẶT đã chữa được triệu chứng"** — cấm nói: chưa có dòng `bam_mat` nào đã commit, và
  `phu_mat` đo trên HUD là **cận dưới** (mask đỏ che mặt ⇒ YuNet sót).
- **A/B "có/không cổng" bằng `mask_area`** — bác: 441/441 bước lệch giữa hai lượt *cùng cấu hình* (28-11).

## 📌 Việc tách ra ticket

- **Phiên thật 40 s đúng kịch bản** (B chọn làm #1) — **cần NGƯỜI** ngồi trước camera; nghiệm thu:
  `bam_mat_n ≥ 1`, CSV có **≥ 1** dòng `bam_mat = 1`, `mat_*` non-null ≥ 95 % bước có mask,
  `run_info.cong_mat_hieu_luc = true`, `loadavg_1m` có mặt. Nếu `bam_mat_n = 0` ⇒ ghi **kết quả âm**.
- **`scripts/get_face_model.py` + sha256 + `demo_preflight` FAIL** — clone sạch hiện `democheck` **xanh**
  với cổng **CÂM** (`models/` bị gitignore) ⇒ buổi demo có thể mất cổng mà không ai biết.
- **`status.json` chưa có `mat_*`** — CSV có rồi, nhưng đường **web** cần đủ **6 tầng** (bẫy 24-11:
  `chua_xac_minh` chết ở `routes._live_status` mà e2e vẫn xanh).

## 📚 Tham chiếu

- `docs/task/29-11-2026-do-o-bam-phu-mat.md` — đo triệu chứng + 3,90 %.
- `docs/task/28-11-2026-cong-mat.md` — cổng MẶT, `yunet_ms`, cổng **câm** trên clone sạch.
- `docs/plan/24-11-2026-cong-nghi-bao-oan.md`, `docs/plan/23-11-2026-chon-co-che-tu-tim-lai.md` — các phương án đã bị bác.
- `AGENTS.md` §6 — ngưỡng nhiễu, "0/None ≠ đã đo", ánh xạ bước→giây, SAM 2 không tất định.

## 🔧 Đính chính (sau phản biện vòng 2 — ba con số trong bản đầu KHÔNG tái lập)

1. **Bác "cổng theo diện tích" vẫn đúng, nhưng BẰNG CHỨNG đã dẫn là sai.** Bản đầu ghi "bắt 9/32,
   oan 29/788 = 3,7 %, 41 % mẫu phủ mặt có `area_ratio < 1,5`" — đó là **mô phỏng** của một agent và
   **không tái lập được**: join artifact ↔ CSV cho thấy chỉ **13/32** mẫu phủ mặt có `bbox_area_ratio`
   (chỉ 12/27 phiên có cột; **511 mẫu trống**), trên 13 mẫu đó `≥ 3,0` bắt **2**, `< 1,5` = **6/13**;
   phía không phủ có **296** mẫu, `≥ 3,0` = **1** (0,34 %). **Mẫu số 788 không tồn tại.**
   ⇒ Lý do bác phải lấy từ chỗ khác, đã đo: 28-11 (`mask_area` có **hai chế độ** giữa hai lượt cùng
   cấu hình, 441/441 bước lệch) + 24-11 (`mask_area` làm cổng latch ⇒ **50,5 %** frame NGHI trên
   `144505`) + AGENTS §6 ("mọi luật giảm số lần báo đều giảm recall"; `092343#264` mất khi nới 0,25→0,30).
2. **`--max-mau 0` trước đây cho 0 mẫu, không phải "mọi bước"** — `_chon_mau()` trả `[]` khi
   `toi_da <= 0`. Việc 2 KHÔNG thể chạy trước khi sửa. Đã sửa (`toi_da <= 0` ⇒ `list(range(n))`) +
   test `TestChonMauMoiBuoc`, vì cổng cần **2 bước liền** nên mẫu 1/40 bước **không phân giải nổi** nó.
3. **"40/40 bước có `mat_phu` khác rỗng" CHƯA CÓ ARTIFACT công bố** ⇒ **chưa được trích**. Đó là quan
   sát trong log khi chạy `scripts/do_hieu_qua_cong_mat.py --clip data/clip_be2.mp4 --frames 40`
   (`git_dirty_code = true` lúc đó); muốn trích phải sinh lại artifact trên **cây sạch** kèm
   `git_rev`/`git_dirty_code=false`/`loadavg_1m`/`lenh` — việc đó nằm trong M1 của vòng 2.
4. **Cột "đuôi" (thời gian ẩn) chưa có ở bảng nào** — mọi thay đổi **thêm ẩn** mà không in đuôi là
   không chứng minh được "rẻ": 24-11 đo đuôi **77,6 %** trên `144057`, thiết kế hiện tại **8,17 %**.
   Nghiệm thu của mọi việc "thêm ẩn" từ nay phải kèm cột này.
5. **Không chấm lại được 27 phiên cũ trên "frame nguồn"**: `--record` chỉ ghi bản **đã overlay**
   (`tools/run_live.py:18`) ⇒ mọi số lịch sử mãi là **cận dưới** trên frame bị mask che; đường
   "frame nguồn" chỉ đúng cho phiên **tương lai** (từ 29-11, cột `mat_*`).

### Nghiệm thu A1 đo trên CÂY SẠCH (artifact trích được)

`data/cong_mat_hieu_qua_2026-11-29_metrics.json` — `git_rev b4d57a2`, `git_dirty_code false`
(`git_dirty_bo_qua: [".scratch"]`), `git_dirty true` vì chính artifact chưa commit, `clip binh1.mp4`,
`o_chon_xywh 300,275,150,410`, `frames 120`, `image_size 192`, `cong_mat true`, `mat_score 0,6`.

| đọc được | số |
|---|---|
| bước có mask **và** có `mat_phu` trong CSV | **108/108** ⇒ ghi nguyên liệu chạy thật, không phải suy diễn |
| bước có ô bám | 108 (lần chạy trước: 113 — SAM 2 không tất định) |
| bước có khuôn mặt (YuNet ≥ 0,6) | 119/120 |
| bước **ô bám phủ > nửa một mặt** | **0** ⇒ `recall = None` (**CHƯA ĐO ĐƯỢC**, không phải 0) |
| cổng bật / ẩn oan / bỏ sót | 0 / 0 / 0 |

**Điều được phép nói:** (a) ghi nguyên liệu cổng MẶT ra CSV đã chạy thật trên cây sạch; (b) trên clip
`binh1` với ô chai, cổng **không bắn** và **không ẩn oan** bước nào — nhưng đó là "không có gì để bắt",
**không** phải "cổng chính xác". **Cấm** trích 0 bước phủ mặt thành "cổng bắt đúng 100 %".

**Còn thiếu để chốt "cổng có ích":** một clip/phiên mà ô bám **thật sự trượt sang mặt** (ghi bằng
nguyên liệu CSV mới), rồi so `bam_mat` với `mat_tam ∧ mat_phu ≥ 0,5 ∧ mat_chua ≥ 0,6`.
