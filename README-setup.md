# FireEVA dependency setup

This folder contains a proposed dependency-management setup based on a static
inspection of all `.py` files in the uploaded FireEVA source archive.

## Files

- `requirements.txt`: direct runtime dependency.
- `requirements-build.txt`: runtime dependency plus PyInstaller.
- `requirements-dev.txt`: build dependencies plus pytest for future tests.
- `.github/workflows/python-app.yml`: GitHub Actions workflow for Windows and macOS builds.

## Source inspection result

The only third-party top-level import found in the inspected Python source files
is `PySide6`. The other imports are Python standard-library modules or internal
FireEVA modules. No pandas, NumPy, Matplotlib, or other third-party imports were
found in the inspected `.py` files.

## Apply

Copy the three requirements files to the repository root, and replace the
existing `.github/workflows/python-app.yml` with the supplied workflow.

The workflow uses:
- Windows: PyInstaller `--onefile`, producing `dist/FireEVA.exe`.
- macOS: PyInstaller `--onedir --windowed`, producing `dist/FireEVA.app`,
  then `ditto` packages it as `FireEVA-macOS.zip`.

GitHub Actions wraps uploaded artifacts for download. This is separate from the
ZIP uploaded as a GitHub Release asset.

## Important

The version ranges are conservative compatibility ranges, not a fully tested
lockfile. After a successful clean build and runtime test on both operating
systems, consider recording exact tested versions (or adopting a lockfile).

The current source archive contains `__pycache__` / `.pyc` files. These should
not be committed; `.gitignore` already excludes them. Remove any tracked cache
files from the repository.

No automated test suite was present in the inspected archive. The workflow's
import-check step is a smoke test, not a full functional GUI test.
