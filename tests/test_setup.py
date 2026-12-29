import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "setup.ps1"
SHELLS = [shell for shell in ("powershell", "pwsh") if shutil.which(shell)]
MARKER = "# BoringStuff: activate shortcut"


@pytest.fixture(params=SHELLS)
def run_setup(request, tmp_path):
    """Run the real script with a disposable home, profile and stand-in for uv."""
    repo = tmp_path / "Peter's $clone"
    repo.mkdir()
    shutil.copy(SCRIPT, repo)
    (repo / "BoringStuff.yml").write_text("defaults: true\n", encoding="ascii")
    command = """
        Set-Variable HOME $env:TEST_HOME -Force -ErrorAction Stop
        $PROFILE = Join-Path $HOME 'profile.ps1'
        function uv {
            if ($args -join ' ' -ne 'sync') { throw 'Expected uv sync' }
            Set-Content -LiteralPath "$HOME/uv.log" -Value $PWD.Path -Encoding utf8
            $global:LASTEXITCODE = [int]$env:UV_RESULT
        }
        & "$env:TEST_REPO/setup.ps1"
        if ($PWD.Path -ne $HOME) { throw 'Changed the calling directory' }
        exit $LASTEXITCODE
    """

    def run(code=0):
        result = subprocess.run(
            [request.param, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
            env={**os.environ, "TEST_HOME": str(tmp_path), "TEST_REPO": str(repo), "UV_RESULT": str(code)},
            cwd=tmp_path,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
        )
        assert result.returncode == code, result.stdout + result.stderr
        return result.stdout

    return repo, run


def test_failed_sync_stops_before_setup(run_setup, tmp_path):
    _, run = run_setup
    assert "Setup complete!" not in run(code=17)
    assert not (tmp_path / ".boring-stuff").exists()
    assert not (tmp_path / "profile.ps1").exists()


def test_setup_from_another_directory(run_setup, tmp_path):
    repo, run = run_setup
    run()
    assert Path((tmp_path / "uv.log").read_text(encoding="utf-8-sig").strip()) == repo
    assert (tmp_path / ".boring-stuff" / "BoringStuff.yml").read_bytes() == (repo / "BoringStuff.yml").read_bytes()
    profile = (tmp_path / "profile.ps1").read_text(encoding="utf-8-sig")
    assert profile.count(MARKER) == 1
    path = str(repo / ".venv" / "Scripts" / "Activate.ps1").replace("'", "''")
    assert f"    & '{path}'" in profile


def test_refresh_old_shortcut_without_changing_surrounding_profile(run_setup, tmp_path):
    repo, run = run_setup
    profile = tmp_path / "profile.ps1"
    before = "# užívateľ\r\n"
    after = "\r\nfunction other { 'keep me' }\r\n"
    old = (
        f"{MARKER}\r\nfunction boring {{\r\n"
        "    param([Parameter(ValueFromRemainingArguments = $true)] $IgnoredArgs)\r\n"
        '    & "C:\\old\\.venv\\Scripts\\Activate.ps1"\r\n}'
    )
    profile.write_bytes((before + old + after).encode("utf-8-sig"))
    run()
    updated = profile.read_bytes()
    assert updated.startswith(before.encode("utf-8-sig"))
    assert updated.endswith(after.encode())
    text = updated.decode("utf-8-sig")
    assert text.count(MARKER) == 1
    assert "C:\\old" not in text
    path = str(repo / ".venv" / "Scripts" / "Activate.ps1").replace("'", "''")
    assert f"    & '{path}'" in text
    run()
    assert profile.read_bytes() == updated


def test_customized_shortcut_is_left_alone(run_setup, tmp_path):
    _, run = run_setup
    profile = tmp_path / "profile.ps1"
    custom = f"{MARKER}\nfunction boring {{ 'my version' }}\n".encode()
    profile.write_bytes(custom)
    run()
    assert profile.read_bytes() == custom
