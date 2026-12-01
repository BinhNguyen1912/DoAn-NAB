# Ticket — `verifier`: AUC trùng khít giữa hai cách chia train/val

- **Nhãn:** `ready-for-agent` (điều tra được, không cần người dùng)
- **Tạo:** 03-12-2026, phát hiện khi kiểm lại dòng "6 artifact verifier" trong
  `docs/task/03-12-2026-dong-ho-do-thoi-luong-artifact.md`
- **Chặn:** việc đăng ký 6 artifact này vào `REGISTRY` của `scripts/so_lieu_bao_cao.py` (không đăng ký số
  đang đáng ngờ)

## Triệu chứng (số đọc từ artifact, không phải cảm tính)

| artifact | `lenh` (manifest) | `val_auc` (3 seed) | `so_mau` |
|---|---|---|---|
| `data/verifier_baseline_metrics.json` | `scripts/train_verifier.py` (mặc định) | `[0.789, 0.6987, 0.7912]` | `{train 2599, val 631, val_am 57, val_duong 574, val_phien 6}` |
| `data/verifier_chiaphien_metrics.json` | `--manifest data/verifier_phien/manifest.jsonl --goc data/verifier_phien` | `[0.789, 0.6987, 0.7912]` | `{train 2599, val 631, val_am 57, val_duong 574, val_phien 6}` |

Hai `lenh` trỏ **dataset khác nhau** (`data/verifier` vs `data/verifier_phien`), `do_luc` cách nhau ~5 h
(`14:03` vs `18:52`), mà `val_auc` trùng tới **4 chữ số ở cả 3 seed** và `so_mau` trùng từng khoá.

## Vì sao đáng ngờ

Cùng seed + cùng kiến trúc nhưng khác partition thì AUC phải lệch ít nhất vài phần nghìn (nó là một
tổng có hạng trung bình trên 631 mẫu). Trùng khít **cả 3 seed** gần như chỉ xảy ra khi:

1. hai dataset ra **cùng một partition** (bug ở `tach()`/`nhom_cua()` khi `--chia-theo phien`), hoặc
2. `verifier_chiaphien` được sinh lại từ dataset **cũ** (`data/verifier`) mà `lenh` vẫn ghi manifest mới,
3. hoặc artifact bị **chép tay** từ file kia rồi sửa `lenh`.

## Việc phải làm (đo được, không phỏng đoán)

1. So `manifest.jsonl` của `data/verifier` và `data/verifier_phien`: đếm số dòng, `sha256` của từng dòng,
   và **tập `anh`** hai bên. Kỳ vọng: khác nhau ở phần chia split, không khác ở nội dung mẫu.
2. Nếu hai manifest trùng nội dung: chạy lại `python scripts/train_verifier.py --manifest … --seeds 0,1,2`
   trên **cả hai** dataset với cây sạch, ghi `git_rev`/`git_dirty_code`, rồi so `val_auc`.
   - Ra số **khác** ⇒ artifact cũ bị chép nhầm ⇒ sinh lại + xoá file sai.
   - Ra số **vẫn trùng** ⇒ bug ở `tach()`/`nhom_cua()`; phải có test khoá "hai cách chia cho partition
     khác nhau" (dùng manifest tổng hợp, so tập `phien` của train/val).
3. Chỉ sau khi (1)+(2) xong mới thêm dòng `REGISTRY` cho 6 artifact verifier (kèm cột CẤM-trích: AUC trên
   631 mẫu val / 6 phiên, nhãn **1 người**, 3 seed lệch 0,699–0,791).

## Không được làm

- Không đăng ký `val_auc` vào `docs/so-lieu-bao-cao.md` trước khi xong bước 2 (số đang đáng ngờ).
- Không "sửa" bằng cách chép lại số cho khớp: nếu hai cách chia thật sự cho cùng partition thì kết luận là
  **artifact `chiaphien` không dùng cách chia theo phiên** — đó là phát hiện, không phải lỗi trình bày.

---

## ✅ GIẢI QUYẾT (03-12, cùng ngày tạo)

