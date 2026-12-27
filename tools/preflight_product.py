"""Replay both component routes with synthetic issues and fresh public checkouts."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from build_context import ROOT, build, encode_bundle, fetch_public, git
from product_issue import API, WEB


def checkout(directory, repo, revision):
    # Exercise the same checkout without its objects, then recover in a new directory.
    with tempfile.TemporaryDirectory() as empty:
        git(Path(empty), "init", "--quiet", "--template=")
        try:
            git(Path(empty), "checkout", "--detach", revision, stderr=subprocess.PIPE)
        except subprocess.CalledProcessError as error:
            if error.returncode != 128 or revision.encode() not in error.stderr:
                raise
        else:
            raise ValueError("Unexpected checkout without the pinned commit")
    fetch_public(directory, repo, revision, bare=False)
    git(directory, "checkout", "--quiet", "--detach", revision)
    if git(directory, "rev-parse", "HEAD").decode().strip() != revision or git(directory, "status", "--porcelain"):
        raise ValueError(f"Incorrect or dirty {repo} checkout")
    print(f"{repo} verified clean after failed checkout and retry at {revision}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    destination = parser.parse_args().destination.resolve()
    destination.mkdir()
    example = json.loads((ROOT / "agent-kit/examples/context-product.json").read_text())
    # No live claims or mutable backlog data in CI. Use the recorded heads and
    # a synthetic cross-repository task. Git blobs and gitlinks are real.
    path = "product/issues/900001"
    issue = {"html_url": WEB + path, "number": 900001, "body": "",
             "milestone": {"number": 1, "title": "Synthetic"},
             "labels": [{"name": "component:backend"}, {"name": "component:frontend"}],
             "issue_dependencies_summary": {"total_blocked_by": 0}}
    read = {API + path: issue}.__getitem__
    for target in ("backend", "frontend"):
        request = {**example, "issue": WEB + path, "handoff": WEB + path, "dependencies": [],
                   "target": target, "assignments": {"implement": "Synthetic verification"}}
        recorded_head = request["revisions"].__getitem__
        bundle = build(request, "implement", recorded_head, read=read)
        payload = encode_bundle(bundle)
        if payload != encode_bundle(build(request, "implement", recorded_head, read=read)):
            raise ValueError("Retry changed the product context")
        print(json.dumps({"target": target, "input_bytes": bundle["input_bytes"],
                          "sha256": hashlib.sha256(payload).hexdigest(), "retry_identical": True}))
        checkout(destination / target, target, bundle["request"]["revisions"][target])


if __name__ == "__main__":
    main()
