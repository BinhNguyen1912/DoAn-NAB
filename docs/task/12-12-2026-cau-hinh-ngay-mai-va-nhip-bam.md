# Ngày 11-12-2026 (khuya) — Vì sao "che vật là mất" + cấu hình cho ngày mai + UI nhịp bám

## 🎯 Mục tiêu
Người dùng chạy `./run demoip` (phiên `demoip_1211-201113`, `git_rev 38899ba`) rồi báo:
*"khi tao che nữa vật nó cũng không nhận diện lại được, tìm cấu hình best nhất ngày mai tao đi test,
với UI cho có đổi mới, nhìn như ban đầu"*.

Ba việc: (1) review phiên — tìm nguyên nhân, (2) chọn cấu hình demo bằng SỐ, (3) thêm một chi tiết
UI mới mà không trả giá mỗi frame.

## 📥 Input
`data/demoip_1211-201113_{metrics.csv,run_info.json,summary.json}` — 328 bước, 68,3 s, **không có
video** (`record_raw_path: null`), `loadavg 4,2` (máy bận).

## 🔨 Công việc đã thực hiện

### 1. Review phiên: nguyên nhân là CỜ, không phải model

| Chỉ số | Giá trị |
|---|---|
| `run_info.reid` | **`false`** ← mặc định `./run demoip` là `--no-reid` |
| bước mask rỗng | **206/328 = 62,8 %** |
| `reacquired_count` | **0** — không có tầng nhận lại |
| `nghi_doi_tuong` | 0 |
| `score` khi có mask / khi rỗng | 2,18 / −0,94 |
| `cong_mat_cham_n` | 329, `bam_mat_n` 0 ⇒ cổng MẶT chạy nhưng chưa gặp mặt |

⇒ **`--no-reid` là TẮT TẦNG NHẬN LẠI**, đúng như AGENTS §6: "`--no-reid` KHÔNG phải 'ưu tiên mặt'".
Vật bị che/ra khung thì không có cơ chế nào tìm lại. Không phải model yếu, không phải HUD.

### 2. Chọn cấu hình bằng SỐ (clip `clip_be2`, 441 frame, CÓ GT `docs/gt/vat_be_vaolai`)

Cửa sổ vật VẮNG theo GT = bước 253–337.

| Cấu hình | ms/bước | rỗng cả clip | rỗng TRONG cửa sổ vắng | nhận lại | mIoU (n=7) | bịa khi GT rỗng |
|---|---|---|---|---|---|---|
| @192 `--no-reid` | **138** | 18,8 % | 82/85 (96 %) | — | **0,8594** | 0/3 |
| @192 `--reid` obj | 132 | 20,2 % | 85/85 (100 %) | **[338, 344]** | 0,7921 | 0/3 |
| @320 `--no-reid` | 361 | 19,0 % | 82/85 | — | — | 0/3 |
| @320 `--reid` obj | 351 | **3,2 %** | **12/85** | [265] | — | **2/3 BỊA** |

**@320 + re-ID bị BÁC:** mask bịa **46 015 px (f270)** và **43 497 px (f300)** ở nơi GT **RỖNG**, và
chậm **2,6×**. Đây đúng bẫy AGENTS §6 đã ghi ("re-ID bịa mask khi vật đã rời khung") — con số 3,2 %
rỗng trông RẤT đẹp và hoàn toàn sai.

**@192 so sánh:**
- re-ID **thắng về cơ chế**: nhận lại đúng ở f338 và f344 (sau khi vật vắng 85 bước), trong khi
  `--no-reid` không có cơ chế nào.
- re-ID **thua mIoU 0,067** (0,792 vs 0,859) vì mask frame nhận lại bám rộng hơn (f344: 0,81 → 0,48).
- Nhưng **0,067 < ngưỡng nhiễu của chính clip** (`gt_noise` be2 = **0,1228**) ⇒ **KHÔNG** được nói
  "re-ID kém chính xác hơn"; chỉ nói được "cùng mức, khác cơ chế".

