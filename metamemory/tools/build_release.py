"""在独立临时目录构建 wheel，源码树不产生 build/egg-info 或运行数据。"""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--work-dir", help="本地文件系统构建目录；默认系统临时目录")
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1]
    output = Path(args.out_dir).expanduser().resolve()
    if output == source or output.is_relative_to(source):
        raise ValueError("发行产物必须存放于源码目录之外")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="metamemory-build-", dir=args.work_dir) as directory:
        staging = Path(directory) / "source"
        staging.mkdir()
        shutil.copy2(source / "pyproject.toml", staging)
        for name in ("src", "schemas", "flows", "contracts", "migrations"):
            shutil.copytree(
                source / name, staging / name, ignore=shutil.ignore_patterns("__pycache__", "*.egg-info", "*.pyc")
            )
        subprocess.run([sys.executable, "-m", "build", "--wheel", "--outdir", str(output), str(staging)], check=True)


if __name__ == "__main__":
    main()
