"""Read a git repository's history with `git log --numstat` and parse it into plain objects.

Only the standard library is used. Author names are never read: Strata is about the code, not the people.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import List

REC = "\x1e"  # record separator between commits
FLD = "\x1f"  # field separator inside the header line

# Files that would drown out real work (generated, huge, or machine-written).
IGNORED_NAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock",
    "Cargo.lock", "composer.lock", "Gemfile.lock", "go.sum",
}
IGNORED_SUFFIXES = (".min.js", ".min.css", ".map", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".mp4", ".zip")

_BRACE_RENAME = re.compile(r"^(.*)\{(.*) => (.*)\}(.*)$")


@dataclass
class FileChange:
    path: str
    adds: int
    dels: int


@dataclass
class Commit:
    sha: str
    day: date
    subject: str
    files: List[FileChange] = field(default_factory=list)

    @property
    def adds(self) -> int:
        return sum(f.adds for f in self.files)

    @property
    def dels(self) -> int:
        return sum(f.dels for f in self.files)


class GitError(RuntimeError):
    pass


def normalize_path(raw: str) -> str:
    """Turn git's rename notation into the file's new path."""
    m = _BRACE_RENAME.match(raw)
    if m:
        pre, _old, new, post = m.groups()
        raw = pre + new + post
        raw = re.sub(r"/{2,}", "/", raw)
    elif " => " in raw:
        raw = raw.split(" => ")[-1]
    return raw.strip("/")


def is_ignored(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    if name in IGNORED_NAMES:
        return True
    return path.lower().endswith(IGNORED_SUFFIXES)


def is_git_repo(path: str | Path) -> bool:
    return (Path(path) / ".git").exists()


def discover_repos(path: str | Path) -> List[Path]:
    """A repo itself, or every immediate subfolder that is a repo."""
    p = Path(path).expanduser().resolve()
    if is_git_repo(p):
        return [p]
    if not p.is_dir():
        return []
    return sorted(c for c in p.iterdir() if c.is_dir() and is_git_repo(c))


def _run_git(repo: Path, *args: str) -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, check=False,
        )
    except FileNotFoundError as e:  # git not installed
        raise GitError("git is not installed or not on PATH") from e
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", "replace").strip()
        # An empty repository has no HEAD yet; that is "no commits", not an error.
        if "does not have any commits" in err or "unknown revision" in err or "bad default revision" in err:
            return ""
        raise GitError(err or f"git {' '.join(args)} failed")
    return res.stdout.decode("utf-8", "replace")


def _parse_when(iso: str) -> datetime:
    """Parse git's %aI date into UTC. Python before 3.11 cannot read a trailing Z, so spell it +00:00."""
    iso = iso.strip()
    if iso.endswith("Z"):
        iso = iso[:-1] + "+00:00"
    return datetime.fromisoformat(iso).astimezone(timezone.utc)


def read_commits(repo: str | Path, all_branches: bool = False) -> List[Commit]:
    """Commits oldest first, with per-file line counts.

    By default only commits reachable from HEAD. With all_branches, every local and
    remote-tracking branch is included (tags and stashes are not), and a commit that
    sits on several branches is counted once.
    """
    repo = Path(repo)
    fmt = f"{REC}%H{FLD}%aI{FLD}%s"
    scope = ["--branches", "--remotes"] if all_branches else []
    out = _run_git(repo, "log", *scope, "--numstat", "--no-color", "-M", f"--format={fmt}")
    commits: List[Commit] = []
    for chunk in out.split(REC):
        if not chunk.strip():
            continue
        lines = chunk.split("\n")
        head = lines[0].split(FLD)
        if len(head) < 3:
            continue
        sha, iso, subject = head[0], head[1], FLD.join(head[2:])
        try:
            when = _parse_when(iso)
        except ValueError:
            continue
        c = Commit(sha=sha, day=when.date(), subject=subject.strip())
        for line in lines[1:]:
            parts = line.split("\t")
            if len(parts) != 3:
                continue
            a, d, p = parts
            if a == "-" or d == "-":  # binary file
                continue
            path = normalize_path(p)
            if not path or is_ignored(path):
                continue
            c.files.append(FileChange(path=path, adds=int(a), dels=int(d)))
        commits.append(c)
    commits.sort(key=lambda c: c.day)
    return commits
