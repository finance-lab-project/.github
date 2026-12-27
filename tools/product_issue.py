"""Read the public, routing-relevant fields of one owner-selected product issue."""

import http.client
import json
import re

WEB = "https://github.com/finance-lab-project/"
API = "/repos/finance-lab-project/"
ISSUE = re.compile(r"(\.github|finance-lab|backend|frontend|docs|observability|product)/issues/([1-9][0-9]*)")
COMPONENTS = {"backend", "frontend", "docs", "observability", "product", "infrastructure", "go"}


def github(path):
    # No inherited token, Git configuration, proxy or cross-host redirect.
    for attempt in range(2):
        connection = http.client.HTTPSConnection("api.github.com", timeout=20)
        try:
            connection.request("GET", path, headers={"User-Agent": "finance-lab-context"})
            response = connection.getresponse()
            if response.status == 200:
                return json.load(response)
            if attempt == 0 and response.status in (301, 302) and ISSUE.fullmatch(path.removeprefix(API)):
                location = response.getheader("Location", "")
                redirect = re.fullmatch(
                    r"https://api\.github\.com(/(?:repositories/[0-9]+|repos/finance-lab-project/product)"
                    r"/issues/[1-9][0-9]*)", location)
                if redirect:
                    path = redirect[1]
                    continue
            raise ValueError(f"Public issue lookup failed (HTTP {response.status})")
        finally:
            connection.close()


def issue_path(url):
    if not url.startswith(WEB) or not ISSUE.fullmatch(url[len(WEB):]):
        raise ValueError("Expected a public Finance Lab issue")
    return url[len(WEB):]


def checked_issue(data, repositories):
    path = issue_path(data["html_url"])
    if ("pull_request" in data or path.split("/")[0] not in repositories
            or path.split("/")[-1] != str(data["number"])):
        raise ValueError("Unexpected issue destination")
    return data["html_url"]


def dependencies(issue, declared, read):
    summary = issue["issue_dependencies_summary"]
    total = summary["total_blocked_by"]
    urls = set(declared)
    if total:
        blockers = read(f"{API}product/issues/{issue['number']}/dependencies/blocked_by?per_page=100")
        native = {checked_issue(item, {"product", "finance-lab"}) for item in blockers}
        if len(native) != total:
            raise ValueError("Incomplete dependency list")
        urls.update(native)

    # These are the two explicit predecessor conventions used by the backlog.
    # Parent trackers, examples and arbitrary mentions are not blocking edges.
    body = issue["body"] or ""
    for number in re.findall(r"\bContinue after #([1-9][0-9]*)\b", body):
        urls.add(f"{WEB}product/issues/{number}")
    for repo, number in re.findall(
            r"\bUse the design decision from finance-lab-project/(product|finance-lab)#([1-9][0-9]*)\b", body):
        urls.add(f"{WEB}{repo}/issues/{number}")

    accepted = set()
    for url in sorted(urls):
        dependency = read(API + issue_path(url))
        canonical = checked_issue(dependency, {"product", "finance-lab"})
        if (canonical == issue["html_url"] or dependency["state"] != "closed"
                or dependency["state_reason"] != "completed"):
            raise ValueError("A required dependency is not completed")
        accepted.add(canonical)
    return sorted(accepted)


def resolve_issue(request, read=github):
    issue = read(API + issue_path(request["issue"]))
    canonical = checked_issue(issue, {"product"})
    handoff = request["handoff"].split("#")[0]
    if handoff not in (request["issue"], canonical):
        if checked_issue(read(API + issue_path(handoff)), {"product"}) != canonical:
            raise ValueError("Handoff belongs to another issue")
    labels = sorted(label["name"] for label in issue["labels"] if label["name"].startswith("component:"))
    if not labels or any(label.removeprefix("component:") not in COMPONENTS for label in labels):
        raise ValueError("Missing or unsupported component label")
    component = "infrastructure" if request["target"] == ".github" else request["target"]
    if f"component:{component}" not in labels and "component:product" not in labels:
        raise ValueError("Target does not match product issue labels")
    milestone = issue["milestone"]
    return {
        "issue": canonical,
        "milestone": None if milestone is None else {"number": milestone["number"], "title": milestone["title"]},
        "labels": labels,
        "dependencies": dependencies(issue, request["dependencies"], read),
    }
