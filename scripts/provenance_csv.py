"""Lọc danh sách CSV về **file đã commit** — để `lenh` trong artifact TÁI LẬP ĐƯỢC.

Vì sao có (review độc lập 28-11, P1): artifact ghi `--glob data/demoip_*_metrics.csv` nhưng chỉ dùng
**48/68** file (20 file của phiên CHƯA commit) ⇒ chạy lại đúng lệnh đó trên máy đang làm ra pool khác
(**51 phiên / 13 196 frame**, cho `4,33 %/2,24 %`) mà vẫn mang `khop_cau_hinh_ship: true` và **không**
cảnh báo gì. Đây là bản sao của bài học "số đo không được phụ thuộc file KHÔNG commit" (AGENTS §6, ca CI
24-11: 2 test xanh ở máy dev, đỏ ở CI vì `data/binh2.mp4` bị gitignore).

Nguyên tắc: **không im lặng bỏ phiên**. Hàm trả về cả số file bị loại + lý do, và caller phải in/ghi
vào payload; `git` hỏng thì trả `loi` (KHÔNG coi "không lọc được" là "đã lọc").
"""
import subprocess


def _git_ls_files(repo_root):
    """Tập đường dẫn (posix, tương đối repo) mà git đang theo dõi; `None` = không đọc được git."""
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=str(repo_root), capture_output=True,
                             check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return {x for x in out.decode("utf-8", "replace").split("\0") if x}


def _git_dang_sua(repo_root):
    """Tập đường dẫn **đã commit nhưng bị SỬA/XOÁ** trong working tree (`None` = không đọc được git).

    Vì sao cần (ticket #57): `_git_ls_files` chỉ hỏi "file có trong index", nên một CSV đã commit mà bị
    sửa tay (thêm dòng, đổi cột `mask_area`) vẫn được giữ ⇒ `lenh` trong artifact mô tả một pool **không
    tồn tại trên clone sạch**, mà `git_dirty_code` lại bỏ qua `data/` nên không có tín hiệu nào.
    Bỏ `??` (chưa commit) vì nhánh đó đã bị `ls-files` loại rồi — đếm hai lần là báo sai loại file.
    """
    try:
        out = subprocess.run(["git", "status", "--porcelain", "-z", "--", "data"],
                             cwd=str(repo_root), capture_output=True, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    sua = set()
    for muc in out.decode("utf-8", "replace").split("\0"):
        # Porcelain v1: "XY <path>"; X = index, Y = worktree. File MỚI (`??`) không tính.
        if len(muc) < 4:
            continue
        x, y, ten = muc[0], muc[1], muc[3:]
        if x == "?" and y == "?":
            continue
        if "M" in (x, y) or "D" in (x, y) or "R" in (x, y):
            sua.add(ten)
    return sua


def loc_da_commit_chi_tiet(paths, repo_root, bat=True):
    """Như `loc_da_commit` nhưng KHAI đủ chi tiết để payload ghi được.

    Trả `{"giu", "bo", "sua", "nguon_loc"}`; `bo` gồm cả file CHƯA commit và file ĐANG BỊ SỬA (hai lý do
    khác nhau nên `sua` tách riêng — caller phải in tên file bị sửa, đúng nguyên tắc "không im lặng bỏ").
    """
    paths = list(paths)
    if not bat:
        return {"giu": paths, "bo": [], "sua": [], "nguon_loc": "tat"}
    theo_doi = _git_ls_files(repo_root)
    if theo_doi is None:
        return {"giu": paths, "bo": [], "sua": [], "nguon_loc": "git-loi"}
    sua_all = _git_dang_sua(repo_root)
    if sua_all is None:
        return {"giu": paths, "bo": [], "sua": [], "nguon_loc": "git-loi"}
    giu, bo, sua = [], [], []
    for p in paths:
        try:
            ten = p.relative_to(repo_root).as_posix()
        except ValueError:
            ten = None
        if ten in theo_doi and ten not in sua_all:
            giu.append(p)
        else:
            bo.append(p)
            if ten in sua_all:
                sua.append(p)
    # Nhãn phải nói CẢ HAI phép lọc: chỉ ghi "git-ls-files" thì người đọc tưởng file bị sửa vẫn được dùng.
    nguon_loc = "git-ls-files" if not sua else "git-ls-files+dang-sua"
    return {"giu": giu, "bo": bo, "sua": sua, "nguon_loc": nguon_loc}


def loc_da_commit(paths, repo_root, bat=True):
    """Chia `paths` thành `(giu, bo, ghi_chu)` — bản 3-phần tử cho caller cũ.

    `bat=False` ⇒ giữ nguyên mọi file và `ghi_chu = "tat"` (đo trên phiên vừa quay, chưa commit — hợp lệ,
    nhưng artifact KHÔNG tái lập được từ clone, nên phải khai).
    `git` hỏng ⇒ giữ nguyên + `ghi_chu = "git-loi"` (không được im lặng).
    File đã commit mà ĐANG BỊ SỬA cũng bị loại (ticket #57) — xem `loc_da_commit_chi_tiet`.
    """
    d = loc_da_commit_chi_tiet(paths, repo_root, bat=bat)
    return d["giu"], d["bo"], d["nguon_loc"]
