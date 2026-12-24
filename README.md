# Strata

![tests](https://github.com/rcortez056-spec/strata/actions/workflows/tests.yml/badge.svg)

Your git history, drawn as a landscape.

**Live demo:** https://strata-git-history.vercel.app

Every top-level folder becomes a colored layer. The layer swells where you built a lot and thins where you cut. Commits that replaced large amounts of code show up as red fault lines. Point it at one repository or a whole folder of them, then press play and watch the project get built, day by day.

Python reads the git history. JavaScript draws it. Nothing leaves your machine.

![Strata on five open-source projects](docs/screenshot.png)

## Use it

Requires Python 3.9+ and git. No other dependencies.

```bash
# print a summary in the terminal
python -m strata summary path/to/repo

# open the landscape in your browser (a repo, or a folder that contains repos)
python -m strata serve path/to/repo
python -m strata serve ~/code

# write a static site you can host anywhere (Netlify, Vercel, GitHub Pages)
python -m strata build ~/code --out site
```

Pointing it at a folder analyzes every git repository directly inside it, and the first view becomes the whole portfolio as one landscape.

## What you see

- **Portfolio view.** One band per repository, on a shared timeline.
- **Repository view.** One band per top-level folder.
- **Size / Activity.** Size is the bytes of the files at the end of each day. Activity is lines added plus removed (3-day average).
- **Rewrites.** A commit that added and removed at least 150 lines is marked as a rewrite: code replaced, not just grown.
- **Drill-down.** Click a band to see its most changed files and the commits that shaped it.
- **Time-lapse.** Plays the history from the first commit to the last.

## How it works

| Part | Job |
|---|---|
| `strata/gitlog.py` | Runs `git log --numstat`, parses commits, handles renames, skips lockfiles, images and other generated files. Never reads author names. |
| `strata/analyze.py` | Builds the layers, daily size and activity series, rewrite detection, per-layer top files and commits, and merges repos onto one timeline. |
| `strata/server.py` | Serves the front end and the analysis (`/data.json`), or writes a static copy of both. |
| `strata/cli.py` | `summary`, `serve`, `build`. |
| `strata/web/` | The front end: plain JavaScript and canvas, no libraries. |

## Honest limits

- **Size is bytes of the stored files** at the end of each day with commits, following the checked-out branch's main line. Lines and churn still come from git's line counts, so activity under-counts very long lines and binary files. The demo data in `docs/` was built with the earlier line-based estimate, and its labels read net lines.
- **Layers are top-level folders.** Files at the top of a repo go in a layer called `(root)`. Anything beyond the eight busiest layers is grouped as `other`.
- **Lockfiles, images, minified files and other generated files are ignored.**
- **By default only commits reachable from the checked-out branch are read.** Add `--all-branches` to include every local and remote-tracking branch. Tags and stashes are not read.
- **Shallow clones show only the history they contain.**

## Tests

```bash
python -m unittest discover -s tests -t .
```

The tests build small throwaway git repositories with a known history and check the parser, the layer math, rewrite detection, the portfolio merge, the CLI, the static build and the server. `tests/browser_check.py` drives the real page in a headless browser against real repositories (needs `pip install playwright`).

## Demo

`docs/` holds a static build made from the public git history of five well-known open-source projects: Flask, Express, Requests, Click and Jinja (24,636 commits, 2007 to today). Their history is public on GitHub; this project is not affiliated with them. Rebuild it yourself:

```bash
git clone https://github.com/pallets/flask.git /tmp/oss/flask   # and the other four
python -m strata build /tmp/oss --out docs --note "Demo data: ..."
```

On this data the full analysis takes about four seconds.

Built by Ramon Cortez. https://www.linkedin.com/in/ramon-cortez-a227a2112
