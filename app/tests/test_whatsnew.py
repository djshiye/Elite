"""What's new: release notes as plain text, from answers nobody vouches for (bridge/whatsnew.py). No network."""

from __future__ import annotations

import urllib.error
import urllib.request

import pytest

from elite_app.bridge import whatsnew

GITHUB = "https://github.com/djshiye/spawn"
API = "https://api.github.com/repos/djshiye/spawn"


def rel(tag, body="", **more):
    return {"tag_name": tag, "body": body, "published_at": "2026-12-19T10:00:00Z", **more}


def server(answers):
    asked = []

    def fetch(url):
        asked.append(url)
        a = answers[url]
        if isinstance(a, Exception):
            raise a
        return a
    fetch.asked = asked
    return fetch


def texts(release):
    return [b["text"] for b in release["blocks"]]


def test_markdown_becomes_plain_text():
    out = whatsnew.blocks("## New\n- **Pin** [apps](https://x.example)\n  to the top\n1. `code` <b>bold</b>\n\n"
                          "A line\nthat goes on.\n\n<!-- hidden -->\n```\nrm -rf /\n```\n## Nothing under this\n")
    assert out == [{"kind": "heading", "text": "New"}, {"kind": "item", "text": "Pin apps to the top"},
                   {"kind": "item", "text": "code bold"}, {"kind": "text", "text": "A line that goes on."}]


def test_long_and_odd_text_is_capped():
    out = whatsnew.blocks("\n".join(f"- item {i}" for i in range(500)))
    assert len(out) == whatsnew.MAX_BLOCKS
    assert len(whatsnew.blocks("x" * 5000)[0]["text"]) == whatsnew.MAX_LINE
    assert whatsnew.blocks("a\u202eb\x07") == [{"kind": "text", "text": "ab"}]


def test_an_update_shows_only_what_it_brings():
    fetch = server({f"{API}/releases?per_page=20": [rel(f"v1.{n}.0", f"- change {n}") for n in (10, 9, 8, 7)]})
    out = whatsnew.notes(GITHUB, installed="1.8", available="1.9.0", fetch=fetch)
    assert [(r["version"], r["isNew"], texts(r)) for r in out] == [("1.9.0", True, ["change 9"])]
    out = whatsnew.notes(GITHUB, installed="1.8.0", fetch=fetch)
    assert [r["version"] for r in out] == ["1.10.0", "1.9.0", "1.8.0", "1.7.0"] and not any(r["isNew"] for r in out)
    assert out[0]["date"] == "19 December 2026"


def test_drafts_previews_and_odd_tags_are_left_out():
    fetch = server({f"{API}/releases?per_page=20": [
        rel("v2", "- a", draft=True), rel("v3", "- b", prerelease=True), rel("../x", "- c"), "junk", rel("v1", "- d")]})
    assert [r["version"] for r in whatsnew.notes(GITHUB, fetch=fetch)] == ["1"]


def test_a_release_with_only_install_steps_gets_its_changes():
    commits = [{"commit": {"message": "Release 1.1.0"}}, {"commit": {"message": "Spawn 1.1.0: search as you type (#12)\n\nlong"}},
               {"commit": {"message": "CI: faster"}}, {"commit": None}, 5]
    fetch = server({f"{API}/releases?per_page=20": [rel("v1.1.0", "## How to install on Fedora\n"), rel("v1.0.0", "- first")],
                    f"{API}/compare/v1.0.0...v1.1.0": {"commits": commits}})
    out = whatsnew.notes(GITHUB, fetch=fetch)
    assert texts(out[0]) == ["Search as you type"] and texts(out[1]) == ["first"]


def test_a_failed_change_list_still_names_the_release():
    fetch = server({f"{API}/releases?per_page=20": [rel("v1.1"), rel("v1.0", "- first")],
                    f"{API}/compare/v1.0...v1.1": urllib.error.URLError("gone")})
    assert texts(whatsnew.notes(GITHUB, fetch=fetch)[0])[0].startswith("Small changes")


def test_gnome_gitlab():
    page = "https://gitlab.gnome.org/jrahmatzadeh/just-perfection"
    api = "https://gitlab.gnome.org/api/v4/projects/jrahmatzadeh%2Fjust-perfection/releases?per_page=20"
    fetch = server({api: [{"tag_name": "35", "description": "- works on 51", "released_at": "2026-10-01T00:00:00Z"}]})
    assert texts(whatsnew.notes(page, fetch=fetch)[0]) == ["works on 51"]
    assert whatsnew.releases_page(page) == page + "/-/releases"


@pytest.mark.parametrize("answer, says", [
    (urllib.error.HTTPError("u", 403, "", {}, None), "too many requests"),
    (urllib.error.HTTPError("u", 404, "", {}, None), "no release notes"),
    (urllib.error.HTTPError("u", 500, "", {}, None), "isn’t working"),
    (urllib.error.URLError("no route"), "Check your connection"),
    (TimeoutError(), "Check your connection"),
    ({"message": "?"}, "doesn’t understand"),
    ([], "no release notes yet"),
])
def test_what_goes_wrong_is_a_sentence(answer, says):
    with pytest.raises(whatsnew.NotesError, match=says):
        whatsnew.notes(GITHUB, fetch=server({f"{API}/releases?per_page=20": answer}))


@pytest.mark.parametrize("page", ["", "http://github.com/a/b", "https://evil.example/a/b", "https://github.com/a",
                                  "https://github.com/a/b/../../c", "https://github.com@evil.example/a/b", "file:///etc/passwd"])
def test_only_the_two_known_sites(page):
    fetch = server({})
    with pytest.raises(whatsnew.NotesError):
        whatsnew.notes(page, fetch=fetch)
    assert fetch.asked == []


def test_redirects_stay_on_the_site():
    h, req = whatsnew._NoRedirectAway(), urllib.request.Request(f"{API}/releases")
    ok = h.redirect_request(req, None, 301, "", {}, "https://api.github.com/repositories/1/releases")
    assert ok.full_url.endswith("/repositories/1/releases")
    for to in ("https://evil.example/", "http://api.github.com/x"):
        with pytest.raises(urllib.error.URLError):
            h.redirect_request(req, None, 301, "", {}, to)
