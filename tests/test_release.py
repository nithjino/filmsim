"""The release script stops at a version that is already released."""

import subprocess
import sys

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "tools"))
import package  # noqa: E402
import release_windows  # noqa: E402


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args, cwd=tmp_path / "here"):
        who = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false")
        return subprocess.run(["git", *who, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    (tmp_path / "here").mkdir()
    git("init", "-q", "--bare", str(tmp_path / "hub"))
    git("init", "-q")
    git("remote", "add", "origin", str(tmp_path / "hub"))
    (tmp_path / "here/pyproject.toml").write_text('[project]\nversion = "0.3.0"\n', encoding="utf-8")
    git("add", ".")
    git("commit", "-q", "-m", "first")
    monkeypatch.setattr(release_windows, "REPO", tmp_path / "here")
    return git


def test_released(repo, capsys):
    first = repo("rev-parse", "HEAD")
    assert release_windows.released("0.3.0") is None
    repo("tag", "0.3.0")
    assert release_windows.released("0.3.0") == first
    assert release_windows.released("0.3") is None and release_windows.released("0.3.0.1") is None
    # a tag with a message, and only on GitHub
    repo("tag", "-a", "v0.4.0", "-m", "text")
    repo("push", "-q", "origin", "v0.4.0")
    repo("tag", "-d", "v0.4.0")
    assert release_windows.released("0.4.0") == first
    assert "can't be reached" not in capsys.readouterr().out
    repo("remote", "set-url", "origin", "nowhere")
    assert release_windows.released("0.3.0") == first and "can't be reached" in capsys.readouterr().out


@pytest.mark.skipif(sys.platform != "win32", reason="makes a Windows package")
def test_stops_at_a_released_version(repo, monkeypatch, capsys):
    made = []
    monkeypatch.setattr(sys, "argv", ["release_windows.py", "--skip-tests"])
    monkeypatch.setattr(release_windows.package, "main", lambda *a: made.append(a) or 0)
    repo("tag", "0.3.0")
    assert release_windows.main() == 0 and len(made) == 1  # the tagged commit itself
    repo("commit", "-q", "--allow-empty", "-m", "second")
    assert release_windows.main() == 1 and len(made) == 1
    assert "Version 0.3.0 is already released" in capsys.readouterr().err


def test_libraries_of_the_system_bring_their_licence(tmp_path, capsys):
    """As PyInstaller lists them: from pip, which has its own, and from Homebrew with and without a text."""
    files = [tmp_path / f for f in ("venv/lib/a.so", "Cellar/zstd/1.5/lib/libzstd.dylib", "Cellar/sqlite/3.5/lib/libsqlite3.dylib", "Cellar/odd/1/lib/libodd.dylib")]
    for f in files:
        f.parent.mkdir(parents=True)
        f.write_text("")
    (tmp_path / "Cellar/zstd/1.5/LICENSE").write_text("BSD")
    (tmp_path / "toc").write_text(repr(([(f.name, str(f), "BINARY") for f in files] + [("b.txt", "nowhere", "DATA")],)))
    lines = package.add_system_licences(tmp_path / "toc", [tmp_path / "venv"], tmp_path / "out")
    assert [x.split(":")[0] for x in lines] == ["sqlite", "zstd", "Without a licence text, add it before you pass the package on"]
    assert (tmp_path / "out/zstd/LICENSE").read_text() == "BSD" and "libodd.dylib" in capsys.readouterr().err
