# 57: `loc_da_commit` lọc theo INDEX, chưa lọc file ĐANG SỬA — nửa còn lại của P1

**What to build:** `scripts/provenance_csv.py::loc_da_commit` chỉ hỏi "file này có trong `git ls-files`",
nên một CSV **đã commit nhưng bị sửa trong working tree** vẫn được giữ ⇒ `lenh` trong artifact vẫn
**không** tái lập được từ clone sạch, mà `git_dirty_code` lại bỏ qua `data/` (`-- . ':!data'`) nên không
có tín hiệu nào. Đây là nửa còn lại của đúng P1 mà review 28-11 vòng 2 ném ra (review vòng 2 ghi: "ĐÓNG"
cho P1-1 vì trên máy hiện tại không có file data nào `M`, nhưng rủi ro là thật).

**Vì sao đáng làm:** số đo của cổng nghi được trích vào báo cáo; một lần sửa tay CSV (thêm dòng, sửa
cột `mask_area`) là artifact mô tả pool không tồn tại. Cùng lớp với bài học "test không được phụ thuộc
file KHÔNG commit" (AGENTS §6, ca CI 24-11).

**Cách làm (đề xuất):**

1. Thêm `_git_dang_sua(repo_root)` chạy `git status --porcelain -z -- data`; trả tập đường dẫn có cột
   trạng thái worktree ∈ {`M`, `D`} (bỏ `??` — file chưa commit đã bị lọc bởi `git ls-files`).
2. `loc_da_commit` trả thêm danh sách `sua` (hoặc mở rộng `ghi_chu` thành dict) — **không** im lặng bỏ:
   caller ghi `so_csv_sua` + `ten_csv_sua` vào payload, in cảnh báo.
3. Test: `tmp_path` + monkeypatch `_git_ls_files` trả `{"a.csv"}` và `_git_dang_sua` trả `{"a.csv"}` ⇒
   `a` phải vào `bo`/`sua`, payload khai `so_csv_sua == 1`.
4. Kiểm chứng bằng lần chạy thật: `touch -d` + sửa 1 CSV đã commit rồi sinh artifact ⇒ phải bị loại.

**Nghiệm thu:** (a) 2 test mới xanh, 1 test đỏ khi bỏ `_git_dang_sua`; (b) artifact sinh lại có
`so_csv_sua: 0` trên cây sạch; (c) `--chi-csv-da-commit` + file bị sửa ⇒ in tên file + `return 1` nếu
pool rỗng.

**Nguồn:** review độc lập vòng 2 ngày 28-11 (prompt `review_prompt_2811_v2.md`), mục "Lỗi MỚI" dòng 1.
