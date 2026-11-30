# Đo tỉ lệ ô bám phủ MẶT trên video HUD — mốc cho triệu chứng gốc

> Việc đêm 28-11 → rạng sáng 29-11. Tiếp ngay sau `28-11-2026-cong-mat.md` (đêm cùng ngày).

## 1. Mục tiêu

Người dùng báo: *"đưa vật ra khỏi khung thì nó tự focus vào mặt tôi"*. Cổng MẶT (`src/face_guard.CongMat`,
28-11) đã ẩn overlay khi ô phủ mặt, nhưng **chưa ai đo tần suất triệu chứng đó** trên phiên thật ⇒ không
biết nó chiếm 1 % hay 30 % thời gian, và không có mốc nào để nói cổng có ích hay chỉ che triệu chứng.

Mục tiêu: **con số baseline** (trước khi cổng MẶT chạy trên đa số phiên) + bằng chứng ảnh, để mọi tuyên
bố "cổng MẶT giúp" sau này có cái so.

## 2. Input

- 68 CSV `data/demoip_*_metrics.csv` (48 đã commit), 63 cặp có video HUD `_web.mp4` (640×480 @30 fps).
- Model mặt: `models/face/face_detection_yunet_2023mar.onnx` (YuNet, ngưỡng 0,6).
- Toạ độ ô trong CSV: **chỉ có** `center_x/center_y/bbox_w/bbox_h` (không có 4 mép) ⇒ phải dựng lại.
- Không nạp SAM: chỉ cv2 + YuNet ⇒ đo được **mọi** phiên đã quay, không phụ thuộc checkpoint.

## 3. Công việc đã thực hiện

1. `scripts/do_bam_sang_mat.py` (mới): dựng ô từ tâm + kích thước, dò mặt trên chính frame HUD tại thời
   điểm của bước VOS, chấm `ti_le_phu = diện tích(ô ∩ mặt) / diện tích(MẶT)`.
   - Ánh xạ bước→giây **cộng dồn `latency_ms`** rồi **nhân hệ số bù** `thời lượng video / tổng latency`
     (`ti_le_bu`, AGENTS §6). `ti_le_bu` ngoài [0,3 · 3,0] ⇒ **không cộng vào tổng** (CSV/video lệch phiên).
   - Tách **"chọn mặt"** (ô ĐẦU đã phủ mặt — hợp lệ) khỏi **"trôi sang mặt"**: số trích là `chon_vat`,
     đã bỏ mẫu đầu mỗi phiên.
2. `tests/test_do_bam_sang_mat.py` (mới, **40 test**): khoá 5 phép tính (hệ số bù, cộng dồn, tỉ lệ phủ
   chia theo diện tích MẶT, dựng ô từ tâm, chọn mẫu rải đều) + `_doc_buoc` (ô rỗng **vẫn giữ** chỗ trong
   chuỗi thời gian) + đọc cờ `nghi_doi_tuong`.
3. Chạy pool, lấy phiên tệ nhất, **kiểm bằng ẢNH** (`data/tmp_bam_mat/anh.py`, ảnh cục bộ — gitignored).

## 4. Output / Kết quả

Artifact: `data/do_bam_sang_mat_2026-11-28_metrics.json` — `git_rev 2747538`, `git_dirty_code false`,
`loadavg_1m 1.38`, `nguon_loc git-ls-files`, `so_csv_bi_loc 20`, `nguong_phu 0.5`, `mat_score 0.6`.

| pool | phiên đo được | mẫu | ô phủ mặt | trong đó mask vẫn vẽ |
|---|---|---|---|---|
| **chỉ CSV đã commit** (artifact công bố) | **27/48** | 820 | **32 = 3,90 %** | 19 = 2,32 % |
| toàn máy (thêm 20 CSV CHƯA commit) | 43/68 | 1 385 | **127 = 9,17 %** | 104 = 7,51 % |

Tách theo bước đầu: **0 phiên "chọn mặt"**, 27 phiên "chọn vật" ⇒ **32/793 = 4,04 %** mẫu trôi sang mặt
(toàn máy: 119/1 306 = 9,11 %). Phiên tệ nhất: `demoip_1127-220002` **21/40 = 52,5 %** (45 % khi mask vẫn
vẽ), `1128-081201` 33,3 %, `1127-220109` 28,9 %.

**Bằng chứng ảnh (tự kiểm, không tin số suông)** — `demoip_1127-220002`, vật người dùng chọn là **điện
thoại**:
- bước 25 (`f87`): ô xanh **đã phình sang mặt** (mặt 0,91 nằm trong ô) trong khi quỹ đạo + mask vẫn ở
  điện thoại ⇒ trôi bắt đầu rất sớm;
- bước 144 (`f457`): ô **nằm trọn trên mặt người**, điện thoại ở tay kia, HUD ghi "CHUA XAC MINH".

Số phiên bị loại (nêu đủ, không giấu): 21 phiên "không bước nào có ô hợp lệ" (CSV cũ thiếu cột), 5
"không có video HUD cùng tên", 1 video hỏng (`moov atom not found`), 2 phiên `ti_le_bu` 5,58 / 4,25 ⇒
CSV và video lệch phiên.

## 5. Vấn đề & cách xử lý

- **Đo bằng "ô phủ mặt" KHÔNG phải "bám sai"**: người dùng có thể cố ý chọn mặt. Xử lý: dùng chính bước
  đầu làm mốc ⇒ tách `so_phien_chon_mat` khỏi `chon_vat`. Kết quả: 0 phiên chọn mặt trong pool này.
- **Chia theo diện tích ô là sai**: ô bám vật nhỏ nằm trên má sẽ được gọi là "bám vào mặt". Test khoá
  đúng điều này (`test_chia_theo_dien_tich_MAT_khong_theo_dien_tich_o`).
- **`co_mask` KHÔNG phải "cổng MẶT không chạy"**: `mask_area` trong CSV là diện tích **model trả**, không
  phải thứ được VẼ; và không CSV nào có cột `bam_mat` (0/93 file). Nên `phu_mat_co_mask` chỉ nghĩa
  *"ô phủ mặt trong khi model vẫn trả mask và không ở trạng thái nghi"* — **proxy**, không phải hiệu quả
  của cổng. Muốn đo hiệu quả cổng phải có cột `bam_mat` per-step (chưa có).
- **Artifact công bố chỉ dùng CSV đã commit**: 20 CSV phiên còn lại nằm trong `data/` (chưa commit) ⇒
  clone sạch không tái lập được; đã ghi `so_csv_bi_loc = 20` và nêu **cả hai** cột số.

## 6. Next steps

- [ ] Thêm cột `bam_mat` per-step vào CSV metrics ⇒ mới đo được **hiệu quả** của cổng MẶT (hiện chỉ đo
      được triệu chứng). Đây là điều kiện để trả lời "cổng có ích hay chỉ che".
