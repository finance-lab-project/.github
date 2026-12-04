"""Install or check the Finance Lab agent files from a committed governance revision."""

import argparse
import re
import subprocess
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1]
PIN = Path(".github/finance-lab-agents.rev")
INSTRUCTIONS = Path(".github/copilot-instructions.md")


def git(*args):
    return subprocess.check_output(["git", "-C", str(SOURCE), *args])


def committed_files(revision):
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError(f"Expected a full governance commit SHA, got {revision!r}")
    git("cat-file", "-e", f"{revision}^{{commit}}")
    names = git("ls-tree", "-r", "--name-only", revision, "--", "agents", "skills").decode().splitlines()
    mapping = {INSTRUCTIONS: "agent-kit/instructions.md"}
    for name in names:
        if re.fullmatch(r"agents/finance-[a-z0-9-]+\.agent\.md", name):
            mapping[Path(".github", name)] = name
        elif re.fullmatch(r"skills/finance-[a-z0-9-]+/SKILL\.md", name):
            mapping[Path(".agents", name)] = name
        else:
            raise ValueError(f"Unsupported catalog entry {name!r}. Extend the file mapping first.")
    return {path: git("show", f"{revision}:{name}") for path, name in mapping.items()}


def current_file(root, relative):
    file = root / relative
    if file.is_symlink() or file.resolve() != file:
        raise ValueError(f"Refusing a symbolic link at {relative}")
    return file.read_bytes() if file.exists() else None


def sync(target, revision, check):
    target = target.resolve(strict=True)
    if target == SOURCE or not (target / ".git").exists():
        raise ValueError("Select the root of a separate consumer Git checkout")
    previous = current_file(target, PIN)
    old = committed_files(previous.decode().strip()) if previous else {}
    new = committed_files(revision)
    # Inspect the complete change before writing. Foreign files and local edits are preserved.
    changes = {}
    for path in sorted(old.keys() | new.keys()):
        actual = current_file(target, path)
        expected = new.get(path)
        if actual == expected:
            continue
        if actual is not None and actual != old.get(path):
            raise ValueError(f"Local content differs at {path}. Reconcile it before updating.")
        changes[path] = expected
    pin_value = (revision + "\n").encode()
    if previous != pin_value:
        changes[PIN] = pin_value
    for path, value in changes.items():
        print(path)
        if check:
            continue
        file = target / path
        if value is None:
            file.unlink(missing_ok=True)
        else:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(value)
    return 1 if check and changes else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path, help="consumer repository root")
    parser.add_argument("--revision", help="full governance commit SHA (default: current governance HEAD)")
    parser.add_argument("--check", action="store_true", help="report differences without writing")
    args = parser.parse_args()
    try:
        revision = args.revision or git("rev-parse", "HEAD").decode().strip()
        raise SystemExit(sync(args.target, revision, args.check))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"{error}\n")
