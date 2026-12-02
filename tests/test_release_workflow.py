"""The step that attaches the ISO to a GitHub release, run against a fake ``gh``."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parent.parent / ".github/workflows/build-iso.yml"
FAKE_GH = """#!/bin/sh
printf '%s\\n' "$@" > "$OUT_DIR/gh-args"
cp "$7" "$OUT_DIR/gh-notes" 2>/dev/null
for argument in "$@"; do
  [ "$argument" = ../notes.md ] && continue
  [ -f "$argument" ] && printf '%s\\n' "$argument" >> "$OUT_DIR/gh-files"
done
exit 0
"""


def release_step() -> dict:
    steps = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["iso"]["steps"]
    return next(step for step in steps if "Release" in step.get("name", ""))


def run_step(tmp_path: Path, iso_size: int, **environment: str) -> subprocess.CompletedProcess[str]:
    out = tmp_path / "out"
    out.mkdir()
    (out / "senos-0.3.1-x86_64.iso").write_bytes(b"x" * iso_size)
    (out / "senos-0.3.1-x86_64.iso.sha256").write_text("hash  senos-0.3.1-x86_64.iso\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(0o755)
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "OUT_DIR": str(tmp_path),
        "TAG": "v0.3.1",
        "GITHUB_REPOSITORY": "someone/SenOS",
        **environment,
    }
    return subprocess.run(
        ["bash", "-e", "-c", release_step()["run"]],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_only_tags_publish_a_release() -> None:
    step = release_step()
    assert step["if"] == "startsWith(github.ref, 'refs/tags/v')"
    job = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["iso"]
    assert job["permissions"] == {"contents": "write"}


def test_small_iso_is_attached_as_it_is(tmp_path: Path) -> None:
    result = run_step(tmp_path, 1000)
    assert result.returncode == 0, result.stderr
    arguments = (tmp_path / "gh-args").read_text().splitlines()
    assert arguments[:2] == ["release", "create"] and "v0.3.1" in arguments
    assert "--prerelease" in arguments and "SenOS 0.3.1" in arguments
    assert "someone/SenOS" in arguments
    assert (tmp_path / "gh-files").read_text().splitlines() == [
        "senos-0.3.1-x86_64.iso",
        "senos-0.3.1-x86_64.iso.sha256",
    ]
    notes = (tmp_path / "notes.md").read_text()
    assert "chưa được tác giả" in notes and "sha256sum -c senos-0.3.1-x86_64.iso.sha256" in notes
    assert "chia nhỏ" not in notes


def test_large_iso_is_split_and_the_notes_explain_how_to_join(tmp_path: Path) -> None:
    result = run_step(tmp_path, 2500, ASSET_LIMIT="2000", ASSET_PART="1000")
    assert result.returncode == 0, result.stderr
    files = (tmp_path / "gh-files").read_text().splitlines()
    assert files == [
        "senos-0.3.1-x86_64.iso.part00",
        "senos-0.3.1-x86_64.iso.part01",
        "senos-0.3.1-x86_64.iso.part02",
        "senos-0.3.1-x86_64.iso.sha256",
    ]
    joined = b"".join((tmp_path / "out" / name).read_bytes() for name in files[:3])
    assert joined == b"x" * 2500
    notes = (tmp_path / "notes.md").read_text()
    assert "cat senos-0.3.1-x86_64.iso.part* > senos-0.3.1-x86_64.iso" in notes


def test_a_failing_release_fails_the_job(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.iso").write_bytes(b"x")
    (out / "a.iso.sha256").write_text("h  a.iso\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text("#!/bin/sh\nexit 1\n")
    (bin_dir / "gh").chmod(0o755)
    env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "TAG": "v1", "GITHUB_REPOSITORY": "a/b"}
    result = subprocess.run(
        ["bash", "-e", "-c", release_step()["run"]],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1 and "No such file" not in result.stderr
    assert (tmp_path / "notes.md").is_file()  # it got as far as calling gh


@pytest.mark.parametrize("name", ["build-iso.yml", "ci.yml"])
def test_workflows_are_valid_yaml(name: str) -> None:
    assert yaml.safe_load((WORKFLOW.parent / name).read_text(encoding="utf-8"))["jobs"]
