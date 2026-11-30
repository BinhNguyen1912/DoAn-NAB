# Đường `--smooth`: dòng CSV có thể mang nguyên liệu cổng MẶT của bước VOS KẾ TIẾP

- Nhãn: `needs-triage`
- Nguồn: review độc lập 30-11 (vòng 1 P2, vòng 2 P1/P3 — sửa neo dòng)

## Triệu chứng (suy từ code, chưa đo trên phiên)

`src/smooth_display.py`, đường `--smooth`:

- `:548` `dang_bam_mat = worker.bam_mat()` — **lấy khoá lần 1**, dùng cho HUD
  (`visualizer.render(..., bam_mat=dang_bam_mat)`);
- `:597` `bam_buoc = worker.bam_mat()` — **lấy khoá lần 2**, dùng cho CSV;
- `:600` `_gd = worker.do_gan_day()` — **lấy khoá lần 3** (đọc `CongMat._gan_day`);
- `:618-635` cả ba đi vào **một** `FrameRecord` cho `stamped.seq`.

Worker (`InferenceWorker._loop`) đặt `self._bam_mat` và `cong._gan_day` **trước** khi publish
`stamped.seq+1`. Hai lần lấy khoá (:597, :600) cách nhau cả `watch.update()`/`visualizer.consume()` ⇒
nếu lần thứ hai rơi sau thời điểm publish thì dòng của `seq N` mang số của bước `N+1` (cửa sổ ~ms trên
bước ~100 ms ⇒ ước ~1 % số dòng). Chiều ngược (số CŨ hơn) không xảy ra. Mỗi frame còn **hai** lần đọc
`bam_mat()` (HUD ở :548, CSV ở :597) ⇒ HUD và CSV cũng có thể lệch nhau.

`mat_moi` (30-11) khai "bước này dò thật hay dán lại" cho **cùng** lần `kiem()` với `mat_phu` ⇒ `mat_moi`
nhất quán với `mat_*`; cái lệch là **dòng CSV ↔ bước VOS**, và nó có từ 28/29-11 (cả `bam_mat`, không
riêng cột mới).

## Vì sao phải sửa (không chỉ là "1 %")

Review vòng 2 chỉ ra race này **tạo ra được** một tổ hợp dữ liệu mà script chấm phải xử lý: dòng của
`seq N` có `bam_mat = 1` (của bước N+1) nhưng `mat_moi` trống (bước N mask rỗng ⇒ `bo_qua()`). Từ 30-11
tổ hợp đó vào nhánh `cong_bat_khong_cham` (không vào tử/mẫu số nào), nhưng gốc vẫn là race.

## Việc phải làm

1. Snapshot `(bam_mat, gan_day)` vào `StampedResult` **lúc publish** (một chỗ, một khoá), hoặc một
   accessor duy nhất trả cả hai + `seq`; HUD và CSV dùng **cùng** một giá trị.
2. Ghi `seq` vào CSV (cột mới ở CUỐI) để kiểm chéo: `seq` của dòng phải bằng `seq` đã dùng cho
   `bam_mat`/`mat_*`.
3. Test: worker giả publish 2 kết quả liên tiếp; dòng của `seq 1` **không** được mang số của `seq 2`.

## Vì sao chưa sửa ngay (30-11)

Không chặn merge: bộ ba `mat_moi` + `mat_*` + `bam_mat` vẫn nhất quán **nội bộ** (cùng một lần `kiem()`),
cái lệch là chỉ số bước (~1 % dòng, có từ trước). Sửa đúng phải đụng `StampedResult` + worker + CSV +
test tích hợp (> 1 giờ), và chưa có phiên nào đếm được số dòng lệch thật ⇒ **không sửa mù**.

---

## ĐÃ SỬA (30-11, phiên "tiếp tục đi" sau khi đóng ticket `mat_phu`)

- `StampedResult` có thêm `bam_mat: bool` + `gan_day: dict`, chốt **một khoá, một chỗ** trong
  `InferenceWorker._loop` ngay lúc publish (`self._stamped = StampedResult(..., bam_mat=bam_mat,
  gan_day=_gd_buoc)`). Cờ `cham_cong` phân biệt "bước này CÓ chấm cổng" với "cổng bị tắt (`chon()` phủ
  mặt)": bước không chấm ghi `{}` — "chưa chấm", **không** phải số nhớ từ bước trước.
- Vòng hiển thị dùng `stamped.bam_mat` cho **cả** HUD và CSV, `stamped.gan_day` cho `mat_*` ⇒ bỏ hẳn 3
  lần lấy khoá rời nhau (HUD ↔ CSV không còn lệch nhau).
- CSV có cột **CUỐI** `buoc_seq` (số thứ tự lần suy luận, `FrameRecord.buoc_seq`); `_record_from` nhận
  `buoc_seq=`; `scripts/do_hieu_qua_cong_mat.py::_kiem_seq` đếm `buoc_seq_lech` — **đại lượng này chỉ đo "vòng hiển thị bỏ một lần publish"**, KHÔNG phát hiện được race (buoc_seq sinh từ cùng stamp, xem docstring hàm + AGENTS §6).
- Test: `tests/test_smooth_display.py::TestCongMatChotTheoBuoc` — **đã diễn tập ĐỎ**: bỏ snapshot (publish
  `StampedResult` không kèm `bam_mat`/`gan_day`) ⇒ 2 test đỏ (`KeyError: 'buoc'`); bỏ nhánh "không chấm ⇒
  `{}`" ⇒ 1 test đỏ. Khôi phục ⇒ xanh.
- `bam_mat()` / `do_gan_day()` trên worker **vẫn còn** (dùng cho HUD/kiểm tra khác) nhưng docstring nay
  ghi rõ: đó là trạng thái **mới nhất**, không phải của kết quả đang hiển thị.

**Đã đo được (review độc lập vòng 4)**: 3/13 dòng của một phiên khoẻ lệch ở **9 cột re-ID**
(`state/reid_score/reacquired/ncc/vetoed/track_cos/verify_cos/cos_truoc_cong/cand_n`) — nay cũng chốt
vào `StampedResult.reid`, cùng khoá với `bam_mat`/`gan_day`.

**Còn hở:** chưa có phiên THẬT nào đếm `buoc_seq_lech ≠ 0` (chưa chạy `./run demoip` bằng tay sau khi
sửa) ⇒ con số "~1 % dòng lệch" vẫn là **ước lượng từ code**, không phải số đo. Muốn có số: chạy một
phiên `--smooth` rồi đọc `buoc_seq_lech` trong artifact của `scripts/do_hieu_qua_cong_mat.py`.
