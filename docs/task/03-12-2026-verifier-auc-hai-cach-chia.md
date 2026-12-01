# Ngày 03-12-2026 — Verifier: hai "cách chia" thật ra là CÙNG một partition

## 🎯 Mục tiêu

Chốt ticket `.scratch/verifier/ticket-auc-trung-khit-hai-cach-chia.md` (tạo cùng ngày): vì sao
`data/verifier_baseline_metrics.json` và `data/verifier_chiaphien_metrics.json` — hai `lenh` trỏ **hai dataset
khác nhau**, chạy cách nhau **5 h** — lại cho `val_auc` trùng khít `[0,789, 0,6987, 0,7912]`. Trước khi đăng ký
con số này vào `docs/so-lieu-bao-cao.md` thì phải biết nó nghĩa là gì.

## 📥 Input

- 6 artifact đã commit: `data/verifier{_metrics, _baseline_metrics, _phien_metrics, _chiaphien_metrics,
  _loao_ngay_metrics, _loao_phien_metrics}.json`
- `scripts/build_verifier_dataset.py:152-171` — `nhom_cua()` + `tach()` (hàm **thuần theo tên nhóm**)
- `data/verifier/manifest.jsonl` (3 230 dòng; `mtime` 26-11 **18:38**)
- `scripts/so_lieu_bao_cao.py` — `REGISTRY` (34 dòng) + `docs/so-lieu-bao-cao.md`

## 🔨 Công việc đã thực hiện

1. **Kiểm đĩa trước khi kiểm logic**: `data/verifier_phien/` (dataset mà `lenh` của artifact `chiaphien` trỏ
   vào) **không còn tồn tại**; `data/verifier/manifest.jsonl` có `mtime` **18:38** — 11 phút trước lượt build
   `chiaphien` (18:49) và **không artifact nào** ghi lại lần build 18:38 đó.
2. Repository: đọc đúng `nhom_cua()`/`tach()` thay vì suy diễn.
   - `nhom_cua(p, "ngay")` → tiền tố ngày trong tên phiên (`demoip_1124-141352` → `1124`).
   - `nhom_cua(p, "phien")` → tên phiên.
   - `tach(nhom, 0.25)` → `sha256(nhom)[:8]/0xFFFFFFFF < 0,25` ⇒ `val`. Tất định, **không** phụ thuộc dữ liệu.
3. Tính lại **cả hai** partition bằng chính hai hàm đó trên 31 phiên trong manifest (không giải mã video):
   - theo **PHIÊN**: val = 6 phiên (`demoip_1124-141352`, `demoip_1124-193026`, `fast_1029-210004`,
     `fast_1029-212632`, `fast_1101-153223`, `fast_1101-154036`) → **631 mẫu / 57 âm / 574 dương**;
   - theo **NGÀY**: val = 2 ngày (`1101`, `1121`) = 4 phiên → **124 mẫu / 0 âm / 124 dương**.
4. So với `so_mau` của hai artifact (`{train 2599, val 631, val_am 57, val_duong 574, val_phien 6}`) ⇒ **trùng
   khít ở cả 4 khoá** với partition-theo-**phiên**.
5. Đọc `git log` của `build_verifier_dataset.py`: `--chia-theo` (mặc định `ngay`) được thêm ở `1301a29`, còn
   `verifier_baseline` chạy ở `fe68b0a` — **trước** tính năng đó ⇒ mặc định cũ là chia theo **phiên**.
6. Đăng ký 3 dòng `REGISTRY` (số + cột CẤM-trích) và sinh lại `docs/so-lieu-bao-cao.md` (34 → 37 dòng).

## 📤 Output / Kết quả

**Kết luận: không phải bug, không phải artifact bị chép tay — hai file là CÙNG một partition, đo hai lần.**
`verifier_baseline` (14:03, `fe68b0a`) chạy khi mặc định chia theo **phiên**; `verifier_chiaphien` (18:52,
`1301a29`) truyền cờ tường minh `--chia-theo phien` cho **đúng cái mặc định cũ** ⇒ cùng dữ liệu, cùng
partition, cùng `val_auc` tới 4 chữ số.

