"""Command line: python -m strata summary | serve | build  PATH [PATH ...]

PATH is a git repository, or a folder that contains git repositories.
"""
from __future__ import annotations

import argparse
import sys
import webbrowser

from .analyze import analyze_paths
from .gitlog import GitError
from .server import build_static, make_server


def _fmt(n: int) -> str:
    return f"{n:,}"


def render_summary(data: dict) -> str:
    repos = data["repos"]
    if not repos:
        return "No git history found in the paths you gave."
    p = data["portfolio"]["summary"]
    lines = []
    lines.append(f"{p['repos']} repositories, {_fmt(p['commits'])} commits, {p['first']} to {p['last']} ({p['spanDays']} days, {p['activeDays']} with commits)")
    lines.append(f"{_fmt(p['adds'])} lines added, {_fmt(p['dels'])} removed. Busiest day: {p['busiestDay']['date']} with {p['busiestDay']['commits']} commits.")
    lines.append("")
    for r in repos:
        s = r["summary"]
        top = ", ".join(l["name"] for l in r["layers"][:3])
        lines.append(f"{r['name']}: {s['commits']} commits over {s['spanDays']} days, net {_fmt(s['net'])} lines. Main layers: {top}")
        for f in r["faults"][:2]:
            lines.append(f"    rewrite on {f['date']}: +{_fmt(f['adds'])} / -{_fmt(f['dels'])}  {f['sha']} {f['subject'][:70]}")
    if data.get("skipped"):
        lines.append("")
        lines.append(f"{len(data['skipped'])} repositories had no commits and were skipped.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="strata", description="Draw git history as a landscape.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("summary", help="print a text summary")
    s.add_argument("paths", nargs="+")
    s.add_argument("--all-branches", action="store_true", help="read every local and remote branch, not only the checked-out one")

    sv = sub.add_parser("serve", help="open the landscape in your browser")
    sv.add_argument("paths", nargs="+")
    sv.add_argument("--all-branches", action="store_true", help="read every local and remote branch, not only the checked-out one")
    sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--no-open", action="store_true", help="do not open a browser tab")
    sv.add_argument("--note", default="", help="a line of text shown under the title")

    b = sub.add_parser("build", help="write a static site you can host anywhere")
    b.add_argument("paths", nargs="+")
    b.add_argument("--all-branches", action="store_true", help="read every local and remote branch, not only the checked-out one")
    b.add_argument("--out", default="strata-site")
    b.add_argument("--note", default="", help="a line of text shown under the title")

    args = ap.parse_args(argv)
    try:
        data = analyze_paths(args.paths, all_branches=args.all_branches)
    except GitError as e:
        print(f"strata: {e}", file=sys.stderr)
        return 2
    if not data["repos"]:
        print("strata: no git history found in the paths you gave.", file=sys.stderr)
        return 1

    data["note"] = getattr(args, "note", "") or ""
    if args.cmd == "summary":
        print(render_summary(data))
        return 0
    if args.cmd == "build":
        out = build_static(data, args.out)
        print(f"Wrote {out}/ ({len(data['repos'])} repositories). Open {out}/index.html through any static host.")
        return 0
    if args.cmd == "serve":
        srv = make_server(data, port=args.port)
        url = f"http://127.0.0.1:{srv.server_address[1]}/"
        print(f"Strata is running at {url}  ({len(data['repos'])} repositories). Press Ctrl+C to stop.")
        if not args.no_open:
            webbrowser.open(url)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("\nstopped.")
        return 0
    return 0
