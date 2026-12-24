"""Turn parsed commits into the data the landscape is drawn from.

Honest definitions (these are also in the README):
  layer       top-level folder of a file ("(root)" for files at the top level)
  size        bytes of the files in that layer at the end of each day, read from git's stored
              contents on the checked-out branch. Without that measurement it falls back to lines
              added minus lines removed, never below zero.
  activity    lines added plus lines removed in that layer on that day
  rewrite     a single commit that added at least FAULT_MIN lines AND removed at least FAULT_MIN lines
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List

from .gitlog import Commit, discover_repos, read_commits, read_day_sizes

FAULT_MIN = 150
TOP_LAYERS = 8
TOP_FILES = 8
TOP_COMMITS = 6
MAX_FAULTS = 12
OTHER = "other"


def layer_of(path: str) -> str:
    return path.split("/", 1)[0] if "/" in path else "(root)"


def _day_range(first: date, last: date) -> List[date]:
    n = (last - first).days
    return [first + timedelta(days=i) for i in range(n + 1)]


def _measured_sizes(days: List[date], day_sizes: Dict[date, Dict[str, int]], bucket) -> Dict[str, List[int]]:
    """Per-layer byte totals for every day, carrying the last measurement over quiet days."""
    out: Dict[str, List[int]] = defaultdict(lambda: [0] * len(days))
    current: Dict[str, int] = {}
    earlier = [d for d in sorted(day_sizes) if d < days[0]]
    pending = day_sizes[earlier[-1]] if earlier else {}
    for i, day in enumerate(days):
        files = day_sizes.get(day, pending if i == 0 else None)
        if files is not None:
            current = defaultdict(int)
            for path, size in files.items():
                current[bucket(layer_of(path))] += size
        for layer, total in current.items():
            out[layer][i] = total
    return out


def analyze_commits(name: str, commits: List[Commit], day_sizes: Dict[date, Dict[str, int]] | None = None) -> dict | None:
    if not commits:
        return None
    first, last = commits[0].day, commits[-1].day
    days = _day_range(first, last)
    idx = {d: i for i, d in enumerate(days)}
    n = len(days)

    churn_by_layer: Dict[str, int] = defaultdict(int)
    for c in commits:
        for f in c.files:
            churn_by_layer[layer_of(f.path)] += f.adds + f.dels
    for files_then in (day_sizes or {}).values():
        for path in files_then:
            churn_by_layer[layer_of(path)] += 0  # a layer of only binary files still counts
    ranked = [l for l, _ in sorted(churn_by_layer.items(), key=lambda kv: (-kv[1], kv[0]))]
    keep = ranked[:TOP_LAYERS]
    has_other = len(ranked) > TOP_LAYERS

    def bucket(layer: str) -> str:
        return layer if layer in keep else OTHER

    names = keep + ([OTHER] if has_other else [])
    adds = {l: [0] * n for l in names}
    dels = {l: [0] * n for l in names}
    files: Dict[str, Dict[str, list]] = {l: defaultdict(lambda: [0, 0]) for l in names}
    layer_commits: Dict[str, list] = {l: [] for l in names}
    commits_per_day = [0] * n
    total_add = total_del = 0

    for c in commits:
        i = idx[c.day]
        commits_per_day[i] += 1
        per_layer: Dict[str, list] = defaultdict(lambda: [0, 0])
        for f in c.files:
            b = bucket(layer_of(f.path))
            adds[b][i] += f.adds
            dels[b][i] += f.dels
            files[b][f.path][0] += f.adds
            files[b][f.path][1] += f.dels
            per_layer[b][0] += f.adds
            per_layer[b][1] += f.dels
            total_add += f.adds
            total_del += f.dels
        for b, (a, d) in per_layer.items():
            layer_commits[b].append({"sha": c.sha[:7], "date": c.day.isoformat(), "subject": c.subject, "adds": a, "dels": d})

    measured = _measured_sizes(days, day_sizes, bucket) if day_sizes else None
    layers = []
    for l in names:
        run, size, act = 0, [], []
        for i in range(n):
            run = max(0, run + adds[l][i] - dels[l][i])
            size.append(run)
            act.append(adds[l][i] + dels[l][i])
        if measured is not None:
            size = measured.get(l, [0] * n)
        top_files = sorted(files[l].items(), key=lambda kv: (-(kv[1][0] + kv[1][1]), kv[0]))[:TOP_FILES]
        top_commits = sorted(layer_commits[l], key=lambda x: -(x["adds"] + x["dels"]))[:TOP_COMMITS]
        layers.append({
            "name": l,
            "size": size,
            "activity": act,
            "adds": sum(adds[l]),
            "dels": sum(dels[l]),
            "files": [{"path": p, "adds": v[0], "dels": v[1]} for p, v in top_files],
            "commits": top_commits,
        })

    faults = []
    for c in commits:
        if c.adds >= FAULT_MIN and c.dels >= FAULT_MIN:
            faults.append({"sha": c.sha[:7], "date": c.day.isoformat(), "subject": c.subject, "adds": c.adds, "dels": c.dels})
    faults.sort(key=lambda f: -min(f["adds"], f["dels"]))
    faults = sorted(faults[:MAX_FAULTS], key=lambda f: f["date"])

    biggest = max(commits, key=lambda c: c.adds + c.dels)
    return {
        "name": name,
        "sizeUnit": "bytes" if day_sizes else "lines",
        "days": [d.isoformat() for d in days],
        "commitsPerDay": commits_per_day,
        "layers": layers,
        "faults": faults,
        "summary": {
            "commits": len(commits),
            "activeDays": sum(1 for x in commits_per_day if x),
            "spanDays": n,
            "adds": total_add,
            "dels": total_del,
            "net": total_add - total_del,
            "first": first.isoformat(),
            "last": last.isoformat(),
            "biggestCommit": {"sha": biggest.sha[:7], "subject": biggest.subject, "lines": biggest.adds + biggest.dels},
        },
    }


def analyze_repo(path: str | Path, name: str | None = None, all_branches: bool = False) -> dict | None:
    p = Path(path)
    commits = read_commits(p, all_branches=all_branches)
    if not commits:
        return None
    return analyze_commits(name or p.name, commits, read_day_sizes(p))


def _aligned(repo: dict, days: List[str], key: str, carry: bool) -> List[int]:
    """Place a repo's per-day series on the shared timeline."""
    start = days.index(repo["days"][0])
    series = repo[key]
    out = [0] * len(days)
    for i, v in enumerate(series):
        out[start + i] = v
    if carry and series:
        for i in range(start + len(series), len(days)):
            out[i] = series[-1]
    return out


