"""Định nghĩa DUY NHẤT của "cây mã bẩn" cho provenance artifact (AGENTS §6).

`git_dirty` = có file nào khác commit; `git_dirty_code` = bẩn **bỏ qua vùng không phải code**:

- `data/` — chính artifact/video đang được ghi ra trong lúc đo, nên lần đo nào cũng "bẩn";
- `.scratch/` — vùng nháp (ticket/plan/script đo tạm, AGENTS §8).

Trước 29-11 mỗi script tự lọc bằng `startswith("data/")` ⇒ chỉ cần một ticket trong `.scratch/` là
artifact ra `git_dirty_code = true`, tức số đo bị dán nhãn "không tái lập được" một cách sai (ticket
`.scratch/provenance-scratch/ticket-4-cho-con-sot.md`).

Vì sao chỉ là hàm THUẦN trên chuỗi `git status --porcelain`: mỗi đường gọi git theo cách riêng (cwd,
timeout, bắt `KeyboardInterrupt` khi Ctrl+C), chỉ phần **phân loại** là phải giống nhau — và đó cũng
là phần test được mà không cần làm bẩn repo thật.
"""

from __future__ import annotations

#: Vùng KHÔNG phải code — đổi ở đây là đổi cho mọi artifact.
BO_QUA: tuple[str, ...] = ("data/", ".scratch/")


def cac_duong(dong: str) -> list[str]:
    """Các path trong MỘT dòng porcelain (đã bỏ khoảng trắng và quote của git).

    Hai dạng khó đã gặp thật: rename `R  old -> new` (phải xét CẢ HAI path — `data/a -> src/b` lẫn
    `src/b -> data/a` đều là code bẩn) và path có khoảng trắng bị git bọc quote (`?? "data/a b.json"`).

    Dạng thứ BA (đo 03-12): người gọi `.strip()` cả khối `git status --porcelain` — thao tác đó chỉ ăn
    ký tự ĐẦU của **dòng đầu**, biến `" M data/x"` thành `"M data/x"`; bản cũ cắt cứng `dong[3:]` nên
    đọc ra `"ata/x"` ⇒ mất tiền tố `data/` ⇒ **báo "code bẩn" OAN** (đã xảy ra thật: hai artifact
    verifier ghi `git_dirty_code = true` trên một cây chỉ bẩn ở `data/` + `.scratch/`). Vì thế nay đọc
    theo `XY` (2 ký tự) rồi bỏ ĐÚNG MỘT dấu cách — đúng cho cả dòng còn và mất ký tự đầu.
    """
    if len(dong) < 4:
        return []
    phan = dong[2:]
    if phan.startswith(" "):
        phan = phan[1:]
    return [p.strip().strip('"') for p in phan.split(" -> ")]


def la_code_ban(porcelain: str) -> bool:
    """True nếu có ÍT NHẤT một đường không thuộc `BO_QUA` đang bẩn so với commit."""
    for dong in porcelain.splitlines():
        for duong in cac_duong(dong):
            if duong and not duong.startswith(BO_QUA):
                return True
    return False


def mo_ta_bo_qua() -> list[str]:
    """Tên các vùng đã bỏ qua, để payload tự khai `git_dirty_bo_qua` (người đọc artifact biết)."""
    return [x.rstrip("/") for x in BO_QUA]
