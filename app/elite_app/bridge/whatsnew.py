"""What's new: each module's release notes, read from its project page when the person asks for them.

Nothing is fetched until What's new is opened, and nothing about the person or the computer is sent: a
plain https request to the project's own releases on GitHub or GitLab, whose address comes from Elite's
module list (never from what a server answered). Answers are untrusted text: size-capped, turned into
plain paragraphs and bullets here, and drawn as plain text, never as HTML or links.

A release without notes of its own (only "How to install…") gets the titles of the changes that went
into it instead.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

MAX_BYTES = 2 * 1024 * 1024
TIMEOUT_S = 12
MAX_RELEASES = 5              # the newest, or all the ones an update brings, up to this many
MAX_BLOCKS = 40               # per release
MAX_LINE = 600
MAX_COMPARES = 3              # change lists asked for in one go (GitHub allows 60 requests an hour)
REPO = re.compile(r"^https://(github\.com|gitlab\.gnome\.org)/([A-Za-z0-9][\w.-]{0,63}/[A-Za-z0-9_.][\w.-]{0,99})/?$")
TAG = re.compile(r"^[A-Za-z0-9][\w.+-]{0,63}$")
# Sentences the release pages of Dino's modules carry for people who download by hand.
BOILERPLATE = re.compile(r"^(how to install on|install on fedora|after that, your normal system update|full changelog)", re.I)
# "Release 1.8.3: list the libraries…", "Elite 0.2.2: run the login setup": the words after the version.
VERSIONED = re.compile(r"^(?:release|[A-Z][\w-]*(?: [A-Z][\w-]*)?)\s+v?\d+(?:\.\d+)+\s*:\s*(?=\S)", re.I)
# Changes nobody but the project's own developer would notice.
INTERNAL = re.compile(r"^(merge\b|bump\b|release\b|ci\b|docs?\b|publish\b|signer\b|tests?\b|readme\b|chore\b|lint\b|typo\b)", re.I)


class NotesError(RuntimeError):
    """Why the notes can't be shown, as a sentence."""


class _NoRedirectAway(urllib.request.HTTPRedirectHandler):
    """A renamed project redirects within its own site; anywhere else is refused."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        a, b = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if b.scheme != "https" or b.netloc != a.netloc:
            raise urllib.error.URLError("redirected to another site")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Elite", "Accept": "application/json"})
    opener = urllib.request.build_opener(_NoRedirectAway())
    with opener.open(req, timeout=TIMEOUT_S) as res:
        data = res.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("too big")
    return json.loads(data.decode("utf-8"))


def repository(homepage: str) -> tuple[str, str] | None:
    m = REPO.match(homepage or "")
    return (m.group(1), m.group(2)) if m else None


def releases_page(homepage: str) -> str:
    """Where the person can read them in the browser."""
    r = repository(homepage)
    if r is None:
        return homepage or ""
    return f"https://{r[0]}/{r[1]}/" + ("releases" if r[0] == "github.com" else "-/releases")


def version(tag: str) -> str:
    """2.1.0 from v2.1.0."""
    return tag[1:] if re.match(r"^[vV]\d", tag) else tag


def _key(v: str) -> tuple[int, ...] | None:
    m = re.match(r"^\d+(?:\.\d+)*", version(v))
    if not m:
        return None
    parts = [int(x) for x in m.group(0).split(".")]
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _clean(text: str) -> str:
    """One line of Markdown as plain text."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)                    # pictures
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)                # links keep their words
    text = re.sub(r"<(https?://[^>]+)>", r"\1", text)
    text = re.sub(r"</?[A-Za-z][^>]*>", "", text)                       # HTML
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), text)
    text = re.sub(r"(?<![\w*])\*([^*\s][^*]*)\*(?![\w*])", r"\1", text)
    text = re.sub(r"`+([^`]*)`+", r"\1", text)
    text = re.sub(r"\\([\\`*_{}\[\]()#+.!-])", r"\1", text)
    text = "".join(ch for ch in " ".join(text.split()) if ch.isprintable())
    return text if len(text) <= MAX_LINE else text[:MAX_LINE - 1].rstrip() + "…"