def build_portfolio(repos: List[dict]) -> dict | None:
    if not repos:
        return None
    first = min(date.fromisoformat(r["days"][0]) for r in repos)
    last = max(date.fromisoformat(r["days"][-1]) for r in repos)
    days = [d.isoformat() for d in _day_range(first, last)]
    entries = []
    for r in repos:
        # whole-repo size and activity are the sum of its layers
        size = [sum(l["size"][i] for l in r["layers"]) for i in range(len(r["days"]))]
        act = [sum(l["activity"][i] for l in r["layers"]) for i in range(len(r["days"]))]
        tmp = {"days": r["days"], "size": size, "activity": act, "commits": r["commitsPerDay"]}
        entries.append({
            "name": r["name"],
            "size": _aligned(tmp, days, "size", carry=True),
            "activity": _aligned(tmp, days, "activity", carry=False),
            "commits": _aligned(tmp, days, "commits", carry=False),
            "faults": r["faults"],
        })
    total_commits = sum(r["summary"]["commits"] for r in repos)
    per_day = [sum(e["commits"][i] for e in entries) for i in range(len(days))]
    busiest_i = max(range(len(days)), key=lambda i: per_day[i])
    return {
        "sizeUnit": "bytes" if all(r.get("sizeUnit") == "bytes" for r in repos) else "lines",
        "days": days,
        "repos": entries,
        "summary": {
            "repos": len(repos),
            "commits": total_commits,
            "spanDays": len(days),
            "activeDays": sum(1 for x in per_day if x),
            "adds": sum(r["summary"]["adds"] for r in repos),
            "dels": sum(r["summary"]["dels"] for r in repos),
            "busiestDay": {"date": days[busiest_i], "commits": per_day[busiest_i]},
            "first": days[0],
            "last": days[-1],
        },
    }


def analyze_paths(paths: List[str], all_branches: bool = False) -> dict:
    """Entry point used by the CLI: paths may be repos or folders containing repos."""
    found = []
    for p in paths:
        found.extend(discover_repos(p))
    seen, unique = set(), []
    for r in found:
        if r not in seen:
            seen.add(r)
            unique.append(r)
    repos = [a for a in (analyze_repo(r, all_branches=all_branches) for r in unique) if a]
    repos.sort(key=lambda r: r["name"].lower())
    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "params": {"faultMin": FAULT_MIN, "topLayers": TOP_LAYERS},
        "repos": repos,
        "portfolio": build_portfolio(repos),
        "skipped": [str(r) for r in unique if not any(a["name"] == r.name for a in repos)],
    }
