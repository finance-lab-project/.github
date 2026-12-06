"""Measure repeatable context generation from the two historically pinned Budget stages."""

import hashlib
import json
import time

from build_context import ROOT, build, encode_bundle


def main():
    request = json.loads((ROOT / "agent-kit/examples/context-budget.json").read_text())
    # A historical replay uses the recorded main at intake. All Git inputs are
    # still fetched without credentials from the canonical public repositories.
    def historical_head(repo):
        return request["revisions"][repo]

    for stage in ("design", "implement"):
        start = time.monotonic()
        result = build(request, stage, historical_head)
        elapsed = round((time.monotonic() - start) * 1000)
        payload = encode_bundle(result)
        if payload != encode_bundle(build(request, stage, historical_head)):
            raise ValueError("Retry changed the context")
        print(json.dumps({"issue": request["issue"], "stage": stage, "owner": result["owner"],
                          "next_stage": result["next_stage"], "input_bytes": result["input_bytes"],
                          "elapsed_ms": elapsed, "sha256": hashlib.sha256(payload).hexdigest(),
                          "retry_identical": True}))


if __name__ == "__main__":
    main()