- [ ] Đo lại trên các phiên **sau** 28-11 (có `--cong-mat`) để có cặp trước/sau — hiện chưa đủ phiên.
- [ ] Chữa GỐC (ô phình từ vật sang mặt khi hai thứ ở cạnh nhau): cần mô hình chuyển động (Kalman/LK)
      hoặc kiểm "ô phình > 2× ô ban đầu thì chặn" — việc > 4 h ⇒ **plan 3 ý kiến**, hiện **bị chặn**:
      `pi -p` trả `402 billing_api_budget_exhausted` (không chạy được agent con).
- [ ] Review độc lập cho script mới: **chưa chạy được** cùng lý do (402) ⇒ nhánh chưa merge-ready.

## 7. Tài liệu tham khảo

- `docs/task/28-11-2026-cong-mat.md` — cổng MẶT (`CongMat`) + chi phí `yunet_ms`.
- AGENTS §6: ánh xạ bước→giây phải cộng dồn + nhân `ti_le_bu`; "0/None ≠ đã đo".
- `docs/task/13-11-2026-colab-t4-lan-2-so-gpu-nhung-bbox-sai.md` — bài học "kiểm ô chọn bằng ẢNH".

---

## 🌙 Bổ sung đêm 29-11 — ghi NGUYÊN LIỆU cổng MẶT ra CSV + plan 3 ý kiến

**Input:** "Next steps" của chính log này (thêm cột `bam_mat` per-step) đã **sai chẩn đoán**: cột đó
**đã có** từ 28-11 (`src/metrics_logger.py` cạnh `bbox_area_n`); cái thiếu là **nguyên liệu** để chấm
lại ngưỡng cổng, vì `bam_mat` chỉ là **kết luận** (`1`/trống) và `0/93` CSV sinh trước 28-11.

**Xử lý:**
1. Plan §9.2 — 3 agent độc lập + 2 vòng phản biện (`docs/plan/29-11-2026-chua-bam-sang-mat.md`).
   Ba phát hiện làm đổi hướng:
   - pool "3,90 %" **rỗng ca bệnh**: 17/48 phiên bị loại vì CSV trước 21-11 **thiếu `bbox_w/bbox_h`**,
     trong đó có `1120-224057`/`1121-075227` (hai phiên **chọn ô trùm mặt**) ⇒ `so_phien_chon_mat = 0`
     là **artefact của lược đồ CSV**, không phải "không ai chọn mặt";
   - **không được** so trước/sau bằng `_web.mp4`: sau khi cổng ship, mask không đè mặt ⇒ YuNet dò
     **tốt hơn** ⇒ `phu_mat` **tăng giả tạo**;
   - `phu`/`chua` tôi viết **đảo nghĩa**: `phu` = phần **Ô** bị mặt phủ (`inter/a_o`), `chua` = phần
     **MẶT** trong ô (`inter/a_mat`), ngưỡng **0,5 / 0,6** — đã sửa chú thích.
2. **Code (đổi 5 file):** `face_guard.CongMat.do_gan_day()` (nguyên liệu của lần chấm gần nhất, xoá khi
   `chon()`/`reset()`/`bo_qua()`), 4 cột **ở CUỐI** `CSV_HEADER` (`mat_phu`, `mat_chua`, `mat_tam`,
   `mat_n`), `FrameRecord`, `_record_from`, `smooth_display` (lấy cùng bước với `bam_mat`).
   **Không đổi một dòng hành vi** ⇒ không thể làm mất 7/7 ca đúng của cổng nhảy.
3. **Script mới** `scripts/do_hieu_qua_cong_mat.py`: chạy pipeline THẬT trên một clip rồi chấm từng
   bước (YuNet trên **frame nguồn**) ⇒ `cong_bat_dung` / `cong_bat_oan` / `cong_bo_sot` + px mask bị ẩn.
   Ánh xạ bước→frame dùng `frame_idx` (nguồn file đọc tuần tự) chứ **không** cộng dồn `latency_ms`.

**Output đo được:**
- `40/40` bước có mask có `mat_phu` khác rỗng (chạy thật `clip_be2.mp4`, `--frames 40`, `image_size 192`).
- Test `test_replay_offline_tai_lap_dung_chuoi_bam_mat`: từ nguyên liệu `mat_*` chấm lại bằng ngưỡng ⇒
  **khớp đúng chuỗi `bam_mat`** (0 sai lệch) — điều trước đây **không thể** trên artifact.
- Test CSV: 4 cột ở **CUỐI**, `header` và mọi dòng cùng số cột, **TRỐNG ≠ `0.0000`**.
- `ruff` sạch · **77 test** xanh trong `test_face_guard` + `test_metrics_logger` + `test_hieu_qua_cong_mat`.

**Vấn đề & cách xử lý:**
- **Không tái hiện được triệu chứng bằng cách nạp lại `_web.mp4`**: phiên tệ nhất `1127-220002`
  (21/40 bước ô phủ mặt) khi cho SAM 2 chạy lại trên chính video HUD chỉ còn **1/120** bước ⇒ track
  khác hẳn (SAM 2 không tất định + video HUD nén 1,45×). ⇒ Muốn đo RECALL của cổng phải có phiên
  **nguồn** đúng kịch bản, hoặc đọc `mat_*` từ CSV (đường mới).
- Bản đầu của `_tong_hop` coi `bam_mat` trống là "chưa chấm" ⇒ báo **120/120 chưa chấm** trong khi cổng
  thật sự **im lặng**. Sửa: trống = "không ẩn" khi phiên CÓ cổng; chỉ phiên **đối chứng** mới `None`.
  (Test bắt được — đúng bẫy "0/None ≠ đã đo" lần thứ 4 trong repo.)
- `CongMat.kiem` **không** phơi nguyên liệu ⇒ viết thêm `do_gan_day()`; nếu quên xoá trong `bo_qua()`
  thì CSV sẽ ghi nguyên liệu **của bước trước** cho bước không chấm.

**Next steps:** (a) chấm lại toàn pool theo **từng bước** bằng tiêu chí cổng (`--max-mau 0`) + **đường
cong ngưỡng** + commit bảng nhãn; (b) phiên thật 40 s đúng kịch bản — **cần người** ngồi trước camera;
(c) `mat_*` lên `status.json` phải đủ **6 tầng**; (d) `get_face_model.py` + sha256 + `demo_preflight`
FAIL để clone sạch không "xanh với cổng CÂM".

---

## Bổ sung đêm 29-11: đóng ô "cổng MẶT có ích hay chỉ che"

### Đã commit (`6cdfa00`, `82c1b54`)

