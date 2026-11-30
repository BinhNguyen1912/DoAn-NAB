# `mat_phu`/`mat_chua` trong CSV là số của lần DÒ TRƯỚC, không phải của bước đó

- Nhãn: `ready-for-agent`
- Nguồn: phiên 29-11 (đo hiệu quả cổng MẶT trên `data/binh2.mp4`)

## Triệu chứng (đọc từ artifact, không phải cảm tính)

Hai lần chạy cùng clip `data/binh2.mp4`, cùng ô `330,330,150,360`, cùng `image_size 192`:

| artifact | frames | `buoc_phu_mat` | `cong_bat` | `cong_bo_sot` | `mat_phu` của bước bị ẩn |
|---|---|---|---|---|---|
| `/tmp/binh2_full.json` (`git_rev d32d13e`, dirty_code **false**) | 360 | 44 | **0** | 44 | — |
| `/tmp/binh2_fix.json` (`git_rev d32d13e`, dirty_code **true**) | 60 | 0 | **6** | 0 | 0,62–0,68 |

Trong `binh2_fix`, các bước 12 và 19–23 bị cổng ẩn, và **trong cùng một record**:

```
{"buoc": 19, "co_mat": true, "mat_phu_csv": 0.626, "phu_mat": 0.0, "mask_area": 91600.0}
```

Hai số đó **không thể cùng đúng** trên cùng một frame:
`mat_phu` = (ô ∩ mặt)/diện tích **Ô** = 0,63 ⇒ 63 % ô là mặt;
`phu_mat` = (ô ∩ mặt)/diện tích **MẶT** = 0,0 ⇒ 0 % mặt nằm trong ô.

Đã loại trừ ánh xạ bước → frame: `dung_frame_idx` là `True` (frame_idx tăng, không lặp) nên script
seek đúng frame nguồn, không dùng `ti_le_bu`.

## Hai nguyên nhân ứng viên (chưa tách được — cấm kết luận)

**A. Danh sách mặt bị dán lại giữa hai bước.** `src/face_guard.py:133,137` — `moi_buoc` mặc định
**2**; `_detect()` (`:224-229`) chỉ gọi YuNet mỗi 2 lần gọi rồi **trả lại `self._faces` cũ**. Mà
`kiem()` (`:209-221`) tính `dat = tam and phu>=0,5 and chua>=0,5` **từ danh sách đó**, rồi ghi
`_gan_day`. Hệ quả: (a) cột CSV `mat_phu/mat_chua/mat_tam` ở bước không dò là **số của lần dò trước**;
(b) nếu ô đã rời mặt thì phép so với **vị trí mặt của frame trước** vẫn có thể ra `dat` ⇒ cổng ẩn mask
trên bước mà ô **không** phủ mặt.

**B. Script đo trên frame KHÁC frame cổng đã thấy.** Script seek bằng
`CAP_PROP_POS_FRAMES = frame_idx` khi `dung_frame_idx` (`scripts/do_hieu_qua_cong_mat.py:188-192`).
Nếu nguồn file bị **bỏ frame** (nguồn "chỉ giữ frame mới nhất" / đọc nhanh hơn clip) thì `frame_idx`
vẫn tăng và không lặp nhưng **không bằng chỉ số frame nguồn** ⇒ `cap.read()` trả frame khác ⇒ đo mặt
trên ảnh khác ⇒ `phu_mat = 0,0` một cách vô nghĩa.

Bằng chứng chống lại A (một phần): 6 giá trị `mat_phu` của các bước bị ẩn **khác nhau** (0,684 ·
0,626 · 0,677 · 0,665 · 0,661 · 0,660), trong khi dán lại theo chu kỳ 2 sẽ cho **từng cặp bằng nhau**.
⇒ Không loại được B, và A có thể chỉ đúng một phần (parity của `_lan_goi` bị `chon()`/`bo_qua()` làm
lệch).

## Phép đo TÁCH hai nguyên nhân (làm trước khi sửa)

Ghi vào CSV, mỗi bước: `mat_moi` (1 = lần dò này chạy thật, 0 = dán lại) **và** một vân tay frame
(`frame_idx` của **nguồn** + `hash` 8 byte của ảnh đã đo). Rồi:
- nếu `mat_moi == 1` mà hai bên vẫn lệch ⇒ **B** (sai frame), sửa ánh xạ;
- nếu các bước lệch đều `mat_moi == 0` ⇒ **A** (dán lại), sửa `_detect`/`_gan_day`.

