#!/usr/bin/env python3
"""Prepare a Kodi add-on release: version check, zip package and release notes."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree

VERSION_RE = re.compile(r"^x(\d+)\.(\d+)\.(\d+)\.(\d+)$")
TAG_PATTERN = "x[0-9]*.[0-9]*.[0-9]*.[0-9]*"
EXCLUDED_DIRS = {".git", ".github", ".workbuddy-ai", "__pycache__", "dist", "build"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}
RECORD_SEP = "\x1e"
FIELD_SEP = "\x1f"


def git(repo: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        encoding="utf-8",
        capture_output=True,
    )
    if check and proc.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def version_key(tag: str) -> tuple[int, int, int, int]:
    match = VERSION_RE.fullmatch(tag)
    if not match:
        raise ValueError(f"Invalid version tag: {tag}")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def addon_info(repo: Path) -> tuple[str, str]:
    root = ElementTree.parse(repo / "addon.xml").getroot()
    return root.attrib["id"], root.attrib["version"]


def version_tags(repo: Path, merged_only: bool) -> list[str]:
    args = ["tag", "--list", TAG_PATTERN]
    if merged_only:
        args.extend(["--merged", "HEAD"])
    tags = [line.strip() for line in git(repo, *args).splitlines() if line.strip()]
    return [tag for tag in tags if VERSION_RE.fullmatch(tag)]


def build_notes(repo: Path, version: str, previous: str | None) -> str:
    revision_range = f"{previous}..HEAD" if previous else "HEAD"
    fmt = f"%h{FIELD_SEP}%s{FIELD_SEP}%b{RECORD_SEP}"
    raw = git(repo, "log", "--reverse", f"--format={fmt}", revision_range)

    lines = [
        f"## {version}",
        "",
        f"Changes since `{previous}`." if previous else "Initial release.",
        "",
    ]
    for record in raw.split(RECORD_SEP):
        record = record.strip("\n")
        if not record.strip():
            continue
        parts = record.split(FIELD_SEP, 2)
        if len(parts) != 3:
            continue
        short, subject, body = parts
        lines.append(f"- `{short}` {subject.strip()}")
        for line in body.strip().splitlines():
            lines.append(f"    {line.rstrip()}" if line.strip() else "")
    return "\n".join(lines).rstrip() + "\n"


def build_zip(repo: Path, addon_id: str, version: str, destination: Path) -> None:
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(repo.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(repo)
            if any(part in EXCLUDED_DIRS for part in relative.parts[:-1]):
                continue
            if path.suffix in EXCLUDED_SUFFIXES:
                continue
            if path == destination:
                continue
            archive.write(path, arcname=str(Path(addon_id) / relative))


def set_output(name: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"{name}={value}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate package and notes without creating a local tag.",
    )
    args = parser.parse_args()

    repo = args.repo_root.resolve()
    addon_id, version = addon_info(repo)
    if not VERSION_RE.fullmatch(version):
        raise SystemExit(f"addon.xml version {version!r} is not a Gen version tag")

    all_tags = version_tags(repo, merged_only=False)
    merged_tags = version_tags(repo, merged_only=True)
    current = version_key(version)
    higher_or_equal = any(version_key(tag) >= current for tag in all_tags)
    release_needed = version not in all_tags and not higher_or_equal

    lower = [tag for tag in merged_tags if version_key(tag) < current]
    previous = max(lower, key=version_key) if lower else None

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    asset = output_dir / f"{addon_id}-{version}.zip"
    notes_file = output_dir / "release_notes.md"

    build_zip(repo, addon_id, version, asset)
    notes_file.write_text(build_notes(repo, version, previous), encoding="utf-8")

    tag_created = False
    if release_needed and not args.dry_run:
        git(repo, "tag", "-a", version, "-m", f"Release {version}")
        tag_created = True

    outputs = {
        "version": version,
        "previous_tag": previous or "",
        "release_needed": str(release_needed).lower(),
        "tag_created": str(tag_created).lower(),
        "asset": str(asset),
        "notes_file": str(notes_file),
    }
    for name, value in outputs.items():
        set_output(name, value)
        print(f"{name}={value}")


if __name__ == "__main__":
    main()
