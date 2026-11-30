# Đường web có ĐƯỜNG THỨ HAI tắt cổng MẶT mà không đặt cờ `cong_mat_tat_do_o_chon`

- Nhãn: `needs-triage`
- Nguồn: review độc lập 30-11 vòng 12 (P2#2), khi đóng ticket
  `ticket-run-info-thieu-tat-do-o-chon.md`

## Triệu chứng

`CongMat.cho_phep_bam_mat = True` (⇒ cổng **ngừng chấm**) có **hai** nguồn trên đường web, nhưng chỉ một
nguồn khai ra `status.json`:

| nguồn | code | `cho_phep_bam_mat` | `stats.cong_mat_tat_do_o_chon` |
|---|---|---|---|
| người dùng kéo ô CHỌN **phủ khuôn mặt** | `CongMat.chon()` (gọi trong `LiveTrackingService`) | `True` | **`True`** |
| nút "Vẫn đúng, tiếp tục" (`confirm`) | nhánh `confirm` của `LiveTrackingService` | `True` | **không đặt** |

Hệ quả: phiên bấm `confirm` (rồi cổng thành tắt) cho `status.json`:
`cong_mat: true` + `cong_mat_hieu_luc: true` + `cong_mat_tat_do_o_chon: **false**` + `bam_mat_n: 0` ⇒
**đọc y "cổng bật, chưa gặp mặt"**, đúng bẫy "0/None ≠ đã đo" mà AGENTS §6 cấm. Và vì đường CLI (từ
`94f362d`) **có** khai cờ này cho nhánh `chon()`, hai artifact cùng tên khoá sẽ **khác giá trị** trong
tình huống tương đương ⇒ cấm đọc chúng là "cùng một phép đo".

## Vì sao chưa sửa ngay

Đây là **quyết định nghĩa**, không phải một dòng code: một cờ `cong_mat_tat_do_o_chon` hiện trả lời câu
"cổng bị tắt vì **ô CHỌN phủ mặt** không". Nhánh `confirm` tắt cổng vì **người dùng xác nhận đối tượng
đúng** — nhân quả khác. Hai lựa chọn, phải chọn trước khi sửa:

1. **Giữ một cờ**, đổi nghĩa thành "cổng đã bị tắt vì người dùng" ⇒ phải sửa cả web lẫn CLI, và mọi
   artifact cũ đọc theo nghĩa hẹp thành sai ⇒ cần đổi **tên** khoá (schema bump), nặng.
2. **Thêm cờ thứ hai** `cong_mat_tat_do_confirm` ⇒ rõ nghĩa, nhưng đi đủ **6 tầng** (AGENTS §6:
   `LiveTelemetry` → `LiveStatus` → `telemetry()` → `live.status()` → `LiveStatusResponse` →
   `routes._live_status`) + `run_info` + `web/src`.

Bản sửa 30-11 chỉ **ghi rõ hở này** trong docstring `InferenceWorker.tat_do_o_chon()` và comment
`InteractiveSummary.cong_mat_tat_do_o_chon` — không im lặng, không mở rộng phạm vi PR.

## Cách sửa đề nghị (khi có người quyết)

- Chọn (1) hoặc (2) ở trên rồi làm đúng 6 tầng + `run_info` như AGENTS §6 dặn.
- Test: mở phiên web → bấm `confirm` → `status.json` phải phân biệt được với ca "chưa gặp mặt"
  (đã có test confirm ở `tests/test_live_cong_mat.py`, thêm assert cho cờ mới).
- Kèm: `scripts/do_hieu_qua_cong_mat.py` đang đọc thẳng `cong.cho_phep_bam_mat` (`:284`) — sau khi sửa
  phải rà lại chỗ đó.