**Phần nào là MỚI (và phần nào không):** ba con số dưới đây **đã có từ log 26-11**
(`docs/task/26-11-2026-verifier-dataset-va-baseline.md`, bảng "cách chia / AUC / nghĩa", kể cả câu "chỉ
**3/9 ngày** có mẫu âm ⇒ chia ngẫu nhiên theo ngày cho val **0 âm**, AUC = NaN"). Lượt 03-12 này **không**
phát minh lại số; nó thêm hai thứ: (a) **giải thích** vì sao `baseline` và `chiaphien` trùng khít (mặc định
đổi sau `1301a29`), (b) **đăng ký** số vào `REGISTRY` với cột CẤM-trích — trước đó chúng chỉ nằm trong log.

| cách chia | val | chấm được AUC? |
|---|---|---|
| theo **PHIÊN** (`ti_le_val 0,25`) | 631 mẫu / 57 âm / 574 dương / 6 phiên | **0,7596 ± 0,0528** (3 seed 0,6987–0,7912) |
| theo **NGÀY** (`ti_le_val 0,25`) | **124 mẫu / 0 âm** / 2 ngày | **KHÔNG** — AUC vô nghĩa khi val không có mẫu âm |
| `--loao --nhom-theo ngay` | 3/9 ngày (`1123`, `1124`, `1125`) | **0,5846** (min 0,4198, max 0,7432; ngưỡng 0,5202) |
| `--loao --nhom-theo phien` | 10 phiên | **0,7391** (min 0,4198, max 0,8932) |

⇒ Số dùng cho báo cáo về "ngày/cảnh mới" là **0,5846**, và nó phải nói kèm: chỉ **3/9 ngày** chấm được
(6 ngày bị bỏ vì **0 mẫu âm**), 3 ngày đó **cùng một phòng** ⇒ vẫn là **cận trên**; và nó chỉ nhích **~6 điểm**
trên ngưỡng đặc trưng sẵn có (0,5202). Số `0,7596` là **cận trên có lẫn cảnh** (6/6 phiên val có phiên cùng
ngày ở train) — không phải "hệ bám đúng 76 %".

File thay đổi:

- `scripts/so_lieu_bao_cao.py` — thêm 3 dòng `REGISTRY` (verifier: val/theo phiên, LOAO ngày, LOAO phiên).
- `docs/so-lieu-bao-cao.md` — sinh lại (37 dòng).
- `AGENTS.md` — 1 bullet §6 về "AUC verifier phải đọc kèm CÁCH CHIA".
- `.scratch/verifier/ticket-auc-trung-khit-hai-cach-chia.md` — mục "GIẢI QUYẾT" + bằng chứng.

## 🐞 Vấn đề gặp phải & cách xử lý

- **`data/verifier_phien/manifest.jsonl` không còn** ⇒ không so trực tiếp hai manifest được (bước 1 của ticket
  bất khả thi). Xử lý: so **hai partition tính lại từ tên nhóm** thay vì so hai file — mạnh hơn, vì `tach()`
  là hàm thuần theo tên nên kết quả không phụ thuộc việc dataset còn trên đĩa hay không.
- **Cảnh báo "chưa đo" vs "không định nghĩa được"**: val theo ngày có **0 mẫu âm** ⇒ AUC **không định nghĩa
  được**, khác hẳn "chưa chạy". Đã ghi đúng vào cột CẤM-trích, không để người đọc suy thành "chưa ai chấm".
- **Lệch 1 chưa truy**: `verifier_loao_phien_metrics.json` ghi `so_lan_chay = 30` trong khi có **31** phiên
  (10 chấm được + 21 bị bỏ). Chưa truy nguyên — đã ghi ngay vào cột cảnh báo của dòng REGISTRY để không ai
  trích "30 phiên" như số đúng.
- Ticket ban đầu **đoán sai hướng** ("bug ở `tach()` hoặc artifact bị chép tay"). Bài học: đọc `git log` của
  file sinh dataset **trước** khi nghi ngờ logic chia — tính năng đổi mặc định sau đó giải thích được toàn bộ
  hiện tượng mà không cần chạy lại train.
- **Tôi mở ticket mà chưa đọc log gốc của bộ verifier**: `docs/task/26-11-2026-verifier-dataset-va-baseline.md`
  đã ghi rõ "chỉ 3/9 ngày có mẫu âm ⇒ chia theo ngày cho val 0 âm, AUC = NaN" và đã có bảng 3 tầng số. Việc
  cần làm ngay từ đầu là **giải thích chỗ trùng** + **đăng ký số**, không phải điều tra lại dữ liệu. Quy tắc
  rút ra: khi một con số "đáng ngờ" nằm trong `data/`, tìm log ngày sinh artifact **trước** khi mở ticket.

## 📌 Việc cần làm tiếp (Next steps)

- [ ] Muốn một số "cảnh mới" **thật** thì phải có thêm ngày quay có **mẫu âm** (hiện chỉ 3/9 ngày đủ âm) —
      hoặc hạ `min_am_nhom` và báo rõ là đánh đổi.
- [ ] Truy lệch `so_lan_chay = 30` vs 31 phiên trong `train_verifier.py --loao`.
- [ ] Test khoá **độ phủ** `REGISTRY` ("artifact mới phải có dòng") — vẫn chưa có; repo đang **37 dòng** cho
      ~177 `data/*_metrics.json`.
- [ ] Nhãn "bám đúng/sai" của người dán vẫn là thứ duy nhất chấm được **hệ bám**; AUC verifier là của **bộ
      phân loại phụ**, đừng để hai thứ lẫn trong báo cáo.

## 📚 Tài liệu tham khảo

- `docs/so-lieu-bao-cao.md` — bảng số sinh tự động (cột "CẤM trích thành").
- `scripts/build_verifier_dataset.py:152-171` — `nhom_cua()` / `tach()`.
- `docs/task/26-11-2026-verifier-dataset-va-baseline.md` — log gốc của bộ verifier (bảng 3 tầng số + "3/9
  ngày có âm").
- `.scratch/verifier/ticket-auc-trung-khit-hai-cach-chia.md` — ticket + mục GIẢI QUYẾT.
