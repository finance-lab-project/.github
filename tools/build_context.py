"""Build a bounded context from pinned public Finance Lab Git objects."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import tempfile
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError

from product_issue import github, resolve_issue

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "agent-kit/context-request.schema.json").read_text())
TRACKS = {
    "budget-ui": ("frontend", {"frontend": ["AGENTS.md", "fixtures/groceries-2027-03.json"],
                               "finance-lab": ["docs/design/financial-workspaces/budget-monthly-r1/manifest.json"]}),
    "budget-api": ("backend", {"backend": ["AGENTS.md", "contracts/openapi/budget-income.yml"],
                               "frontend": ["fixtures/groceries-2027-03.json"]}),
    "handbook": ("docs", {"docs": ["README.md"]}),
    "monitoring": ("observability", {"observability": ["AGENTS.md", "ops/monitoring/README.md"]}),
    "governance": (".github", {".github": ["agent-kit/README.md"]}),
}
ROLE = {"design": "designer", "implement": "implementer", "review": "reviewer", "qa": "qa"}
MAX_BYTES = 48 * 1024
GITLINKS = ("backend", "frontend", "docs", "observability")
CATALOG_PIN = ".github/finance-lab-agents.rev"


def git(directory, *arguments, stderr=None):
    # These directories are newly created for this invocation. Do not inherit
    # credentials, alternate objects, URL rewrites or user/system Git configuration.
    env = {"PATH": os.environ["PATH"], "HOME": str(directory), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CEILING_DIRECTORIES": str(directory.parent), "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "https"}
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(directory),
                                    "-c", "credential.helper=", "-c", "http.followRedirects=false",
                                    *arguments], env=env, timeout=60, stderr=stderr)


def public_url(repo):
    return f"https://github.com/finance-lab-project/{repo}.git"


def fetch_public(directory, repo, revision, *, bare=True):
    directory.mkdir()
    git(directory, "init", "--quiet", "--template=", *(["--bare"] if bare else []))
    git(directory, "fetch", "--quiet", "--no-tags", "--depth=1", public_url(repo), revision)
    if git(directory, "rev-parse", "FETCH_HEAD").decode().strip() != revision:
        raise ValueError(f"Public object mismatch for {repo}")


def product_pins(pins, directory, fetch):
    revision = pins["product"]
    fetch(directory, "product", revision)
    if git(directory, "cat-file", "-t", revision).strip() != b"commit":
        raise ValueError("Expected a product commit")
    links = {}
    for entry in git(directory, "ls-tree", revision, "--", *GITLINKS).decode().splitlines():
        mode, kind, oid, name = entry.split()
        if (mode, kind) != ("160000", "commit"):
            raise ValueError(f"Expected a gitlink for {name}")
        if pins.get(name, oid) != oid:
            raise ValueError(f"Stale {name} pin, refresh the handoff")
        links[name] = oid
    if set(links) != set(GITLINKS):
        raise ValueError("Missing product gitlink")
    return {**pins, **links}


def build(request, stage, head, fetch=fetch_public, read=github):
    Draft202012Validator(SCHEMA).validate(request)
    target = request["target"]
    product = request["version"] == 3
    if not product and "/product/issues/" in request["issue"]:
        raise ValueError("Product issues require a version 3 request")
    if stage not in request["assignments"]:
        raise ValueError("A stage owner is required")
    route = ["design", "implement", "review", "qa"] if target == "frontend" else ["implement", "review", "qa"]
    if stage not in route:
        raise ValueError("Stage does not match the target")
    track, sources = next((track, sources) for track, (repo, sources) in TRACKS.items() if repo == target)
    resources = {repo: paths.copy() for repo, paths in sources.items()}
    if product and target == "frontend":
        # Current UI inputs come from the accepted product, not the archived design.
        del resources["finance-lab"]
        resources["backend"] = ["contracts/openapi/budget-categories.yml"]
    if product and target != ".github":
        resources[target].append(CATALOG_PIN)
    resources.setdefault(".github", []).extend([
        "agent-kit/instructions.md",
        f"agents/finance-{ROLE[stage]}.agent.md",
        f"skills/finance-{'review' if stage in ('review', 'qa') else 'handoff'}/SKILL.md",
    ])
    metadata = resolve_issue(request, read) if product else {}
    issue = metadata.get("issue", request["issue"])
    handoff, separator, comment = request["handoff"].partition("#")
    if not product and handoff != issue:
        raise ValueError("Handoff belongs to another issue")
    pins = request["revisions"]
    if not product and set(pins) != set(resources):
        raise ValueError("Supply one revision per required repository")

    def check_head(repo):
        if head(repo) != pins[repo]:
            raise ValueError(f"Stale {repo} base, refresh the handoff")

    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        if product:
            check_head("product")
            pins = product_pins(pins, root / "product", fetch)
        check_head(target)
        inputs, size = read_public_inputs(resources, pins, root, fetch, target if product else None)
    if product:
        if resolve_issue(request, read) != metadata:
            raise ValueError("Product issue changed during collection")
        check_head("product")
        request = {**request, "issue": issue, "handoff": issue + separator + comment,
                   "revisions": pins, "dependencies": metadata["dependencies"]}
    check_head(target)
    index = route.index(stage)
    return {**metadata, "request": request, "track": track, "stage": stage, "owner": request["assignments"][stage],
            "next_stage": route[index + 1] if index + 1 < len(route) else "coordinator",
            "inputs": inputs, "input_bytes": size}


def read_public_inputs(resources, pins, checkouts, fetch, first=None):
    inputs = []
    size = 0
    # Verify a product target's catalog pin before fetching governance content.
    for repo in sorted(resources, key=lambda name: (name != first, name)):
        directory = checkouts / repo
        revision = pins[repo]
        fetch(directory, repo, revision)
        if git(directory, "cat-file", "-t", revision).strip() != b"commit":
            raise ValueError(f"Expected a commit in {repo}")
        for path in resources[repo]:
            entry = git(directory, "ls-tree", revision, "--", path).decode().strip()
            if not entry or entry.split("\t", 1)[1] != path:
                raise ValueError(f"Missing pinned input {repo}/{path}")
            mode, kind, oid = entry.split("\t", 1)[0].split()
            if kind != "blob" or mode not in ("100644", "100755"):
                raise ValueError(f"Expected a regular file for {repo}/{path}")
            length = int(git(directory, "cat-file", "-s", oid))
            if size + length > MAX_BYTES:
                raise ValueError("Context exceeds its byte budget")
            data = git(directory, "cat-file", "blob", oid)
            digest = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
            if len(data) != length or digest != oid:
                raise ValueError(f"Invalid Git object for {repo}/{path}")
            if path == CATALOG_PIN and data.decode().strip() != pins[".github"]:
                raise ValueError("Stale governance pin, refresh the handoff")
            size += length
            inputs.append({"repository": repo, "revision": revision, "path": path,
                           "blob": oid, "content": data.decode("utf-8")})
    return inputs, size


def live_head(repository):
    with tempfile.TemporaryDirectory() as temp:
        line = git(Path(temp), "ls-remote", "--exit-code", public_url(repository), "refs/heads/main")
    return line.decode().split()[0]


def encode_bundle(bundle):
    return (json.dumps(bundle, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("stage", choices=ROLE)
    args = parser.parse_args()
    start = time.monotonic()
    bundle = build(json.loads(args.request.read_text()), args.stage, live_head)
    payload = encode_bundle(bundle)
    print(json.dumps({"sha256": hashlib.sha256(payload).hexdigest(), "input_bytes": bundle["input_bytes"],
                      "elapsed_ms": round((time.monotonic() - start) * 1000)}), file=sys.stderr)
    sys.stdout.buffer.write(payload)


if __name__ == "__main__":
    try:
        main()
    except (ValidationError, KeyError, TypeError, json.JSONDecodeError):
        sys.exit("Invalid context request or incomplete public issue metadata")
    except ValueError as error:
        sys.exit(str(error))
