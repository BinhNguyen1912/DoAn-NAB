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