Không được sửa mù: hai bản sửa này **ngược nhau** (A siết cổng, B nới ánh xạ), chọn sai một cái là
đổi hành vi demo. Người đọc CSV (kể cả `scripts/do_hieu_qua_cong_mat.py` qua `mat_phu_csv`) không có cách
nào phân biệt "đo bước này" với "lặp lại lần dò trước".

Đây đúng bẫy đã ghi trong AGENTS §6 (dạng "0/None ≠ đã đo"): một cột trông như phép đo từng bước nhưng
thực chất là trạng thái dán lại.

## Việc phải làm

1. `src/face_guard.py`: `_gan_day` mang thêm `moi: bool` (lần dò này có chạy thật không).
2. `src/metrics_logger.py`: thêm cột `mat_moi` (1/0) cạnh `mat_phu/mat_chua/mat_tam`; **không** đổi
   nghĩa ba cột cũ (artifact cũ phải đọc được).
3. `scripts/do_hieu_qua_cong_mat.py`: `recall`/`cong_bo_sot` chỉ chấm trên bước `mat_moi == 1`; bước
   `mat_moi == 0` ghi vào `cong_chua_cham` (đã có sẵn khoá này) chứ không đếm là bỏ sót.
4. Test bắt hồi quy: dựng `CongMat` với detector giả đếm số lần gọi; `moi_buoc=2` ⇒ bước lẻ có
   `mat_moi == 0` và `mat_phu` **giữ nguyên** giá trị (test phải đỏ nếu ai bỏ cờ `moi`).

## Hệ quả tới số đã công bố

- `cong_bo_sot = 44` trên `binh2_full` **chưa phải bằng chứng cổng bỏ sót**: 44 bước đó có thể là số
  cũ dán lại. Cấm trích "cổng bỏ sót 44/360" cho tới khi chấm lại trên bước `mat_moi == 1`.
- Kết luận trước đó của tôi ("cổng bị tắt từ lúc chọn ô trên `binh2`") là **sai**: `cho_phep_bam_mat`
  = `False` trong lần chạy đó, tức cổng **đang bật**. Đã sửa cách hiểu trong `5596a18`.

---

## Trạng thái: ĐÃ XỬ LÝ (30-11-2026)

- `91a425c` — `CongMat._detect` đặt `self._moi`; `do_gan_day()` trả thêm `moi` (`None` = không chấm /
  `False` = số dán lại); CSV có cột **cuối** `mat_moi` (1/0/trống), 3 cột cũ giữ nguyên nghĩa.
- `b3b66de` + `c222c25` — `scripts/do_hieu_qua_cong_mat.py` chấm recall **chỉ trên bước `mat_moi = 1`**
  (ba nhánh `tuoi`/`dan_lai`/`khong_cham`, có `recall_gop` để so số cũ); `scripts/cham_cong_mat.py` ghi
  `moi` từng bước + `--moi-buoc` để **chấm LUẬT** với mặt dò mỗi bước.
- Test bắt hồi quy: `tests/test_face_guard.py::TestCoMoiDanLai`, `TestCongCam`,
  `tests/test_hieu_qua_cong_mat.py::TestKhoaCuaDongBuoc`, `TestBuocMatDanLai`, `TestBaNhanhVaCongCam`,
  `tests/test_metrics_logger.py::test_cot_mat_moi_ba_trang_thai`. **Diễn tập ĐỎ**: bỏ cờ `moi` ⇒ 4 test
  đỏ; bỏ lọc `tuoi` ⇒ 3 test đỏ; đổi khoá về `mat_moi_csv` ⇒ 3 test đỏ.
- Hệ quả đã đo: `moi_buoc = 2` ⇒ **118/236** bước (demoip-khong-reid) và **71/141** (demoip-co-reid) là
  số DÁN LẠI; trên clip này phán quyết của cổng **không đổi** (cùng 7 bước ẩn 154–160).
- Kết quả đo + log: `docs/task/30-11-2026-mat-moi-va-cham-lai-cong-theo-buoc.md`,
  artifact `data/cong_mat_theo_buoc_2026-11-30_metrics.json`.
- **Còn nợ (ticket riêng)**: `.scratch/cong-mat/ticket-cong-mat-lech-buoc-smooth-display.md`
  (dòng CSV có thể mang số của bước VOS kế tiếp — ~1 % dòng, có từ 28/29-11).
