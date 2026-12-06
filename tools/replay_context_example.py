"""Replay the two-stage public example at its recorded revisions from a clean runner."""

import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path

from build_context import ROOT, build


def main():
    request = json.loads((ROOT / "agent-kit/examples/context-budget.json").read_text())
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        for repo, revision in request["revisions"].items():
            path = root / repo
            subprocess.run(["git", "init", "-q", str(path)], check=True)
            git = ["git", "-C", str(path)]
            subprocess.run([*git, "remote", "add", "origin", f"https://github.com/finance-lab-project/{repo}.git"],
                           check=True)
            subprocess.run([*git, "fetch", "--quiet", "--depth=1", "origin", revision], check=True)
        # Rehearse the recorded snapshots; live intake checks GitHub main twice in the CLI.
        def historical_head(repo):
            return subprocess.check_output(["git", "-C", str(root / repo), "rev-parse", "FETCH_HEAD"],
                                           text=True).strip()
        for stage in ("design", "implement"):
            start = time.monotonic()
            result = build(request, stage, root, historical_head)
            elapsed = round((time.monotonic() - start) * 1000)
            if result != build(request, stage, root, historical_head):
                raise ValueError("Retry changed the context")
            payload = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            print(json.dumps({"issue": request["issue"], "stage": stage, "owner": result["owner"],
                              "next_stage": result["next_stage"], "input_bytes": result["input_bytes"],
                              "elapsed_ms": elapsed, "sha256": hashlib.sha256(payload).hexdigest(),
                              "retry_identical": True}))


if __name__ == "__main__":
    main()