1. **Nguyên liệu cổng MẶT ra CSV từng bước** (`mat_phu`, `mat_chua`, `mat_tam`, `mat_n`) +
   `CongMat.do_gan_day()` + `InferenceWorker.do_gan_day()`. **Không đổi hành vi** ⇒ không thể làm mất
   `7/7` ca báo đúng. Test `test_replay_offline_tai_lap_dung_chuoi_bam_mat` chứng minh: chấm lại quyết
   định cổng **offline** từ `mat_*` tái lập **đúng chuỗi `bam_mat`** (0 sai lệch) — đây là thứ trước
   29-11 **không ai làm được** vì `bam_mat` chỉ là kết luận `1/trống`.
2. `scripts/do_hieu_qua_cong_mat.py` — đo "ô có phủ mặt không" theo **`frame_idx` của chính phiên chạy**
   (không cần `ti_le_bu`, không cần `_web.mp4`).
3. `--max-mau 0` = **mọi bước** (trước đó `_chon_mau(10, 0)` trả **rỗng** ⇒ tham số "đo hết pool" của
   plan là **câm**). Sửa + test.

### Đính chính 3 số trong plan (phản biện vòng 2 bắt đúng)

- "bắt 9/32, oan 3,7 %, 41 %" của ý kiến **loại cổng theo diện tích** là **bịa/không tái lập**: chỉ
  **13/32** mẫu có `bbox_area_ratio`, và mẫu số "788 mẫu không phủ mặt" **không tồn tại**. Giữ nguyên
  kết luận **bác** (đã có bằng chứng khác: `mask_area` hai chế độ 28-11, `NGHI` 50,5 % ngày 24-11) + nêu
  **quy tắc đếm lại** trước khi trích.
- "40/40 bước có `mat_phu`" — đo thật nhưng **chưa có artifact công bố** ⇒ **cấm trích** cho tới khi
  sinh artifact trên **cây sạch** (`git_dirty_code=false`).
- `phu`/`chua` từng bị viết **đảo nghĩa** trong chú thích: `phu` = phần **Ô** bị mặt phủ (ngưỡng 0,5);
  `chua` = phần **MẶT** nằm trong ô (ngưỡng 0,6). Đã sửa.

### Review độc lập vòng 5 — **KHÔNG chạy được** (nợ, không phải xanh)

- Lần 1: `pi -p` trả **`402 billing_api_budget_exhausted`** (ghi ở log trước).
- Lần 2 (29-11 đêm): **`401 {"type":"authentication_error","message":"Invalid credential"}`** ⇒
  credential của `pi -p` hỏng, **không** phải lỗi code. Verdict v5 **chưa có**.
- Hệ quả: nhánh **chưa merge-ready**. Cần một trong hai: (a) sửa credential rồi chạy lại review trên
  `d3fc16c..HEAD`, hoặc (b) người phụ trách tự review và ghi rõ "miễn review vòng 5".
- Làn nhanh đầy đủ đã chạy: lần 1 **1 đỏ** (`test_bbox_area_watch::test_cot_ref_va_n_kiem_lai_duoc`
  canh `CSV_HEADER[-3:-1]` theo **vị trí tuyệt đối** ⇒ đỏ oan khi thêm 4 cột vào cuối — đúng chỗ **nên**
  thêm). Đã đổi sang canh **theo tên**; lần 2 ghi kết quả ở dưới.

### Việc tiếp theo (theo thứ tự)

