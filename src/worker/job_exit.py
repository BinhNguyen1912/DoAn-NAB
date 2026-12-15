"""Chức năng: lưu mã thoát của job upload độc lập với vòng đời API.
Input: tệp trạng thái riêng của job và argv của pipeline.
Output: mã thoát ghi nguyên tử sau khi pipeline kết thúc.
Lưu ý: chỉ chạy cho upload và không diễn giải argv qua shell bổ sung.
"""

import subprocess
import sys
from pathlib import Path


if __name__ == "__main__":
    target = Path(sys.argv[1])
    result = subprocess.run(sys.argv[2:], check=False)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(str(result.returncode), encoding="ascii")
    tmp.replace(target)
    sys.exit(result.returncode)