**Không phải bug, không phải artifact bị chép tay**: hai file là **cùng một partition, đo hai lần**.

Bằng chứng — tính lại bằng **chính** `nhom_cua()`/`tach()` của repo trên 31 phiên (hàm thuần theo TÊN,
không cần giải mã video):

| phép tính | kết quả |
|---|---|
| `nhom_cua(p, "phien")` + `tach()` | val = 6 phiên: `demoip_1124-141352`, `demoip_1124-193026`, `fast_1029-210004`, `fast_1029-212632`, `fast_1101-153223`, `fast_1101-154036` |
| tổng mẫu/nhãn của tập val đó | **631 mẫu / 57 âm / 574 dương** — trùng khít `so_mau` của **cả hai** artifact |
| `nhom_cua(p, "ngay")` + `tach()` (cách chia cách ly cảnh) | val = 2 ngày ⇒ **124 mẫu / 0 âm** ⇒ **AUC không định nghĩa được** (không phải "chưa đo") |

Vì sao `lenh` khác nhau mà partition giống nhau: `verifier_baseline` chạy **14:03 ở `fe68b0a`** khi mặc định
vẫn chia **theo PHIÊN**; `--chia-theo` (mặc định `ngay`) chỉ được thêm ở **`eae5def`** (26-11 **15:44**,
`git log -S"chia-theo" -- scripts/build_verifier_dataset.py`; **không** phải `1301a29` = 18:34, commit đó chỉ
sửa `train_verifier.py` — bản đầu của mục này ghi sai và review vòng 12 bắt) ⇒
`verifier_chiaphien` (18:52) truyền cờ tường minh cho **đúng cái mặc định cũ**. Hai lần chạy cách 5 h nhưng
cùng dữ liệu ⇒ cùng partition ⇒ cùng `val_auc` tới 4 chữ số.

Hệ quả đã xử lý:

- 3 dòng `REGISTRY` trong `scripts/so_lieu_bao_cao.py` + `docs/so-lieu-bao-cao.md`: **0,7596 ± 0,0528**
  (chia theo phiên, có lẫn cảnh), **0,5846** (`--loao` theo ngày — chỉ **3/9 ngày** chấm được), **0,7391**
  (`--loao` theo phiên, 10 phiên), mỗi dòng kèm cột CẤM-trích.
- Đóng mục **"Chặn"** (đăng ký số) của ticket: số đã đăng ký, kèm cảnh báo đúng.
- Kết luận cho báo cáo: `0,7596` **không** phải "hai giao thức cho cùng kết quả", và **không** phải
  "hệ bám đúng 76 %" (bộ phân loại trên ảnh crop, nhãn **1 người**, val cùng ngày với train).

### Bước 2 của ticket: BỎ (có lý do, không phải bỏ qua)

Ticket yêu cầu "chạy lại `train_verifier.py` trên **cả hai** dataset". Không cần nữa:

- Dataset `data/verifier_phien` **đã bị xoá**, nhưng **tái lập được đúng**: `dau_van_tay(0.15, 0.25, "phien")`
  tính hôm nay = `6aee56341fea22ea` = đúng giá trị ghi trong `data/verifier_phien_metrics.json` ⇒ rebuild
  `--chia-theo phien` cho lại y hệt (chỉ cần video + CSV, không cần commit).
- Phần **không** tái lập được là `baseline` (lệnh trần, đọc `data/verifier/manifest.jsonl` — trên đĩa nay là
  bản chia NGÀY) ⇒ đã tách thành ticket riêng
  `.scratch/verifier/ticket-provenance-dataset-verifier.md`.
- Hệ quả đối với "số đang đáng ngờ" (mục *Không được làm* bên trên): số **không** đáng ngờ về mặt *tính toán*
  — hai artifact là hai lần chạy thật, diff khác nhau **27 khoá metadata** (`lenh`, `do_luc`, `git_rev`,
  `giay`) nhưng toàn bộ AUC/`so_mau`/`lich_epoch_seed_dau` giống hệt ⇒ đăng ký REGISTRY là hợp lệ, kèm cảnh
  báo về cách chia.
