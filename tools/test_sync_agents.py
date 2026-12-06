import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


class CatalogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "governance"
        self.target = Path(tmp.name) / "consumer"
        for repo in [self.source, self.target]:
            repo.mkdir()
            git(repo, "init", "-q")
        for directory in ["agents", "skills", "agent-kit", "tools"]:
            shutil.copytree(ROOT / directory, self.source / directory, ignore=shutil.ignore_patterns("__pycache__"))
        self.local = self.target / "AGENTS.md"
        self.local.write_text("# Domain-specific guidance\n")
        self.v1 = self.commit()

    def commit(self):
        git(self.source, "add", ".")
        git(self.source, "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "catalog")
        return git(self.source, "rev-parse", "HEAD")

    def sync(self, *args, status=0):
        proc = subprocess.run([sys.executable, str(self.source / "tools/sync_agents.py"),
                               str(self.target), *args], capture_output=True, text=True)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)

    def test_discovery_and_idempotence(self):
        self.sync("--check", status=1)
        self.assertFalse((self.target / ".github").exists())
        self.sync()
        for skill in (self.source / "skills").glob("*/SKILL.md"):
            name = skill.parent.name
            self.assertRegex(skill.read_text(), rf"\A---\nname: {re.escape(name)}\ndescription: [^\n]+\n---\n")
            self.assertEqual((self.target / ".agents/skills" / name / "SKILL.md").read_bytes(), skill.read_bytes())
        for role in (self.source / "agents").glob("*.agent.md"):
            self.assertRegex(role.read_text(), r"\A---\nname: [^\n]+\ndescription: [^\n]+\n")
            self.assertEqual((self.target / ".github/agents" / role.name).read_bytes(), role.read_bytes())
        self.assertEqual((self.target / ".github/copilot-instructions.md").read_bytes(),
                         (self.source / "agent-kit/instructions.md").read_bytes())
        self.sync("--check")

    def test_upgrade_rollback_and_local_ownership(self):
        self.sync()
        local_skill = self.target / ".agents/skills/budget-example/SKILL.md"
        local_skill.parent.mkdir()
        local_skill.write_text("Local skill\n")
        role = Path("agents/finance-analyst.agent.md")
        (self.source / role).unlink()
        v2 = self.commit()
        self.sync("--revision", v2)
        self.assertFalse((self.target / ".github" / role).exists())
        self.sync("--revision", self.v1)
        self.assertTrue((self.target / ".github" / role).is_file())
        self.assertEqual(local_skill.read_text(), "Local skill\n")
        self.assertEqual(self.local.read_text(), "# Domain-specific guidance\n")
        self.sync("--revision", self.v1, "--check")

    def test_upgrade_preserves_local_deletion_and_entire_previous_revision(self):
        self.sync()
        deleted = self.target / ".github/agents/finance-analyst.agent.md"
        deleted.unlink()
        source_skill = self.source / "skills/finance-handoff/SKILL.md"
        installed_skill = self.target / ".agents/skills/finance-handoff/SKILL.md"
        original = installed_skill.read_bytes()
        source_skill.write_bytes(original + b"\nUpdated upstream\n")
        revision = self.commit()

        for mode in (["--check"], []):
            with self.subTest(mode=mode):
                self.sync("--revision", revision, *mode, status=2)
                self.assertFalse(deleted.exists())
                self.assertEqual(installed_skill.read_bytes(), original)
                self.assertEqual((self.target / ".github/finance-lab-agents.rev").read_text().strip(), self.v1)

    def test_foreign_content_and_symlinks_are_preserved(self):
        file = self.target / ".github/copilot-instructions.md"
        file.parent.mkdir()
        file.write_text("Local instructions")
        self.sync(status=2)
        self.assertEqual(file.read_text(), "Local instructions")
        self.assertFalse((self.target / ".agents").exists())
        file.unlink()
        (self.target / ".agents").symlink_to(self.source, target_is_directory=True)
        self.sync(status=2)
        self.assertFalse((self.target / ".github/finance-lab-agents.rev").exists())


if __name__ == "__main__":
    unittest.main()
