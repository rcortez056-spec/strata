"""Size measured from file contents."""
import tempfile
import unittest
from pathlib import Path

from strata.analyze import analyze_commits, analyze_paths, analyze_repo
from strata.gitlog import read_commits, read_day_sizes

from .helpers import commit, git, init


class SizeFromContents(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = init(Path(folder.name) / "r")

    def sizes(self, layer):
        data = analyze_repo(self.repo)
        return next(l["size"] for l in data["layers"] if l["name"] == layer)

    def test_long_lines_count_in_full(self):
        commit(self.repo, {"src/a.py": "x" * 5000 + "\n"}, "one long line", "2026-01-01")
        self.assertEqual(self.sizes("src"), [5001])

    def test_quiet_days_carry_the_size_and_deletes_shrink_it(self):
        commit(self.repo, {"src/a.py": "aaaa\n", "src/b.py": "bb\n"}, "add", "2026-01-01")
        commit(self.repo, {}, "remove", "2026-01-03", delete=["src/a.py"])
        self.assertEqual(self.sizes("src"), [8, 8, 3])

    def test_the_last_commit_of_a_day_wins(self):
        commit(self.repo, {"a.py": "1\n"}, "first", "2026-01-01")
        commit(self.repo, {"a.py": "1234567\n"}, "second", "2026-01-01")
        self.assertEqual(self.sizes("(root)"), [8])

    def test_binary_files_are_counted(self):
        (self.repo / "model").mkdir()
        (self.repo / "model" / "w.bin").write_bytes(b"\x00\x01" * 500)
        commit(self.repo, {"a.py": "1\n"}, "add", "2026-01-01")
        self.assertEqual(self.sizes("model"), [1000])

    def test_ignored_files_are_not_counted(self):
        commit(self.repo, {"package-lock.json": "x" * 900, "a.py": "1\n"}, "add", "2026-01-01")
        self.assertEqual(self.sizes("(root)"), [2])

    def test_another_branch_does_not_change_size(self):
        commit(self.repo, {"a.py": "1\n"}, "main", "2026-01-01")
        git(self.repo, "checkout", "-q", "-b", "side")
        commit(self.repo, {"big.py": "x" * 100}, "side", "2026-01-02")
        git(self.repo, "checkout", "-q", "main")
        data = analyze_repo(self.repo, all_branches=True)
        self.assertEqual(sum(l["size"][-1] for l in data["layers"]), 2)

    def test_units_are_labelled(self):
        commit(self.repo, {"a.py": "1\n"}, "add", "2026-01-01")
        self.assertEqual(analyze_repo(self.repo)["sizeUnit"], "bytes")
        self.assertEqual(analyze_commits("r", read_commits(self.repo))["sizeUnit"], "lines")
        self.assertEqual(analyze_paths([str(self.repo)])["portfolio"]["sizeUnit"], "bytes")

    def test_empty_repo(self):
        self.assertEqual(read_day_sizes(self.repo), {})
        self.assertIsNone(analyze_repo(self.repo))
