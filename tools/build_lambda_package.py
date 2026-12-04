#!/usr/bin/env python3
"""Build the dev Lambda deployment package deterministically.

Contents: lambda_dev/handler.py (as handler.py), the core package,
and the pinned pydantic runtime dependencies for Lambda Python 3.12
(manylinux x86_64 wheels). The zip is written with sorted entries,
a fixed timestamp and fixed permissions so two builds from the same
sources produce byte-identical output.
"""
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXED_DATE = (2026, 1, 1, 0, 0, 0)
PINS = ["pydantic==2.14.4", "pydantic_core==2.50.5",
        "annotated-types==0.8.0", "typing-extensions==4.16.0",
        "typing-inspection==0.4.5"]


def stage(dest: Path):
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "--quiet",
         "--target", str(dest), "--platform", "manylinux2014_x86_64",
         "--python-version", "3.12", "--implementation", "cp",
         "--only-binary=:all:"] + PINS, check=True)
    (dest / "handler.py").write_bytes(
        (ROOT / "lambda_dev" / "handler.py").read_bytes())
    core_dest = dest / "core"
    core_dest.mkdir()
    for name in ("__init__.py", "encoding_repair.py",
                 "encoding_repair_v2.py"):
        (core_dest / name).write_bytes(
            (ROOT / "core" / name).read_bytes())


def build(out_path: Path):
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp) / "pkg"
        staging.mkdir()
        stage(staging)
        files = sorted(
            p for p in staging.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts)
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED,
                             compresslevel=9) as zf:
            for path in files:
                info = zipfile.ZipInfo(
                    str(path.relative_to(staging)), FIXED_DATE)
                info.external_attr = 0o644 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(info, path.read_bytes())
    return out_path


if __name__ == "__main__":
    out = build(Path(sys.argv[1]))
    import hashlib
    print(out, hashlib.sha256(out.read_bytes()).hexdigest())