⇒ **Cấu hình ngày mai:**
- Demo thường (không bị che): `./run demoip`
- Kịch bản **che / ra khung rồi vào lại**: `./run demoip-reid` (MỚI)
- **Không** dùng `--image-size 320` với re-ID.

### 3. UI: chấm "nhịp bám" chạy quanh ô
Bỏ thanh thông số (đợt trước) làm mất khả năng phân biệt **"hệ đang cập nhật"** với **"hệ treo,
ảnh đứng"**. Nay: một chấm chạy quanh chu vi ô (3 chấm mờ dần phía sau), chi phí **0,084 ms**.

`pha` tiến trong `consume()` (mỗi bước VOS), **không** trong `render()` (mỗi frame hiển thị) — nếu
đặt ở render thì chấm chạy ~3× nhanh hơn nhịp cập nhật thật (20 lần vẽ/giây vs 7 lần suy luận/giây),
tức nói dối "vừa cập nhật" ba lần cho một lần. Có test khoá.

## 📤 Output / Kết quả
- `./run demoip-reid` chạy thật: 875×656, mean 145 ms, `[re-ID] bật cue=object`.
- `./run lint` sạch · `./run test` 2845 passed (trước đợt UI này) · 4 test mới cho nhịp bám.
- Commit `9433d12`.

## 🐞 Vấn đề gặp phải & cách xử lý

1. **Một cảnh báo của re-ID giải thích đúng triệu chứng người dùng gặp:**
   `[re-ID] CẢNH BÁO: KHÔNG lưu được mẫu đặc trưng nào cho vật (mask bị khung cắt quá nhiều hoặc quá
   nhỏ) ⇒ mất dấu sẽ KHÔNG tự nhận lại được.` — xảy ra khi ô chọn chạm mép khung nhiều
   (`EDGE_MIN_AREA_FRAC = 0,35` của diện tích EMA). **Nếu ngày mai thấy dòng này, phải bấm `r` chọn
   lại ô SÁT vật và KHÔNG ôm mép khung.**
2. **`run` không nhận `--vos-every`** (cờ đó của `live_worker`, không phải `run_live`) ⇒ lần chạy A/B
   đầu chết ngay. Bỏ cờ đó.
3. **Phiên của người dùng không có video** (`record_raw_path: null`) ⇒ không chấm được mIoU/pixel.
   Mọi kết luận ở trên là từ CSV + 4 lần chạy A/B riêng trên clip CÓ GT.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Ngày mai: chạy `./run demoip-reid` VỚI `ghi`** để có `_raw` + `_web` ⇒ lần sau chấm được
      "che nửa vật thì bám còn đúng không" bằng pixel (thứ duy nhất chứng minh được).
- [ ] **Đo cấu hình re-ID trên clip "che NỬA vật"**: `clip_be2` là vật **vắng hẳn**. Ca "che một
      nửa" (đề cương) chưa có clip có GT ⇒ chưa biết re-ID có cứu được không.
- [ ] Ngưỡng `0,75 / 0,40` có **BIÊN HẸP** (min_good 0,770 vs 0,75 = 0,020). Muốn nới phải đo lại
      trên bộ nhãn 17 ca.
- [ ] Nếu máy bận (`loadavg > 3`) thì số ms không trích được — phiên của người dùng có `loadavg 4,2`.

## 📚 Tài liệu tham khảo
- `AGENTS.md` §6: "`--no-reid` là tắt nhận lại", "re-ID bịa mask khi vật rời khung", "chọn cờ theo
  kịch bản demo", bảng 2×2 ngày 23-11.
- `docs/gt/vat_be_vaolai` — GT của `clip_be2` (vật vắng 253–337).
- `docs/task/02-12-2026-cot-ly-do-va-bac-cong-xac-minh-bang-neo.md` — vì sao cổng xác minh của re-ID
  chấm bằng bộ nhớ cuốn, không bằng neo.
