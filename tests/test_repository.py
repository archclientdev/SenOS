"""Consistency of the project as a whole."""

from __future__ import annotations

import configparser
import json
import re
import shutil
import subprocess
import tomllib
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest
from assemble_profile import parse_package_list, parse_permissions

import senos

ROOT = Path(__file__).resolve().parents[1]
GENERATED = {"build", "out", ".git", "__pycache__", "screenshots"}


def project_files(*patterns: str) -> list[Path]:
    found = []
    for pattern in patterns or ("*",):
        for path in ROOT.rglob(pattern):
            parts = path.relative_to(ROOT).parts
            if GENERATED & set(parts) or any(p.endswith("_cache") for p in parts):
                continue
            if path.is_file() or path.is_symlink():
                found.append(path)
    return sorted(set(found))


def shebang(path: Path) -> str:
    with path.open("rb") as handle:
        first = handle.readline(200)
    return first.decode("utf-8", "replace").strip() if first.startswith(b"#!") else ""


def test_no_symlinks_windows_line_endings_or_huge_files() -> None:
    for path in project_files():
        assert not path.is_symlink(), path
        assert path.stat().st_size < 5 * 1024 * 1024, path
        if path.suffix != ".png":
            data = path.read_bytes()
            assert b"\r\n" not in data, path
            data.decode("utf-8")


def test_version_is_the_same_everywhere() -> None:
    version = (ROOT / "VERSION").read_text().strip()
    release = (ROOT / "rootfs/common/usr/share/senos/os-release").read_text()
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert senos.__version__ == version == project["project"]["version"]
    assert f"VERSION_ID={version}\n" in release
    assert f"## {version}" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_shell_scripts_parse() -> None:
    bash = [p for p in project_files() if re.match(r"#!\S*(bash|env bash)", shebang(p))]
    assert len(bash) >= 14
    for path in bash:
        subprocess.run(["bash", "-n", str(path)], check=True)
    for path in ROOT.glob("rootfs/*/etc/profile.d/*.sh"):
        subprocess.run(["sh", "-n", str(path)], check=True)


@pytest.mark.skipif(shutil.which("node") is None, reason="cần Node.js")
def test_javascript_parses() -> None:
    for path in project_files("*.js"):
        subprocess.run(["node", "--check", str(path)], check=True)


def test_every_program_is_marked_executable_in_the_image() -> None:
    permissions = parse_permissions((ROOT / "rootfs/permissions.list").read_text("utf-8"))
    modes = {item.path: item.mode for item in permissions}
    for layer in ("common", "live", "installed"):
        base = ROOT / "rootfs" / layer
        for path in base.rglob("*"):
            if path.is_file() and path.suffix != ".py" and shebang(path):
                assert modes.get(f"/{path.relative_to(base)}") == "755", path
    for item in modes:
        assert any((ROOT / "rootfs" / layer / item[1:]).exists() for layer in ("common", "live"))


def test_layers_do_not_overwrite_each_other() -> None:
    def relative(layer: str) -> set[str]:
        base = ROOT / "rootfs" / layer
        return {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()}

    assert not relative("common") & relative("live")


def test_no_file_is_placed_where_a_package_would_put_it() -> None:
    """Paths owned by Arch packages would make mkarchiso fail with a conflict."""
    owned = ("etc/os-release", "etc/issue", "etc/xdg/waybar", "etc/xdg/fuzzel", "etc/greetd")
    for layer in ("common", "live"):
        base = ROOT / "rootfs" / layer
        for path in base.rglob("*"):
            assert not path.relative_to(base).as_posix().startswith(owned), path


def test_data_files_parse() -> None:
    for path in project_files("*.json", "*.jsonc"):
        lines = path.read_text(encoding="utf-8").splitlines()
        json.loads("\n".join(line for line in lines if not line.lstrip().startswith("//")))
    for path in project_files("*.toml"):
        tomllib.loads(path.read_text(encoding="utf-8"))
    for path in project_files("*.svg", "*.xml"):
        ElementTree.parse(path)
    ini = project_files("*.desktop", "*.hook", "*.service", "fuzzel.ini", "settings.ini")
    ini += project_files("zram-generator.conf", "profile")
    for path in ini:
        if path.name == "profile" and "fcitx5" not in path.parts:
            continue
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        parser.optionxform = str  # type: ignore[assignment,method-assign]
        text = path.read_text(encoding="utf-8")
        if path.name in ("autologin.conf",):
            continue
        parser.read_string(text)
        assert parser.sections(), path