def blocks(body: str) -> list[dict]:
    """Release notes in Markdown as [{"kind": "heading" | "item" | "text", "text"}], plain text only."""
    out: list[dict] = []
    kind, buf, fenced = "", [], False

    def flush():
        nonlocal kind, buf
        text = _clean(" ".join(buf))
        if text and not BOILERPLATE.match(text):
            out.append({"kind": kind or "text", "text": text})
        kind, buf = "", []
    body = re.sub(r"<!--.*?-->", "", (body or "")[:200_000], flags=re.S)
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("```"):
            flush()
            fenced = not fenced
            continue
        if fenced or not s or re.fullmatch(r"[-*_=]{3,}", s):
            flush()
            continue
        if h := re.match(r"^#{1,6}\s+(.*?)#*$", s):
            flush()
            kind, buf = "heading", [h.group(1)]
            flush()
        elif b := re.match(r"^(?:[-*+]|\d{1,3}[.)])\s+(.*)$", s):
            flush()
            kind, buf = "item", [re.sub(r"^\[[ xX]\]\s+", "", b.group(1))]
        else:
            buf.append(s)
        if len(out) >= MAX_BLOCKS:
            break
    flush()
    # A heading with nothing under it says nothing.
    kept = [b for i, b in enumerate(out[:MAX_BLOCKS])
            if b["kind"] != "heading" or (i + 1 < len(out) and out[i + 1]["kind"] != "heading")]
    return kept


def _changes(payload) -> list[dict]:
    """The titles of the changes between two releases, newest first, without the project's own chores."""
    commits = payload.get("commits") if isinstance(payload, dict) else None
    out, seen = [], set()
    for c in reversed(commits if isinstance(commits, list) else []):
        if not isinstance(c, dict):
            continue
        commit = c.get("commit")
        msg = (commit.get("message") if isinstance(commit, dict) else None) or c.get("title") or ""
        title = _clean(re.sub(r"\s*\(#\d+\)\s*$", "", str(msg).split("\n")[0]))
        if short := VERSIONED.sub("", title):
            title = short[0].upper() + short[1:]
        if title and not INTERNAL.match(title) and title.lower() not in seen:
            seen.add(title.lower())
            out.append({"kind": "item", "text": title})
    return out[:12]


def _date(text) -> str:
    try:
        d = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return ""
    return f"{d.day} {d:%B %Y}"


def _why(err: Exception) -> str:
    if isinstance(err, urllib.error.HTTPError):
        if err.code in (403, 429):
            return "The project’s page has had too many requests from your network. Try again in an hour."
        if err.code == 404:
            return "This project has no release notes."
        return "The project’s page isn’t working right now. Try again later."
    if isinstance(err, (urllib.error.URLError, TimeoutError, OSError)):
        return "Elite couldn’t reach the project’s page. Check your connection and try again."
    return "The project’s page gave an answer Elite doesn’t understand."


def notes(homepage: str, *, installed: str = "", available: str = "", fetch=_fetch) -> list[dict]:
    """The releases to show, newest first: [{"version", "date", "blocks", "isNew"}]. With an update waiting
    (available), only what it brings: the releases after installed, up to it. Otherwise the newest few.
    Raises NotesError. Waits on the network: call it off the UI thread."""
    repo = repository(homepage)
    if repo is None:
        raise NotesError("This project has no release notes Elite can read.")
    host, path = repo
    github = host == "github.com"
    api = (f"https://api.github.com/repos/{path}" if github
           else f"https://{host}/api/v4/projects/{urllib.parse.quote(path, safe='')}")
    try:
        data = fetch(f"{api}/releases?per_page=20")
        if not isinstance(data, list):
            raise ValueError("not a list")
    except Exception as err:  # noqa: BLE001 - said in the sheet as a sentence
        raise NotesError(_why(err)) from err
    rels = []
    for r in data:
        if not isinstance(r, dict) or r.get("draft") or r.get("prerelease") or r.get("upcoming_release"):
            continue
        tag = r.get("tag_name")
        if isinstance(tag, str) and TAG.match(tag):
            body = r.get("body") if github else r.get("description")
            rels.append({"tag": tag, "body": body if isinstance(body, str) else "",
                         "date": _date(r.get("published_at") if github else r.get("released_at"))})
    if not rels:
        raise NotesError("This project has no release notes yet.")
    lo, hi = _key(installed), _key(available)
    new = [r for r in rels if lo is not None and (k := _key(r["tag"])) is not None and k > lo and (hi is None or k <= hi)] \
        if hi is not None else []
    shown = (new or rels)[:MAX_RELEASES]
    out, asked = [], 0
    for r in shown:
        found = blocks(r["body"])
        if not found and asked < MAX_COMPARES:
            i = rels.index(r)
            if i + 1 < len(rels):
                asked += 1
                a, b = rels[i + 1]["tag"], r["tag"]
                url = f"{api}/compare/{a}...{b}" if github else f"{api}/repository/compare?from={a}&to={b}"
                try:
                    found = _changes(fetch(url))
                except Exception:  # noqa: BLE001 - the release is still named, without its changes
                    found = []
        out.append({"version": version(r["tag"]), "date": r["date"], "isNew": r in new,
                    "blocks": found or [{"kind": "text", "text": "Small changes under the hood. No notes were written for "
                                                                 "this version."}]})
    return out