1. **Sinh artifact** cho `mat_*` trên cây sạch (`.scratch` phải cất đi) ⇒ mới được trích "N/N bước".
2. **Chấm lại toàn pool theo tiêu chí CỦA CHÍNH CỔNG** (`tam ∧ phu≥0,5 ∧ chua≥0,6`, và luật 2 bước liền)
   bằng `--max-mau 0` + `phan_bi_phu()`, kèm **đường cong ngưỡng** (`chua` 0,3/0,5/0,6/0,8 và "giao
   >0"): mốc "3,90 %" chỉ là **một điểm** của đường cong (≥0,5 → 32 mẫu; ≥0,6 → 29; giao>0 → 123).
   Đồng thời in **bảng lý do 17 phiên bị loại** (thiếu `bbox_w/h` — lược đồ CSV trước 21-11).
3. **D1 (sửa cơ chế) chỉ sau khi có số**: `--tu-do`/`settle` hiện **không biết** bước bị cổng MẶT phủ
   định; nghiệm thu phải là "≥ 3 phiên, ≥ 8 bước/đoạn có mask tô đặc lại trên **vùng mặt**". Dạng đúng
   là **reset bộ đếm về 0** mỗi bước bị phủ định, **không** phải "đóng băng" (không có lối ra = lặp lại
   lỗi 24-11: 44,3 % phiên trắng).
4. **Cần người**: quay **một phiên 40 s** đúng kịch bản "vật → bỏ ra ngoài → mặt vào đúng chỗ → vật về"
   (ô bằng chứng lớn nhất còn trống — agent không tự làm được vì cần webcam + người thật).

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

### Bổ sung (tiếp): script đo **tự khai "cổng tắt do ô chọn"** + một mâu thuẫn mới phải soi

- `CongMat.cho_phep_bam_mat` có nghĩa **ngược** với giả định ban đầu: `True` = người dùng **cố ý** chọn
  ô phủ mặt ở `chon()` ⇒ cổng TẮT cả phiên. Script đo nay đọc đúng cờ này và khai `cong_tat_do_o_chon`
  thay vì đếm thành "bỏ sót" (lớp bug 28-11: "cổng tự tắt thì phải tự khai"). Khoá bằng
  `tests/test_hieu_qua_cong_mat.py::TestCoCongHieuLuc` (2 test).
- **MÂU THUẪN CHƯA GIẢI (không được trích số cổng cho tới khi xong):** cùng clip `binh2.mp4`, cùng ô
  `330,330,150,360`: lần chạy **360 frame** cho `bam_mat_n = 0` (cổng không bật lần nào); lần chạy
  **60 frame** cho `bat = 6`, `dien_tich_mask_bi_an = 357 879 px`, trong khi thước đo độc lập của tôi
  (YuNet trên chính frame nguồn) ra **0 bước** ô phủ >½ mặt. Hai lần chạy khác nhau vì **SAM 2 không
  tất định** (ô khác ⇒ cổng chấm khác), nhưng 0 → 6 là chênh lớn; hai nghi phạm:
  (a) `CongMat(moi_buoc=2)` nên `bam_mat` "cũ" 1 bước ⇒ lệch pha với ảnh tôi chấm;
  (b) cổng chấm theo `phu/chua` **tại thời điểm bước**, còn tôi chấm lại theo `frame_idx` của record.
  Cách chốt (chưa làm): so **trong cùng một lần chạy** — đọc `mat_phu/mat_chua/mat_tam` (cột mới 29-11)
  cạnh `bam_mat` của chính record đó, không qua video. Đây đúng là việc mà A1 mở khoá.
- Cổng kiểm: `ruff` sạch; `pytest tests/test_hieu_qua_cong_mat.py tests/test_live_cong_mat.py
  tests/test_do_cong_mat.py` = **57 pass**.

---

## Bổ sung 29-11: đo trên clip THẬT của người dùng — `data/test-binh.mp4`, vật = **chai tím**

### 1. Input
- `data/test-binh.mp4`: **1517 frame · 29,96 fps · 720×1280 · 50,6 s** (người dùng bỏ vào `data/`; không có
  file link rời — "link file" chính là đường dẫn clip).
- Vật cần bám: **chai xịt nhãn TÍM**. Cắt clip con `data/tmp_testbinh/chai_vaolai.mp4` = frame **200..1399**
  (40,1 s) để frame đầu **có chai**; ô chọn `474,258,113,242` = blob tím của nhãn, **kiểm bằng ảnh**
  `data/tmp_testbinh/chai_frame0.jpg` (ô bám đúng thân chai, không ôm tay).

### 2. Xử lý
```
.venv/bin/python tools/run_live.py --source data/tmp_testbinh/chai_vaolai.mp4 \
  --bbox 474,258,113,242 --image-size 192 --no-reid --max-frames 700 \
  --metrics-csv data/tmp_testbinh/chai_metrics.csv
```
Chấm (`.scratch/cham_chai.py`): blob **tím** HSV 118..168 = "chai"; **YuNet 2023mar @0,6** = "mặt";
`phu_mat` = diện tích(mặt ∩ ô) / diện tích(**ô**) ≥ 0,5 ⇒ "ô phủ mặt".

### 3. Kết quả — artifact `data/clip_test_binh_chai_tim_2026-11-29_metrics.json` (`git_rev 5596a18`)

| đại lượng | số |
|---|---|
| bước | **700** (headless, @192, re-ID TẮT) |
| mean / p95 | **97 / 125 ms** |
| có mask | 451/700 = **64,4 %** |
| **mask nằm trên chai** (khi có mask) | **229/451 = 50,8 %** |
| chai trong khung (HSV — cận dưới) | 317/700 |
| **ô phủ mặt ≥ 0,5** | **26/430 bước**, max 0,99 |
| các bước đó | 140–164 · 170 · 178–184 · 227–228 · 232 · 268 |

Diễn biến theo bước: `0–139` chai+mask → **`140–291` chai VẮNG, mask vẫn vẽ** (toàn bộ 26 bước phủ mặt nằm
trong đoạn này) → `292–393` chai+mask → `394–487` vắng → **`488–560` chai CÓ trong khung mà mask SAI** (73
bước) → `561–574` chai, không mask → `590–687` vắng, phần lớn không mask → `689–699` chai+mask.

### 4. Kết luận
- **Tái hiện đúng triệu chứng người dùng báo** ("đưa vật ra khỏi màn thì nó focus vào mặt"): chai rời khung ở
  bước ~140, ô nhảy sang **mặt** và phủ mặt **26 bước liền** trong 140–268.
- Yêu cầu "rời khung bao lâu, đưa lại vẫn đúng vật" **CHƯA đạt**: khi có mask chỉ **50,8 %** nằm trên chai.
- Đoạn `292–393` bám lại được **nhưng trùng lúc chai quay lại khung** ⇒ **không** chứng minh được "nhớ vật";
  muốn chứng minh phải có đoạn chai vắng **rồi** vào lại và đo riêng cửa sổ sau khi vào.

### 5. Cảnh báo cách đọc số
- HSV chỉ thấy chai khi **nhãn tím hướng về camera** ⇒ 317/700 là **CẬN DƯỚI**; các đoạn "vắng" gồm cả lúc
  chai bị **quay mặt sau** (nhãn trắng) — đừng đọc thành "chai đã ra khỏi khung" cho mọi đoạn.
- `phu_mat` ở đây do **tôi** chấm (mẫu số = diện tích **MẶT**); **khác mẫu số** với `mat_phu` của cổng
  (`face_guard.phan_bi_phu` = diện tích **Ô**) ⇒ **cấm** so trực tiếp hai cột này (xem ticket
  `.scratch/cong-mat/ticket-mat-phu-la-so-cu.md`).
- **n = 1** lần chạy, SAM 2 không tất định ⇒ chưa được tuyên bố A/B trên clip này.

### 6. Next steps
1. Dùng chính clip này làm **bộ kiểm định danh tính**: hai mốc — "mask nằm trên chai khi chai trong khung"
   (hiện **50,8 %**) và "ô phủ mặt khi chai vắng" (hiện **26 bước** trong 140–268).
2. Bật/tắt **từng cơ chế trên cùng clip** (`--reid` · `--cong-mat` · `--tu-do` · `--lost-reset-streak`) để
   xem cái nào hạ được 26 bước phủ mặt **mà không** đánh mất `488–560`.
3. Đoạn `488–560` (chai có mặt, mask sai 73 bước) là ca mới, **chưa có trong bộ đóng băng 10 phiên** ⇒ thêm
   vào bộ luật cổng khi chốt.

---

## Bổ sung 29-11 (khuya): A/B trên CÙNG clip — **re-ID thắng ở cả 3 thước đo**

### Input / lệnh
- Clip: `data/tmp_testbinh/chai_vaolai.mp4` (frame 200..1399 của `data/test-binh.mp4`), ô chọn
  `474,258,113,242` (nhãn tím của chai), `--image-size 192`, headless.
- Hai cấu hình, mỗi cấu hình **3 lần × 320 bước** + 1 lần **700 bước**:
  - `khong-reid`: `--no-reid`
  - `reid-object`: `--reid --reid-cue object --reid-obj-threshold 0.75 --reid-obj-ncc-min 0.40`

### Kết quả (`data/clip_test_binh_chai_tim_2026-11-29_metrics.json` — 8 dòng, mỗi dòng có `lenh`/`git_rev`/`do_luc`)

| lần chạy | bước | có mask | mask trên chai | ô phủ mặt ≥0,5 | max |
|---|---|---|---|---|---|
| `base_final` (e445c3a, `git_dirty_code=false`) | 320 | 236 | **134 (56,8 %)** | **24/215** | 0,99 |
| `base_lan2` | 320 | 236 | 134 (56,8 %) | 24/215 | 0,99 |
| `base_lan3` | 320 | 236 | 134 (56,8 %) | 24/215 | 0,99 |
| `baseline` | 700 | 451 | 229 (50,8 %) | 26/430 | 0,99 |
| `reid_final` (e445c3a, `git_dirty_code=false`) | 320 | 141 | **132 (93,6 %)** | **0/120** | 0,21 |
| `reid_lan2`, `reid_lan3` | 320 | 141 | 132 (93,6 %) | 0/120 | 0,21 |
| `reid_obj` | 700 | 329 | 311 (94,5 %) | 0/308 | 0,21 |

Ba lần mỗi cấu hình **trùng khít tới từng số** ⇒ chênh lệch **không** phải nhiễu "SAM 2 không tất định",
mà là khác cơ chế.

### Diễn biến (lấy từ khoá `doan` của artifact)
- Chai rời khung ~**115–291**:
  - **không-reid**: **vẫn vẽ mask** suốt (140–182, 189–200, 225–232, …) và **24 bước ô phủ mặt ≥ 0,5** nằm
    gọn trong đoạn này — đúng triệu chứng người dùng báo.
  - **reid-object**: **không vẽ gì** (115–291 `vang,khong_mask`) — đi tìm lại, không bịa mask.
- Chai về ở **292**: reid-object bắt lại ở **294** (2 bước; 292–293 chưa có mask).
- Đoạn **488–560** (chai trong khung, mask SAI): không-reid sai **73 bước**; reid-object đúng
  (489–582 `chai+mask`).

### Vấn đề & cách xử lý
- **`--cong-mat` KHÔNG đo được trên CLI**: `run_live.py:992-1030` chỉ dựng `CongMat` khi `--smooth`, mà
  `--smooth` **vô hiệu nếu thiếu `--display`** (dòng 736) ⇒ lần chạy `--smooth --cong-mat` rơi về headless,
  `run_info` ghi `cong_mat: null`, 4 cột `bam_mat/mat_phu/mat_chua/mat_tam` rỗng **700/700**. Ghi nhận là
  **chưa đo**, **không** phải "cổng bắt 0 lần" (bẫy "0/None ≠ đã đo").
- **`git_dirty_code = true` ở cả 6 lần chạy đầu chỉ vì `.scratch/` chưa track**: `tools/run_live.py:_git_dirty`
  chỉ loại `data/`, trong khi `scripts/` đã loại `.scratch` từ `b4d57a2`. Nay sửa (`e445c3a`) + test
  `TestGitDirtyBoQuaScratch` (4 ca: scratch / data / sửa file thật / cây sạch). Đo lại trên cây sạch ra
  `git_dirty_code: false`, số **trùng khít**. Trước khi sửa: `./run lint` xanh, `./run test` **2468 passed**.

### Cảnh báo khi trích số
- Đây **KHÔNG phải mIoU mask vs GT** (clip không có GT mask): chỉ là "ô bao có nằm trên chai không".
- `phu_mat` ở mục này lấy mẫu số = diện tích **ô**; cột `mat_phu` của cổng lấy `phu` = giao/ô còn `chua` =
  giao/**mặt** ⇒ không so trực tiếp hai cột.
- HSV chỉ thấy chai khi **nhãn tím hướng về camera** ⇒ "chai trong khung" là **cận dưới**.
- Kết quả **không** mâu thuẫn kết luận 23-11 trên `binh1` (re-ID nhận lại **sai**): clip đó vật **không** rời
  khung. Đây là clip **rời-khung-rồi-vào-lại** đầu tiên của repo — đúng điều kiện AGENTS §6 nêu là còn thiếu.

### Next steps
1. Đo `--cong-mat` đúng đường (`--display --smooth`, hoặc mở đường headless có cổng) — hiện **0 số**.
2. Chấm **mIoU mask vs GT** trên clip này (tô GT ~12 frame, có cả frame chai vắng) để thay proxy "ô trên chai".
3. Thử `--lost-reset-streak` + `--settle-steps` trên cùng clip: xem cổng nghi có cắt mất ca bắt lại ở bước 294.

## Bổ sung 29-11 (đêm) — chạy ĐÚNG bộ cờ `./run demoip`

`./run demoip` = `--display --smooth --no-reid --mask-threshold -1.0 --box-smooth-tau-ms 125 --tu-do 17 --cong-mat --image-size 192 --trajectory-seconds 5` (`run:351-357`). Bỏ `--display --smooth --cong-mat` (cần cửa sổ — xem mục trên), phần còn lại chạy headless 320 bước, cùng clip + cùng ô chọn:

| cấu hình | có mask | trên chai | bước ô phủ mặt ≥0,5 | max |
|---|---|---|---|---|
| `demoip` (không re-ID) | 236 | 134/236 = 56,8 % | **33/215** | 0,92 |
| `demoip` + `--reid` | 141 | 132/141 = 93,6 % | **0/120** | 0,21 |

**`--mask-threshold -1.0` làm triệu chứng NẶNG HƠN** (24 → **33** bước phủ mặt): mask nở ra ⇒ ô bao to ra ⇒ phủ mặt nhiều hơn. Bộ cờ đang ship *một mình* không chữa được ca này.

33 bước đó là `140,145,152–165,167,168,170–172,178–182,184,186,189,227,228,232,268` — **toàn bộ nằm trong 140–291**, đúng đoạn chai đã rời khung.

## Kết luận cho buổi demo

Với kịch bản "vật rời khung rồi vào lại", `./run demoip` cần thêm **`--reid`** (cờ người dùng đứng sau nên đè được mặc định `--no-reid`): cùng clip, mask-trên-chai 56,8 % → **93,6 %**, ô phủ mặt 33 → **0**.

Đổi mặc định thì không được ẩu: bảng 2×2 ngày 23-11 trên `binh1`/`be2` (**có GT**) cho re-ID thua (0,4236 vs 0,7794). Hai bộ clip khác nhau cho kết luận khác nhau ⇒ chọn theo **kịch bản demo**, không theo một clip. Đề xuất: thêm biến thể `./run demoip --reid` có ghi chú "dùng khi demo cảnh vật rời/vào khung".

Caveat giữ nguyên: đại lượng là "ô bao có nằm trên chai" (HSV nhãn tím), **không** phải mIoU mask vs GT; và 2 cấu hình có bật/tắt re-ID nên `tren_chai` không so được với bảng 700 bước ở trên theo nghĩa "cùng số bước có mask".

## Bổ sung 29-11 (khuya) — chuẩn bị bộ GT cho mIoU + một đính chính

### Đã dump mask 11 frame cho CẢ HAI cấu hình

`tools/run_live.py --source data/tmp_testbinh/chai_vaolai.mp4 --bbox 474,258,113,242 --image-size 192
--max-frames 505 --dump-mask-frames 30,140,150,200,260,292,294,300,350,400,500 --dump-mask-dir
data/tmp_testbinh/masks_<cfg>` (`khong_reid` và `reid` = `--reid --reid-cue object
--reid-obj-threshold 0.75 --reid-obj-ncc-min 0.40`). Mỗi thư mục 11 PNG + `manifest.json`.

Diện tích mask (px, ngưỡng 127):

| frame | chai (proxy HSV) | không re-ID | re-ID |
|---|---|---|---|
| 30 | có | 36 604 | 36 604 |
| 140 | vừa rời khung | 1 211 (rác) | **0** |
| 150 | vắng | **10 711 — trên MẶT** | **0** |
| 200 | vắng | 0 | 0 |
| 260 | vắng | **32 427 — mặt/tóc** | **0** |
| 292 | vừa về | 11 103 | 0 |
| 294 | vừa về | 18 396 | 0 |
| 300 | có | 27 899 | 26 909 |
| 350 | có | 28 472 | 27 766 |
| 400 | chưa rõ (cả hai 0) | 0 | 0 |
| 500 | có | 25 581 | 25 712 |

⇒ Triệu chứng người dùng báo nằm đúng ở **150** và **260**: không re-ID vẫn tô 10,7k / 32,4k px trong
khi chai đã rời khung; re-ID **không tô gì** ở mọi frame vắng.

Kiểm chéo đường dump: `mask_area` trong CSV của **chính lần dump** trùng **tới từng pixel** với diện
tích file PNG (frame 300 → 26 909 ở cả hai) ⇒ dump không lệch frame, số file dùng được để chấm GT.

### Đính chính: bước bắt lại là **294–295**, không cố định 294

`reid_final_metrics.csv`: `reid_score 0,978` ở **293** ⇒ `reacquired=1` ở **294**; lần dump này
`reacquired=1` ở **295**. Chênh **1 bước** giữa hai lần chạy (không phải lỗi): `reid_reacquire_confirm
= 2` nên bước chốt nhích theo điểm của lần đó. Đã sửa câu trong `AGENTS.md` §6 từ "294 / trễ 2 bước"
thành "294–295 / trễ 2–3 bước".

### Việc của NGƯỜI (~10 phút) để có mIoU thay cho proxy

```bash
./run gt --clip data/tmp_testbinh/chai_vaolai.mp4 --ten chai_tim \
  --nguoi-gan "<tên người tô>" \
  --frames 30,140,150,200,260,292,294,300,350,400,500
# tô silhouette chai; frame chai vắng thì bấm nút "không có vật" của UI (ghi `gt_rong` vào
# index.json) — đừng để trống rồi hiểu ngầm, `score_miou` chỉ bỏ chấm khi index khai `gt_rong`.
# Đính chính 29-11: `--phuong-phap-gt` là cờ của `score_miou lbl`, KHÔNG phải của `gt_gan_nhanh`
# (bản log trước ghi sai ⇒ lệnh sẽ chết với "unrecognized arguments"); `gt_gan_nhanh` tự ghi
# `phuong_phap_gt` vào index.json.
./run miou score --gt docs/gt/chai_tim --pred-dir data/tmp_testbinh/masks_khong_reid \
  --out data/miou_chai_tim_khong_reid.json
./run miou score --gt docs/gt/chai_tim --pred-dir data/tmp_testbinh/masks_reid \
  --out data/miou_chai_tim_reid.json
```

Ba điều phải nói kèm khi trích số:

1. GT rỗng ⇒ **không chấm** frame đó (AGENTS §6). Muốn chứng minh "re-ID không bịa mask" thì đọc
   `mask_area = 0`, **không** trông vào mIoU tăng.
2. Frame **400**: cả hai cấu hình 0 px nhưng proxy HSV không phân biệt được "chai vắng" với "chai
   quay mặt sau" ⇒ cứ để trống, và **đừng** dùng nó làm bằng chứng.
3. 11 frame < ngưỡng 30 mẫu ⇒ `mIoU_p05 = None`; chỉ đọc `mIoU` mean + `frames`.

### Việc đã xong trong cùng lượt: provenance "code bẩn" còn MỘT định nghĩa

Đóng phần còn nợ của ticket `.scratch/provenance-scratch/ticket-4-cho-con-sot.md`: `src/provenance.py`
(`BO_QUA = ("data/", ".scratch/")` + `la_code_ban(porcelain)`), 5 đường còn sót nay gọi nó
(`bench_gpu_binh2`, `gt_noise`, `measure_hud_jitter`, `measure_watchdog`, `tools/run_live`), và
`do_hieu_qua_cong_mat` khai đủ `git_dirty_bo_qua: ["data", ".scratch"]`.

Đo trên cây thật (chỉ `.scratch/` + `data/` bẩn): `run_live._git_dirty() = (True, False)`,
`gt_noise._dirty_code() = (True, False)`, `measure_hud_jitter._git_dirty_code() = False` — trước bản
sửa cả ba đều `True` (đúng lỗi ticket mô tả). `./run lint` xanh · `./run test` **2 493 passed**,
6 deselected (345 s) · `tests/test_provenance_git.py` 19 ca phân loại + 5 đường, lật cờ cả hai chiều.

## Bổ sung 29-11 (khuya) — review độc lập: 3 P1, đã sửa cả 3

**Ai review:** Mistral Vibe CLI (`pi__vibe`; model khác, ngữ cảnh mới, chế độ **chỉ đọc**). Tool `task`
(HerdR) hỏng **3 lần** ở `reviewer`/`general`/`explore` ("Failed to create herdr execution pane") ⇒
theo §9.3 phải đổi đường; ghi lại đây vì lỗi lặp lại nhiều lần.

**Phạm vi:** `git diff 5596a18..HEAD` (6 commit).

| # | mức | phát hiện | đã sửa |
|---|---|---|---|
| 1 | P1 | Artefact khai `git_dirty_code` là **chuỗi** `"false"` (truthy trong Python!) và **2/10 dòng thiếu hẳn khoá**; cổng `check_artifact_provenance` chỉ so `git_rev` nên cả hai lọt CI | `schema 2`: mọi dòng **bool**, giá trị gốc giữ ở `git_dirty_code_raw` + lý do ở `git_dirty_code_ghi_chu`; `buoc_o_phu_mat_50` thành **list** (trước có dòng là int) + `phu_mat_n`/`buoc_o_phu_mat_n` là mẫu số tường minh. Cổng thêm `kiem_kieu_provenance()` (bắt chuỗi + dòng thiếu khoá **khi dòng khác trong cùng list có khai**) + **6 test**; luật cố ý HẸP vì bắt mọi dict có `lenh` sẽ đỏ **113 dòng** artifact schema cũ ⇒ cổng mất tác dụng |
| 2 | P1 | Câu trong AGENTS §6 ("các dòng 320 bước đo trên cây sạch `e445c3a`, `git_dirty_code=false`") **sai theo từng dòng** | viết lại theo từng dòng: 2 dòng `e445c3a`, 6 dòng `c4a5063`, 2 dòng `demoip` đo lại tại `14bc0c5` |
| 3 | P1 | Script chấm nằm ở `.scratch/cham_chai.py` (**chưa track**) ⇒ số "ô phủ mặt" không tái lập trên clone sạch, và chính nó sinh ra dòng thiếu khoá | thành `scripts/cham_o_tren_chai.py` (`14bc0c5`), CLI thật, provenance lấy từ `src/provenance`; thêm `phu_mat_n` |

**Đo lại để chứng minh, không chỉ sửa chữ** (cùng clip/ô/cờ, cây sạch `14bc0c5`):

- Chấm lại **cả 8 dòng cũ** bằng script mới: `buoc / co_mask / tren_chai / tren_chai_khi_co_mask /
  số bước phủ mặt / phu_mat_max` **trùng khít** ⇒ số cũ không phải "đoán"; khác biệt duy nhất là tôi
  làm tròn khi so.
- Chạy lại **2 dòng `demoip`** (bộ cờ đang ship, re-ID tắt): `320 bước · co_mask 236 · trên chai
  134/236 = 56,8 % · ô phủ mặt 32/215 (max 0,93)`; thêm `--reid-cue object`: `141 · 132/141 = 93,6 %
  · 0/120 (max 0,21)`.
- **33 → 32/215**: chênh **1 bước** giữa hai lần chấm cùng cấu hình. Mẫu số là **215**, không phải
  320, vì bước không có ô thì không chấm được — đúng lý do phải có `phu_mat_n`.
- Cổng provenance trên toàn `data/`: **157 artifact · 0 lỗi schema**;
  `tests/test_check_artifact_provenance.py` + `tests/test_provenance_git.py` = **53 passed**.

**Còn nợ:** (a) mIoU mask vs GT — cần **người** tô 11 frame (lệnh ở mục trên); (b) review **vòng 2**
trên chính phần vừa sửa (P1 của lượt này **chưa** được review lại); (c) ticket
`.scratch/provenance-scratch/ticket-4-cho-con-sot.md` chưa được track nên nằm ngoài git.

## Bổ sung 29-11 (khuya) — ĐO CỔNG MẶT lần đầu: bắt 7/32, bỏ sót 25

**Vì sao phải đo:** triệu chứng người dùng báo là "đưa vật ra khỏi khung ⇒ ô bám sang MẶT". Bộ cờ
đang ship (`./run demoip`, `run:351-357`) **có** bật `--cong-mat`, nhưng từ 28-11 tới nay **chưa có
một con số nào** cho câu "cổng có chặn được không": cổng chỉ dựng ở đường `--display --smooth` và ở
worker, còn đường headless thì `cong_mat = null`, 4 cột `bam_mat/mat_*` **rỗng 700/700**.

**Cách đo (không nạp SAM 2):** cổng là hàm của `(frame, bbox)` + YuNet, mà `bbox` từng bước đã nằm
trong CSV ⇒ `scripts/cham_cong_mat.py` replay **chính** `CongMat` (không chép lại luật `tam ∧ phu ∧
chua`), nối trạng thái y `src/smooth_display.py:389-403`:

- `chon()` một lần với ô CHỌN `474,258,113,242` ⇒ `cho_phep_bam_mat = False` (ô chọn không phải mặt);
- mỗi bước: có mask ⇒ `kiem(frame, bbox)`; mask rỗng ⇒ `kiem(frame, None)` (zero-hoá nhịp "2 bước
  liên tiếp");
- giữ nguyên `moi_buoc = 2` (YuNet chỉ dò mỗi 2 bước) ⇒ chi phí và kết quả khớp runtime.

**Input → xử lý → output**

| input | xử lý | output |
|---|---|---|
| `data/testbinh_1129_lan9_demoip-khong-reid_metrics.csv` (320 bước, cây sạch `967aa70`) + clip `data/tmp_testbinh/chai_vaolai.mp4` | replay `CongMat` | `data/cong_mat_demoip_2026-11-29_khong-reid_metrics.json` |
| `data/testbinh_1129_lan10_demoip-co-reid_metrics.csv` (320 bước, cùng cây) | replay `CongMat` | `data/cong_mat_demoip_2026-11-29_co-reid_metrics.json` |

**Số đo (YuNet 9,2 ms/bước ở lượt không re-ID, 5,9 ms ở lượt re-ID — máy bận khác nhau, đừng trích
như hằng số):**

| cấu hình | bước | đã chấm | đạt thô (đủ 3 điều kiện) | **ẨN** (`bam_mat`) |
|---|---|---|---|---|
| demoip-khong-reid | 320 | 236 | 10 | **7** (bước 154–160) |
| demoip-co-reid | 320 | 141 | 0 | **0** |

Đối chiếu với cột `buoc_o_phu_mat_50` của dòng `demoip-khong-reid` trong artifact 29-11 (32 bước):

- **bắt đúng 7** (154–160) — cả 7 đều nằm trong 32 bước "ô phủ mặt";
- **ẩn oan 0**;
- **bỏ sót 25** (140, 145, 152–153, 161–165, 167–168, 170–172, 179–183, 185, 188–189, 227–228, 268).

**Vì sao bỏ sót (đọc hình học từng bước, không suy diễn):**

- **21 bước: `chua` < 0,6** trong khi `tam = True`, `phu` 0,52–0,59. Nguyên nhân là **mặt TO HƠN ô**:
  bước 165 ô `181×283` / mặt `259×312`; bước 180 ô `202×276` / mặt `249×296` ⇒ `chua` = phần MẶT nằm
  trong ô = 0,33–0,55. Luật `chua ≥ 0,6` sinh ra để loại ca ngược lại (ô **to hơn** vật, chỉ chạm cằm
  — ca `074451` ngày 28-11) ⇒ nó **không** dùng được cho ca "ô nằm trên MỘT PHẦN của mặt to".
- **1 bước: `phu` = 0,43** (ô rộng hơn mặt).
- **3 bước: đạt cả 3 điều kiện nhưng lẻ từng bước** ⇒ không đủ `so_buoc = 2` (268 là một trong số đó:
  `phu` 0,54 · `chua` 1,00 · `tam` True).

**Kết luận phải nói kèm hai điều:** (a) đường `--reid` trên cùng clip cho **0/120** bước phủ mặt ⇒
kịch bản "vật rời khung rồi vào lại" **vẫn phải** `./run demoip --reid` (cờ người dùng đứng sau nên
đè được — `run` ghi rõ); (b) **cấm** hạ `nguong_phu_mat` theo đúng một clip — 28-11 hiệu chuẩn `chua`
trên 7 phiên và nó đang có tác dụng ở đó. Muốn sửa luật thì phải đo lại **cả 7 phiên** với luật mới.

**Ghi lại vào repo:** `AGENTS.md` §6 (nối vào bullet cổng MẶT), commit `9a31521` (2 artifact cổng MẶT
+ 10 CSV lưu từ `data/tmp_*` + `csv_luu` từng dòng để clone sạch chấm lại được), `967aa70` (script
`scripts/cham_cong_mat.py`).

**Còn nợ:** (a) mIoU mask vs GT vẫn cần người tô 11 frame; (b) luật cổng MẶT cho ca "ô nằm trên một
phần mặt to" cần đo trên 7 phiên 28-11 trước khi sửa — chưa làm; (c) clip gốc của chuỗi đo này
(`data/tmp_testbinh/chai_vaolai.mp4`) vẫn nằm ngoài git (lệnh cắt ở mục đầu file).

---

## Bổ sung (29-11, đi tiếp): cổng MẶT đo LẦN ĐẦU, và vì sao mask vẫn vẽ được lên mặt

### 1. Cổng "nghi đổi đối tượng" bắn 0/320 bước — triệu chứng là THẬT

Đọc 2 CSV 320 bước đã commit (`data/testbinh_1129_lan9_demoip-khong-reid_metrics.csv`,
`lan10_demoip-co-reid_metrics.csv`):

| phiên | bước | mask rỗng | `nghi_doi_tuong` | `reacquired` |
|---|---|---|---|---|
| demoip không re-ID | 320 | 84 | **0** | 0 |
| demoip + re-ID | 320 | **179** | 0 | **1** |

Và trong 32 bước "ô phủ mặt ≥0,5" (bản chấm `data/clip_test_binh_chai_tim_2026-11-29_metrics.json`),
**cả 32/32 đều có `mask_area > 0`** và **0/32** nằm trong diện `nghi_doi_tuong`.

⇒ Mask SAI **đã thật sự được vẽ lên mặt**, không phải chỉ là số trong CSV. Trước đây mới chỉ nói
"32/215 bước ô phủ mặt" — chưa chứng minh được nó có hiện ra màn hình; nay chứng minh được.

Đường đi: chai rời khung ⇒ mask rỗng liền **25 bước** (115–139) ⇒ tới bước 140 mask có lại **trên mặt**.
`last_bbox` bị đặt `(0,0,0,0)` khi mất dấu (luật 22-11) nên bước 140 **không có mốc để chấm cú nhảy**
⇒ cổng im. Sau một chuỗi mất dấu, vùng mới được nhận **vô điều kiện**: `bbox_area_ratio` chỉ là cột
chẩn đoán (`src/metrics_logger.py:197-206`), **không ai tiêu thụ**.

### 2. Cổng MẶT (replay `scripts/cham_cong_mat.py`) — bắt 7, bỏ sót 25

Trạng thái nối y `src/smooth_display.py:389-403` (`chon()` một lần, mask rỗng ⇒ `kiem(frame, None)`,
`moi_buoc=2`, chốt sau 2 bước liền). Artefact: `data/cong_mat_demoip_2026-11-29_khong-reid_metrics.json`,
`..._co-reid_metrics.json`.

| | n chấm | cổng ẩn | bắt đúng | ẩn oan |
|---|---|---|---|---|
| demoip không re-ID | 236 | **7** (bước 154–160) | 7 | **0** |
| demoip + re-ID | 141 | **0** | – | 0 |

Bỏ sót 25/32. Lý do đọc từ chính `ly_do` của script: **21 bước `chua` 0,33–0,55 < 0,6**, 1 bước
`phu` 0,43 < 0,5, 3 bước đủ 3 điều kiện nhưng **lẻ từng bước** (không đủ `so_buoc = 2`).
`tam` = **True ở 25/25 bước bị bỏ sót** ⇒ thứ chặn không phải "tâm ô ngoài mặt", mà là `chua`
(phần MẶT nằm trong ô) — **mặt TO HƠN ô** (`mặt ~250×320`, `ô 181–302 px`) nên `chua` thấp dù ô nằm
trọn trên mặt. Hình học này lần hiệu chuẩn 28-11 (7 phiên) **không có**.

### 3. Chạy THẬT đường web (`tools/live_worker.py --cong-mat`) ⇒ 3, không phải 7

```
tools/live_worker.py --source data/tmp_testbinh/chai_vaolai.mp4 --out-dir /tmp/cm_worker \
  --bbox 474,258,113,242 --image-size 192 --vos-every 1 --cong-mat --stop-after-frames 320
# status.json: bam_mat_n = 3, cong_mat_tat_do_o_chon = false, state = stopped, 320 frame
```
Hai đường **khác tích hợp** (worker không có `--mask-threshold -1.0` nên mask không nở; và không có
re-ID — `grep reid src/live_tracking.py` = 0) ⇒ **cấm trộn** con số 7 (CLI `--smooth`) với 3 (worker/web).

### 4. Kết quả ÂM TÍNH: luật DIỆN TÍCH không tách được vùng mặt

`bbox_area_ratio` (EMA tỉ lệ diện tích ô):

| nhóm | n | min | median | max | ≥ 1,8 |
|---|---|---|---|---|---|
| bước ô phủ mặt | 32 | 0,82 | 1,56 | 3,17 | **11** |
| bước bám chai | 195 | 0,19 | 0,89 | 3,28 | **8** |

⇒ thêm luật "diện tích bất thường ⇒ nghi" sẽ **báo oan trên chính clip này** (8 bước bám chai bị nghi).
Đúng chiều với bằng chứng 23-11 (mask_area lớn nhất chỉ 2,0× trung vị, cổng diện tích không cứu được).

### 5. Kết luận cho kịch bản của người dùng

"Vật rời khung rồi vào lại" ⇒ cơ chế **duy nhất** đo được là **`--reid-cue object`**: 0/120 bước phủ
mặt, 179 bước không vẽ gì khi chai vắng, 1 lần nhận lại. Cổng MẶT (bản đang ship) **không** chữa được
triệu chứng (7/32) và **không được** hạ ngưỡng theo đúng một clip này (28-11 hiệu chuẩn trên 7 phiên).
Lệnh cho demo: `./run demoip --reid-cue object` (cờ người dùng đứng sau nên đè được mặc định).

### 6. Nợ

- **mIoU mask vs GT** — vẫn cần người tô ~11 frame (có chai / chai vắng / 292–295); bộ mask đã dump sẵn.
- Replay cổng chỉ đúng cho đường CLI `--smooth`; muốn con số cho web phải **ghi `bam_mat` từng bước**
  ở worker (hiện chỉ có `bam_mat_n` tổng).
- CSV + clip nguồn: CSV đã lưu vào `data/testbinh_1129_lan*_metrics.csv`; **clip cắt**
  `data/tmp_testbinh/chai_vaolai.mp4` vẫn ở thư mục tạm (gitignore) — lệnh cắt ghi ở log 29-11 (mục đầu).
