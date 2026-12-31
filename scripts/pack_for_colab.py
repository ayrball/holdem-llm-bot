"""Bundle the project files the Colab notebook needs into dist/holdem_colab.zip.

Upload the zip to Google Drive (default: MyDrive/holdem-llm-bot/holdem_colab.zip).
The notebook clones the pinned GTOpen revision separately. See NOTICE for licensing details.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE = [
    "engine/*.py",
    "oracle/*.py",
    "oracle/preflop/*.json",
    "scripts/colab_run.py",
    "tests/test_hand.py",
    "tests/test_engine_basics.py",
    "NOTICE",
    "licenses/GTOpen-Apache-2.0.txt",
    "docs/STATUS.md",
]


def main() -> None:
    out = ROOT / "dist" / "holdem_colab.zip"
    out.parent.mkdir(exist_ok=True)
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for pattern in INCLUDE:
            for f in sorted(ROOT.glob(pattern)):
                z.write(f, f.relative_to(ROOT).as_posix())
                n += 1
    print(f"wrote {out} ({n} files, {out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
