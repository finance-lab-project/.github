import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from jsonschema.exceptions import ValidationError
from build_context import ROOT, build


class ContextTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.request = json.loads((ROOT / "agent-kit/examples/context-budget.json").read_text())
        for repo, paths in {
            ".github": ["agent-kit/instructions.md", "agents/finance-designer.agent.md",
                        "agents/finance-implementer.agent.md", "skills/finance-handoff/SKILL.md"],
            "frontend": ["AGENTS.md", "fixtures/groceries-2027-03.json"],
            "finance-lab": ["docs/design/financial-workspaces/budget-monthly-r1/manifest.json"],
        }.items():
            directory = self.root / repo
            directory.mkdir()
            def git(*args):
                return subprocess.check_output(["git", "-C", str(directory), *args], text=True).strip()
            git("init", "-q")
            git("remote", "add", "origin", f"https://github.com/finance-lab-project/{repo}.git")
            for name in paths:
                path = directory / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"Fixture for {repo}/{name}\n")
            git("add", ".")
            git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "context fixture")
            self.request["revisions"][repo] = git("rev-parse", "HEAD")

    def run_stage(self, request=None, stage="design", head=None):
        if head is None:
            head = lambda repo: self.request["revisions"][repo]
        return build(self.request if request is None else request, stage, self.root, head)

    def test_classification_ownership_scope_and_retry(self):
        result = self.run_stage()
        self.assertEqual(result, self.run_stage())
        self.assertEqual(result["track"], "budget-ui")
        self.assertEqual(result["next_stage"], "implement")
        self.assertEqual(result["owner"], self.request["assignments"]["design"])
        self.assertEqual(self.run_stage(stage="implement")["next_stage"], "review")
        self.assertTrue(any(item["path"] == "agents/finance-designer.agent.md" for item in result["inputs"]))
        self.assertFalse(any("implementer" in item["path"] for item in result["inputs"]))
        self.assertEqual(result["input_bytes"], sum(len(item["content"].encode()) for item in result["inputs"]))

    def test_stale_before_or_during_build(self):
        pin = self.request["revisions"]["frontend"]
        for values in (["f" * 40], [pin, "f" * 40]):
            iterator = iter(values)
            with self.assertRaisesRegex(ValueError, "Stale"):
                self.run_stage(head=lambda repo: next(iterator))

    def test_missing_blob_wrong_origin_and_untracked_file(self):
        request = copy.deepcopy(self.request)
        request["revisions"]["finance-lab"] = request["revisions"]["frontend"]
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_stage(request)
        origin = self.root / "frontend"
        (origin / "private-token.txt").write_text("synthetic-untracked-sentinel")
        self.assertNotIn("synthetic-untracked-sentinel", json.dumps(self.run_stage()))
        subprocess.run(["git", "-C", str(origin), "remote", "set-url", "origin", "https://example.org/repo"],
                       check=True)
        with self.assertRaisesRegex(ValueError, "Unexpected origin"):
            self.run_stage()

    def test_untrusted_fields_and_cross_issue_handoff(self):
        for key, value in [("version", 99), ("paths", ["credentials.txt"]), ("target", "release-operations")]:
            with self.subTest(key=key), self.assertRaises(ValidationError):
                self.run_stage({**self.request, key: value})
        with self.assertRaisesRegex(ValueError, "another issue"):
            self.run_stage({**self.request, "issue": self.request["issue"].replace("/235", "/236")})
        with self.assertRaisesRegex(ValueError, "owner"):
            self.run_stage(stage="qa")
