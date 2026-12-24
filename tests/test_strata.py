import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from strata.analyze import analyze_paths, analyze_repo, layer_of, FAULT_MIN
from strata.cli import main, render_summary
from strata.gitlog import discover_repos, normalize_path, read_commits, is_ignored
from strata.server import build_static, make_server
from tests.helpers import commit, git, init, lines


def make_repo(root, name="demo"):
    r = init(Path(root) / name)
    commit(r, {"src/a.py": lines(200), "README.md": lines(10)}, "start", "2026-12-01")
    commit(r, {"src/b.py": lines(50), "web/index.html": lines(30)}, "more", "2026-12-03")
    # a rewrite: replace all 200 lines of a.py with 200 different ones
    commit(r, {"src/a.py": lines(200, "y")}, "rewrite a", "2026-12-04")
    commit(r, {"package-lock.json": lines(5000)}, "lockfile", "2026-12-05")
    return r


class ParsePaths(unittest.TestCase):
    def test_rename_notation(self):
        self.assertEqual(normalize_path("src/{old => new}/file.py"), "src/new/file.py")
        self.assertEqual(normalize_path("old.py => new.py"), "new.py")
        self.assertEqual(normalize_path("{ => sub}/file.py"), "sub/file.py")
        self.assertEqual(normalize_path("plain/file.py"), "plain/file.py")

    def test_layers_and_ignores(self):
        self.assertEqual(layer_of("src/a.py"), "src")
        self.assertEqual(layer_of("README.md"), "(root)")
        self.assertTrue(is_ignored("web/package-lock.json"))
        self.assertTrue(is_ignored("a/logo.png"))
        self.assertFalse(is_ignored("a/main.py"))