def test_yaml_parses() -> None:
    yaml = pytest.importorskip("yaml")
    files = project_files("*.yml")
    assert len(files) >= 3
    for path in files:
        yaml.safe_load(path.read_text(encoding="utf-8"))


def test_desktop_entries() -> None:
    for path in project_files("*.desktop"):
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str  # type: ignore[assignment,method-assign]
        parser.read_string(path.read_text(encoding="utf-8"))
        entry = parser["Desktop Entry"]
        assert entry["Type"] == "Application" and entry["Name"] and entry["Exec"]
        icons = ROOT / "rootfs/common/usr/share/icons/hicolor/scalable/apps"
        assert (icons / f"{entry['Icon']}.svg").is_file(), path


def test_default_applications_point_at_known_entries() -> None:
    text = (ROOT / "rootfs/common/etc/xdg/mimeapps.list").read_text(encoding="utf-8")
    from_packages = {"thunar.desktop", "chromium.desktop", "imv.desktop", "mpv.desktop"}
    applications = ROOT / "rootfs/common/usr/share/applications"
    for line in text.splitlines()[1:]:
        entry = line.split("=", 1)[1]
        assert entry in from_packages or (applications / entry).is_file(), line


def test_files_referenced_by_configuration_exist() -> None:
    pattern = re.compile(r"/usr/(?:share|lib)/senos/[A-Za-z0-9_./-]+")
    generated = ("/usr/lib/senos/senos", "/usr/share/senos/manifest.json",
                 "/usr/share/senos/installed", "/usr/share/senos/packages")  # fmt: skip
    for path in ROOT.glob("rootfs/**/*"):
        if not path.is_file() or path.suffix == ".png":
            continue
        for found in pattern.findall(path.read_text(encoding="utf-8")):
            target = found.rstrip("./")
            if target.startswith(generated) or target in ("/usr/lib/senos", "/usr/share/senos"):
                continue
            candidates = [ROOT / "rootfs" / layer / target[1:] for layer in ("common", "live")]
            assert any(c.exists() or c.with_suffix(".lua").exists() for c in candidates), (
                f"{path}: {target}"
            )


def test_logo_uses_declared_colours() -> None:
    logo = (ROOT / "rootfs/common/usr/share/senos/fastfetch/logo.txt").read_text("utf-8")
    config = (ROOT / "rootfs/common/etc/xdg/fastfetch/config.jsonc").read_text("utf-8")
    for slot in set(re.findall(r"\$(\d)", logo)):
        assert f'"{slot}": "38;2;' in config


def test_package_lists() -> None:
    for path in (ROOT / "packages").glob("*.list"):
        names = parse_package_list(path.read_text(encoding="utf-8"))
        assert names and len(names) == len(set(names)), path
        assert all(re.fullmatch(r"[a-z0-9][a-z0-9@._+-]*", name) for name in names), path


def test_documentation_links_resolve() -> None:
    documents = project_files("*.md")
    assert len(documents) >= 10
    for path in documents:
        for link in re.findall(r"\]\(([^)\s]+)\)", path.read_text(encoding="utf-8")):
            if link.startswith(("http://", "https://", "#", "mailto:")):
                continue
            assert (path.parent / link.split("#")[0]).exists(), f"{path}: {link}"


def test_github_presentation_is_consistent() -> None:
    script = (ROOT / "scripts" / "setup-github.sh").read_text(encoding="utf-8")
    block = re.search(r"topics=\(\n(.*?)\n\)", script, re.S)
    assert block, "script has no topics list"
    topics = block.group(1).split()
    # GitHub: at most 20 topics, each lowercase letters, digits and hyphens, up to 50 characters.
    assert 1 <= len(topics) <= 20 and len(set(topics)) == len(topics)
    assert all(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,49}", topic) for topic in topics), topics
    description = re.search(r'^description="(.*)"$', script, re.M)
    assert description and len(description.group(1)) <= 350
    guide = (ROOT / "docs" / "GITHUB.md").read_text(encoding="utf-8")
    assert description.group(1) in guide
    assert all(f"`{topic}`" in guide for topic in topics)
    # The banner has the size GitHub recommends for the social preview.
    banner = (ROOT / "assets" / "social-preview.png").read_bytes()
    assert banner[:8] == b"\x89PNG\r\n\x1a\n"
    assert int.from_bytes(banner[16:20], "big") == 1280
    assert int.from_bytes(banner[20:24], "big") == 640
    assert len(banner) < 1024 * 1024
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "TEN-CUA-BAN" not in readme and "archclientdev/SenOS" in readme
