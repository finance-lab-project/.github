import copy
import hashlib
import io
import shutil
from contextlib import redirect_stderr
from unittest.mock import patch
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from jsonschema.exceptions import ValidationError
from build_context import ROOT, build, main


class ContextTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.public = self.root / "public"
        self.public.mkdir()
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
            subprocess.run(["git", "clone", "-q", "--bare", "--no-local", str(directory),
                            str(self.public / repo)], check=True)

    def run_stage(self, request=None, stage="design", head=None):
        if head is None:
            head = lambda repo: self.request["revisions"][repo]
        return build(self.request if request is None else request, stage, head, self.fetch_fixture)

    def fetch_fixture(self, directory, repo, revision):
        subprocess.run(["git", "--git-dir", str(self.public / repo), "cat-file", "-e", revision], check=True)
        shutil.copytree(self.public / repo, directory)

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

    def test_local_only_revision_cannot_supply_input(self):
        request = copy.deepcopy(self.request)
        request["revisions"]["finance-lab"] = request["revisions"]["frontend"]
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_stage(request)
        origin = self.root / "finance-lab"
        local_input = origin / "docs/design/financial-workspaces/budget-monthly-r1/manifest.json"
        local_input.write_text("synthetic, unpublished contents")
        commands = ["git", "-C", str(origin)]
        subprocess.run([*commands, "-c", "user.name=Test", "-c", "user.email=test@example.com",
                        "commit", "-qam", "unpublished revision"], check=True)
        local_sha = subprocess.check_output([*commands, "rev-parse", "HEAD"], text=True).strip()
        request["revisions"]["finance-lab"] = local_sha
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_stage(request)
        self.assertNotIn("synthetic, unpublished contents", json.dumps(self.run_stage()))

    def test_cli_receipt_matches_every_output_byte(self):
        path = self.root / "request.json"
        path.write_text(json.dumps(self.request))
        stdout, stderr = io.BytesIO(), io.StringIO()
        with patch("sys.argv", ["context", str(path), "design"]), \
             patch("build_context.build", return_value=self.run_stage()), \
             patch("sys.stdout") as output, redirect_stderr(stderr):
            output.buffer = stdout
            main()
        self.assertTrue(stdout.getvalue().endswith(b"\n"))
        self.assertEqual(json.loads(stderr.getvalue())["sha256"], hashlib.sha256(stdout.getvalue()).hexdigest())

    def test_untrusted_fields_and_cross_issue_handoff(self):
        for key, value in [("version", 99), ("paths", ["credentials.txt"]), ("target", "release-operations")]:
            with self.subTest(key=key), self.assertRaises(ValidationError):
                self.run_stage({**self.request, key: value})
        with self.assertRaisesRegex(ValueError, "another issue"):
            self.run_stage({**self.request, "issue": self.request["issue"].replace("/235", "/236")})
        with self.assertRaisesRegex(ValueError, "owner"):
            self.run_stage(stage="qa")
