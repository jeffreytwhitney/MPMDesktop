import os
import shutil
import subprocess
from pathlib import Path

import pytest


POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")
pytestmark = pytest.mark.skipif(POWERSHELL is None, reason="PowerShell is required")
SCRIPT = Path(__file__).resolve().parent.parent / "build_executable.ps1"


def run_build(tmp_path: Path, exit_code: int) -> subprocess.CompletedProcess:
    shutil.copyfile(SCRIPT, tmp_path / SCRIPT.name)
    script = str(tmp_path / SCRIPT.name).replace("'", "''")
    command = f"""
        function python {{
            if (($args -join '|') -ne '-m|PyInstaller|--noconfirm|--distpath|output|MPMDesktop.spec') {{
                $global:LASTEXITCODE = 99
                return
            }}
            $global:LASTEXITCODE = [int]$env:FAKE_BUILD_EXIT_CODE
            if ($global:LASTEXITCODE -eq 0) {{
                New-Item -ItemType Directory -Force -Path output | Out-Null
                Set-Content -LiteralPath 'output\\MPMDesktop.exe' -Value 'built'
            }}
        }}
        & '{script}'
    """
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
        cwd=tmp_path,
        env={**os.environ, "FAKE_BUILD_EXIT_CODE": str(exit_code)},
        capture_output=True,
        text=True,
        check=False,
    )


def test_successful_build_copies_and_overwrites_env_without_removing_db_override(tmp_path):
    (tmp_path / ".env").write_text("setting=new\n", encoding="utf-8")
    output = tmp_path / "output"
    output.mkdir()
    (output / ".env").write_text("setting=old\n", encoding="utf-8")
    (output / "db.env").write_text("override=keep\n", encoding="utf-8")
    result = run_build(tmp_path, 0)
    assert result.returncode == 0, result.stderr
    assert (output / "MPMDesktop.exe").is_file()
    assert (output / ".env").read_text(encoding="utf-8") == "setting=new\n"
    assert (output / "db.env").read_text(encoding="utf-8") == "override=keep\n"


def test_failed_build_does_not_copy_env(tmp_path):
    (tmp_path / ".env").write_text("setting=new\n", encoding="utf-8")
    output = tmp_path / "output"
    output.mkdir()
    (output / ".env").write_text("setting=old\n", encoding="utf-8")
    result = run_build(tmp_path, 23)
    assert result.returncode != 0
    assert (output / ".env").read_text(encoding="utf-8") == "setting=old\n"


def test_missing_project_env_fails_before_build(tmp_path):
    result = run_build(tmp_path, 0)
    assert result.returncode != 0
    assert not (tmp_path / "output" / "MPMDesktop.exe").exists()
