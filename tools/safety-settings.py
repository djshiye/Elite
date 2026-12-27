#!/usr/bin/env python3
"""Safety settings for the eight repositories whose packages Dino's PC signs.

    python3 tools/safety-settings.py            shows what is on; changes nothing
    python3 tools/safety-settings.py --apply    turns on what is missing, then shows the result

What it wants in each repository, and nothing else:
  1. main takes changes through pull requests only, and can't be force-pushed or deleted
  2. release tags (v*) can't be moved or deleted
     (1 and 2 count only where nobody may bypass the rule, the owner included)
  3. private vulnerability reporting is on
  4. secret scanning is on, with push protection

It uses the GitHub login of the `gh` tool on this PC and never sees a token. It only adds: a
setting that is already on, and every other rule, is left as it is. Running it twice is safe.
Each of these can be switched back in the repository's Settings on github.com.
"""
import contextlib
import json
import subprocess
import sys

OWNER = "djshiye"
REPOS = ["Elite", "fedora-glass", "spawn", "trayicons", "clipperino", "wheelguard", "SoundMix", "Everbar"]

PULL_REQUESTS_ONLY = {"type": "pull_request", "parameters": {
    "required_approving_review_count": 0,      # Dino merges his own pull requests
    "dismiss_stale_reviews_on_push": False,
    "require_code_owner_review": False,
    "require_last_push_approval": False,
    "required_review_thread_resolution": False,
}}
MAIN_RULES = [{"type": "deletion"}, {"type": "non_fast_forward"}, PULL_REQUESTS_ONLY]
TAG_RULES = [{"type": "deletion"}, {"type": "non_fast_forward"}, {"type": "update"}]
MAIN, TAGS = "~DEFAULT_BRANCH", "refs/tags/v*"


class Refused(Exception):
    """GitHub, or gh, said no."""


def gh(path, method="GET", body=None):
    """One call to GitHub's API through gh. Returns the answer (None if there is none)."""
    cmd = ["gh", "api", "-X", method, path]
    if body is not None:
        cmd += ["--input", "-"]
    try:
        done = subprocess.run(cmd, input=json.dumps(body) if body is not None else None,
                              capture_output=True, text=True, timeout=60, check=False)
    except FileNotFoundError:
        raise SystemExit("The gh tool is missing. Install it (sudo dnf install gh) and run: gh auth login") from None
    except subprocess.TimeoutExpired:
        raise Refused("GitHub did not answer within a minute") from None
    if done.returncode != 0:
        said = done.stdout.strip() or done.stderr.strip()
        with contextlib.suppress(ValueError, KeyError, TypeError):
            said = json.loads(done.stdout)["message"]
        raise Refused(said.splitlines()[0] if said else "gh failed")
    return json.loads(done.stdout) if done.stdout.strip() else None


def rulesets(repo, target, ref):
    """The active rule sets of this kind that cover the ref and that nobody may bypass, each with its rules.

    A rule set with a list of people or apps who may bypass it does not count, and neither does one
    that GitHub says the person asking may bypass: "on" has to mean on for the owner too.
    """
    found = []
    for short in gh(f"repos/{OWNER}/{repo}/rulesets?per_page=100") or []:
        if short.get("target") != target or short.get("enforcement") != "active":
            continue
        whole = gh(f"repos/{OWNER}/{repo}/rulesets/{short['id']}")
        names = (whole.get("conditions") or {}).get("ref_name") or {}
        if whole.get("bypass_actors") or whole.get("current_user_can_bypass", "never") != "never":
            continue
        if ref in names.get("include", []) and not names.get("exclude"):
            found.append(whole)
    return found


def kinds(sets):
    return {rule["type"] for one in sets for rule in one.get("rules", [])}


def state(repo):
    """What is on in one repository: four answers, True or False."""
    about = gh(f"repos/{OWNER}/{repo}")
    scanning = about.get("security_and_analysis") or {}
    return {
        "main": {"deletion", "non_fast_forward", "pull_request"} <= kinds(rulesets(repo, "branch", MAIN)),
        "tags": {"deletion", "non_fast_forward", "update"} <= kinds(rulesets(repo, "tag", TAGS)),
        "reports": bool(gh(f"repos/{OWNER}/{repo}/private-vulnerability-reporting").get("enabled")),
        "secrets": all((scanning.get(k) or {}).get("status") == "enabled"
                       for k in ("secret_scanning", "secret_scanning_push_protection")),
    }


def protect(repo, target, ref, name, wanted):
    """Add the rules that are missing: to the repository's own rule set for this ref, or in a new one."""
    mine = [s for s in rulesets(repo, target, ref) if s["conditions"]["ref_name"]["include"] == [ref]]
    if not mine:
        gh(f"repos/{OWNER}/{repo}/rulesets", "POST", {
            "name": name, "target": target, "enforcement": "active", "bypass_actors": [],
            "conditions": {"ref_name": {"include": [ref], "exclude": []}}, "rules": wanted})
        return
    old = mine[0]
    have = {rule["type"] for rule in old.get("rules", [])}
    rules = old.get("rules", []) + [rule for rule in wanted if rule["type"] not in have]
    gh(f"repos/{OWNER}/{repo}/rulesets/{old['id']}", "PUT", {
        "name": old["name"], "target": target, "enforcement": "active",
        "bypass_actors": [], "conditions": old["conditions"], "rules": rules})


def apply(repo, now):
    if not now["main"]:
        protect(repo, "branch", MAIN, "Protect main", MAIN_RULES)
    if not now["tags"]:
        protect(repo, "tag", TAGS, "Release tags", TAG_RULES)
    if not now["reports"]:
        gh(f"repos/{OWNER}/{repo}/private-vulnerability-reporting", "PUT")
    if not now["secrets"]:
        gh(f"repos/{OWNER}/{repo}", "PATCH", {"security_and_analysis": {
            "secret_scanning": {"status": "enabled"},
            "secret_scanning_push_protection": {"status": "enabled"}}})


def main(argv):
    if argv not in ([], ["--apply"]):
        raise SystemExit(__doc__)
    try:
        who = gh("user")["login"]
    except Refused as no:
        raise SystemExit(f"gh is not signed in to GitHub ({no}). Run: gh auth login") from None
    print(f"Signed in to GitHub as {who}." + ("" if argv else "  Only looking: nothing is changed."))
    heads = ("main: pull requests only", "tags can't move", "private reports", "secret scanning")
    print(f"\n{'':14}" + "".join(f"{h:<26}" for h in heads))
    all_on = True
    for repo in REPOS:
        try:
            now = state(repo)
            changed = bool(argv) and not all(now.values())
            if changed:
                apply(repo, now)
                now = state(repo)      # read it back: the table shows what GitHub says, not what was sent
            cells = "".join(f"{('on' if on else 'OFF'):<26}" for on in now.values())
            print(f"{repo:<14}{cells}" + ("  (changed now)" if changed else ""))
            all_on = all_on and all(now.values())
        except Refused as no:
            print(f"{repo:<14}could not be finished: {no}")
            all_on = False
    if all_on:
        print("\nAll four are on in all eight repositories.")
        return 0
    print("\nNot everything is on." + ("" if argv else "  To turn the rest on: python3 "
                                         + sys.argv[0] + " --apply"))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