class RepoAnalysis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = make_repo(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_commits_parsed_oldest_first_and_lockfile_ignored(self):
        cs = read_commits(self.repo)
        self.assertEqual([c.subject for c in cs], ["start", "more", "rewrite a", "lockfile"])
        self.assertEqual(cs[0].adds, 210)
        self.assertEqual(cs[3].adds, 0)  # lockfile filtered out

    def test_layers_and_size(self):
        a = analyze_repo(self.repo)
        names = {l["name"] for l in a["layers"]}
        self.assertEqual(names, {"src", "web", "(root)"})
        src = next(l for l in a["layers"] if l["name"] == "src")
        # size is bytes of the files at the end of each day; Dec 3 adds lines, Dec 4 rewrites
        self.assertEqual(src["size"][0], 890)
        self.assertGreater(src["size"][2], src["size"][0])
        on_disk = sum(f.stat().st_size for f in (Path(self.repo) / "src").rglob("*") if f.is_file())
        self.assertEqual(src["size"][-1], on_disk)
        self.assertEqual(src["adds"], 450)
        self.assertEqual(src["dels"], 200)

    def test_timeline_has_every_day(self):
        a = analyze_repo(self.repo)
        self.assertEqual(a["days"][0], "2026-12-01")
        self.assertEqual(a["days"][-1], "2026-12-05")
        self.assertEqual(len(a["days"]), 5)
        self.assertEqual(a["commitsPerDay"], [1, 0, 1, 1, 1])

    def test_rewrite_fault_detected(self):
        a = analyze_repo(self.repo)
        self.assertEqual(len(a["faults"]), 1)
        f = a["faults"][0]
        self.assertEqual(f["subject"], "rewrite a")
        self.assertEqual((f["adds"], f["dels"]), (200, 200))
        self.assertGreaterEqual(f["adds"], FAULT_MIN)

    def test_summary_numbers(self):
        s = analyze_repo(self.repo)["summary"]
        self.assertEqual(s["commits"], 4)
        self.assertEqual(s["activeDays"], 4)
        self.assertEqual(s["adds"], 210 + 80 + 200)
        self.assertEqual(s["dels"], 200)
        self.assertEqual(s["net"], 290)


class BigRewrite(unittest.TestCase):
    def test_fault_threshold(self):
        with tempfile.TemporaryDirectory() as t:
            r = init(Path(t) / "r")
            commit(r, {"app/x.py": lines(400)}, "big", "2026-12-01")
            commit(r, {"app/x.py": lines(400, "z")}, "rewrite everything", "2026-12-02")
            a = analyze_repo(r)
            self.assertEqual([f["subject"] for f in a["faults"]], ["rewrite everything"])
            self.assertEqual((a["faults"][0]["adds"], a["faults"][0]["dels"]), (400, 400))


class Portfolio(unittest.TestCase):
    def test_merge_and_alignment(self):
        with tempfile.TemporaryDirectory() as t:
            r1 = init(Path(t) / "one")
            commit(r1, {"a/x.py": lines(10)}, "c1", "2026-12-01")
            commit(r1, {"a/y.py": lines(10)}, "c2", "2026-12-02")
            r2 = init(Path(t) / "two")
            commit(r2, {"b/z.py": lines(30)}, "c3", "2026-12-05")
            data = analyze_paths([t])  # a folder containing repos
            self.assertEqual([r["name"] for r in data["repos"]], ["one", "two"])
            p = data["portfolio"]
            self.assertEqual(p["days"][0], "2026-12-01")
            self.assertEqual(p["days"][-1], "2026-12-05")
            one = next(e for e in p["repos"] if e["name"] == "one")
            two = next(e for e in p["repos"] if e["name"] == "two")
            self.assertEqual(one["size"], [len(lines(10))] + [2 * len(lines(10))] * 4)  # carries forward after its last commit
            self.assertEqual(two["size"], [0, 0, 0, 0, len(lines(30))]) # nothing before it existed
            self.assertEqual(p["summary"]["commits"], 3)
            self.assertEqual(p["summary"]["busiestDay"]["commits"], 1)

    def test_discover(self):
        with tempfile.TemporaryDirectory() as t:
            init(Path(t) / "a")
            (Path(t) / "not_a_repo").mkdir()
            self.assertEqual([p.name for p in discover_repos(t)], ["a"])

    def test_empty_repo_is_skipped_not_fatal(self):
        with tempfile.TemporaryDirectory() as t:
            init(Path(t) / "empty")
            r = init(Path(t) / "full")
            commit(r, {"x/a.py": lines(3)}, "c", "2026-12-01")
            data = analyze_paths([t])
            self.assertEqual([x["name"] for x in data["repos"]], ["full"])
            self.assertEqual(len(data["skipped"]), 1)


class OtherLayers(unittest.TestCase):
    def test_extra_layers_fold_into_other(self):
        with tempfile.TemporaryDirectory() as t:
            r = init(Path(t) / "r")
            files = {f"dir{i}/f.py": lines(10 + i) for i in range(12)}
            commit(r, files, "many", "2026-12-01")
            a = analyze_repo(r)
            names = [l["name"] for l in a["layers"]]
            self.assertEqual(len(names), 9)
            self.assertEqual(names[-1], "other")
            total = sum(l["adds"] for l in a["layers"])
            self.assertEqual(total, sum(10 + i for i in range(12)))


class CliAndServer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        make_repo(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_summary_text(self):
        text = render_summary(analyze_paths([self.tmp.name]))
        self.assertIn("1 repositories, 4 commits", text)
        self.assertIn("demo: 4 commits over 5 days", text)
        self.assertIn("rewrite on 2026-12-04", text)

    def test_build_static_site(self):
        out = Path(self.tmp.name) / "site"
        code = main(["build", self.tmp.name, "--out", str(out)])
        self.assertEqual(code, 0)
        for name in ("index.html", "app.js", "style.css", "data.json"):
            self.assertTrue((out / name).exists(), name)
        data = json.loads((out / "data.json").read_text())
        self.assertEqual(data["repos"][0]["name"], "demo")

    def test_note_is_written_into_the_data(self):
        out = Path(self.tmp.name) / "site2"
        self.assertEqual(main(["build", self.tmp.name, "--out", str(out), "--note", "Demo data: test"]), 0)
        self.assertEqual(json.loads((out / "data.json").read_text())["note"], "Demo data: test")

    def test_no_repos_returns_error_code(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(main(["summary", empty]), 1)

    def test_server_serves_data_and_page(self):
        data = analyze_paths([self.tmp.name])
        srv = make_server(data, port=0)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            body = urllib.request.urlopen(f"http://127.0.0.1:{port}/data.json").read()
            self.assertEqual(json.loads(body)["repos"][0]["name"], "demo")
            page = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()
            self.assertIn("<canvas", page)
        finally:
            srv.shutdown()
            srv.server_close()


class AllBranches(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = init(Path(self.tmp.name) / "branchy")
        commit(self.repo, {"src/a.py": lines(20)}, "start", "2026-12-01")
        git(self.repo, "checkout", "-q", "-b", "feature")
        commit(self.repo, {"web/page.html": lines(40)}, "feature work", "2026-12-02")
        git(self.repo, "checkout", "-q", "main")
        commit(self.repo, {"src/b.py": lines(10)}, "main work", "2026-12-03")

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_reads_only_the_checked_out_branch(self):
        subjects = [c.subject for c in read_commits(self.repo)]
        self.assertEqual(subjects, ["start", "main work"])

    def test_all_branches_includes_the_other_branch_once_each(self):
        subjects = sorted(c.subject for c in read_commits(self.repo, all_branches=True))
        self.assertEqual(subjects, ["feature work", "main work", "start"])

    def test_analysis_picks_up_the_other_branchs_layer(self):
        plain = analyze_repo(self.repo)
        wide = analyze_repo(self.repo, all_branches=True)
        self.assertNotIn("web", [l["name"] for l in plain["layers"]])
        self.assertIn("web", [l["name"] for l in wide["layers"]])

    def test_cli_flag(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["summary", "--all-branches", str(self.repo)])
        self.assertEqual(code, 0)
        self.assertIn("web", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
