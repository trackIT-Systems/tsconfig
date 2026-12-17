#!/usr/bin/env python3
"""Generate src/tsconfig_schema/tsos_releases.json: the service versions of every tsOS release.

Reads the image repositories (tsOS-audio, tsOS-vhf, tsOS-fsk, tsOS-base): the
submodule commits of each release tag, and the base release a variant is built
`FROM`. Each commit is named by the release tag that points at it in the
service's repository. A pinned commit without a release tag is an error: tag it
first (tsconfig#31, decision 1).

Only the releases from MIN_TSOS on are listed, up to the newest tag; releases
that write /usr/lib/tsos/versions.json report their versions themselves, but
listing them as well does no harm.

    python scripts/generate_tsos_table.py --repos ~/Projects
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tsconfig_schema.tsos import MIN_TSOS
from tsconfig_schema.versions import SERVICES, Version, parse_version

VARIANTS = {"audio": "tsOS-audio", "vhf": "tsOS-vhf", "fsk": "tsOS-fsk"}
SUBMODULE_DIRS = ("usr/local/src/", "home/pi/")
FROM_RE = re.compile(r'^FROM\s+"?https://github\.com/trackIT-Systems/tsOS-base/releases/download/([^/]+)/')
OUTPUT = Path(__file__).resolve().parents[1] / "src" / "tsconfig_schema" / "tsos_releases.json"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def pins(repo: Path, tag: str) -> dict[str, str]:
    """{service: commit} of the services a tag pins."""
    found = {}
    for line in git(repo, "ls-tree", "-r", tag).splitlines():
        meta, path = line.split("\t", 1)
        _mode, kind, sha = meta.split()
        if kind != "commit":
            continue
        for prefix in SUBMODULE_DIRS:
            name = path.removeprefix(prefix)
            if path.startswith(prefix) and "/" not in name and name in SERVICES:
                found[name] = sha
    return found


def base_tag(repo: Path, variant_repo: str, tag: str) -> str | None:
    try:
        pifile = git(repo, "show", f"{tag}:{variant_repo}.Pifile")
    except subprocess.CalledProcessError:
        return None  # not a release of this image (e.g. a tag fetched from another remote)
    for line in pifile.splitlines():
        match = FROM_RE.match(line.strip())
        if match:
            return match.group(1)
    raise SystemExit(f"{variant_repo} {tag}: no FROM line naming a tsOS-base release")


class Tags:
    """Release tags of the service repositories, by commit."""

    def __init__(self, repos: Path):
        self.repos = repos
        self.cache: dict[str, dict[str, list[str]]] = {}

    def of(self, service: str, sha: str) -> list[str]:
        if service not in self.cache:
            by_sha: dict[str, list[str]] = {}
            # annotated tags peel to their commit (%(*objectname)); lightweight ones are the commit
            out = git(self.repos / service, "tag", "--format=%(objectname)|%(*objectname)|%(refname:short)")
            for line in out.splitlines():
                obj, peeled, name = line.split("|", 2)
                by_sha.setdefault(peeled or obj, []).append(name)
            self.cache[service] = by_sha
        return [t for t in self.cache[service].get(sha, []) if parse_version(t) is not None]


def version_of(tags: Tags, service: str, sha: str, where: str, errors: list[str]) -> str | None:
    candidates = sorted(tags.of(service, sha), key=Version.parse)
    if not candidates:
        errors.append(f"{where}: {service} {sha[:7]} has no release tag")
        return None
    return candidates[-1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repos", type=Path, required=True, help="folder with the image and service repositories")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()

    tags = Tags(args.repos)
    errors: list[str] = []
    releases: dict[str, dict[str, dict[str, str]]] = {}
    base_repo = args.repos / "tsOS-base"
    for variant, repo_name in VARIANTS.items():
        repo = args.repos / repo_name
        rows: dict[str, dict[str, str]] = {}
        for tag in git(repo, "tag").split():
            version = parse_version(tag)
            if version is None or version < MIN_TSOS[variant]:
                continue
            base = base_tag(repo, repo_name, tag)
            if base is None:
                continue
            row = {}
            for service, sha in {**pins(base_repo, base), **pins(repo, tag)}.items():
                found = version_of(tags, service, sha, f"{repo_name} {tag} (base {base})", errors)
                if found:
                    row[service] = found
            rows[tag] = dict(sorted(row.items()))
        releases[variant] = dict(sorted(rows.items(), key=lambda item: Version.parse(item[0])))

    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    args.output.write_text(json.dumps(releases, indent=2) + "\n")
    print(f"{args.output}: {sum(len(rows) for rows in releases.values())} releases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
