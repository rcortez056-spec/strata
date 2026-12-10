"""Build tiny throwaway git repositories with a known history, for tests."""
import os
import subprocess
from pathlib import Path


def git(repo, *args, env=None):
    e = dict(os.environ)
    e.update({"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "t@example.com",
              "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "t@example.com"})
    if env:
        e.update(env)
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=e)


def init(path):
    Path(path).mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    return Path(path)


def commit(repo, files: dict, msg: str, day: str, delete=()):
    """files: {relative path: text}. day: 'YYYY-MM-DD' (noon UTC)."""
    for rel, text in files.items():
        f = Path(repo) / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    for rel in delete:
        (Path(repo) / rel).unlink()
    git(repo, "add", "-A")
    stamp = f"{day}T12:00:00+00:00"
    git(repo, "commit", "-q", "-m", msg, env={"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})


def lines(n, tag="x"):
    return "".join(f"{tag}{i}\n" for i in range(n))
