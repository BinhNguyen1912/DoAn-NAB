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


def loc_da_commit(paths, repo_root, bat=True):
    """Chia `paths` thành `(giu, bo, ghi_chu)`.

    `bat=False` ⇒ giữ nguyên mọi file và `ghi_chu = "tat"` (đo trên phiên vừa quay, chưa commit — hợp lệ,
    nhưng artifact KHÔNG tái lập được từ clone, nên phải khai).
    `git` hỏng ⇒ giữ nguyên + `ghi_chu = "git-loi"` (không được im lặng).
    """
    paths = list(paths)
    if not bat:
        return paths, [], "tat"
    theo_doi = _git_ls_files(repo_root)
    if theo_doi is None:
        return paths, [], "git-loi"
    giu, bo = [], []
    for p in paths:
        try:
            ten = p.relative_to(repo_root).as_posix()
        except ValueError:
            ten = None
        (giu if ten in theo_doi else bo).append(p)
    return giu, bo, "git-ls-files"
