"""Kiểm lệnh webcam bằng relay và Python giả, không mở camera."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("bash"), reason="Cần bash để chạy ./run")
@pytest.mark.parametrize("shortcut", [True, False])
def test_bam_and_demoip(tmp_path, shortcut):
    root = Path(__file__).resolve().parents[1]
    shutil.copy(root / "run", tmp_path)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/cam_relay.sh").write_text('echo http://localhost/snapshot.jpg\n')
    stub = tmp_path / "python-stub"
    stub.write_text("""#!/bin/bash
if [ "$1" = - ]; then echo ok; else printf 'ARG=%s\\n' "$@"; fi
""")
    stub.chmod(0o755)
    command = ["bam"] if shortcut else ["demoip", "ghi", "--motion-box"]
    result = subprocess.run(
        ["bash", "run", *command], cwd=tmp_path, check=True, capture_output=True, text=True,
        env=dict(os.environ, CONDA_DEFAULT_ENV="samurai", PYTHON="./python-stub"),
    )
    args = [line[4:] for line in result.stdout.splitlines() if line.startswith("ARG=")]
    assert args[0] == "tools/run_live.py"
    assert args.count("--motion-box") == 1
    assert "--display" in args and "--smooth" in args
    assert "--box-trace" not in args and "ghi" not in args
    if shortcut:
        from src.config import load_config

        assert "--config" not in args
        defaults = load_config(None)
        assert not any(defaults[key] for key in ("record_enabled", "metrics_csv", "metrics_summary", "box_trace"))
    for option in ("--record", "--metrics-csv", "--metrics-summary"):
        if shortcut:
            assert option not in args
        else:
            assert args[args.index(option) + 1].startswith("data/demoip_")
