"""What the model is asked about a release and how its answer is used. All releases here are SYNTHETIC."""
import gzip
import json
import os
import sys
from pathlib import Path

import pytest

from autopoiesis.research import releases

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import read_releases

GOOD = {releases.QUOTE: "raises its outlook", "guidance": "raised", "demand": "stronger", "one_off": "none in the text", "tone": "very positive", "words_match_numbers": "yes"}


def test_the_excerpt_keeps_the_headline_and_the_forecast_and_drops_the_rest():
    body = ("<html><p>Contact: press office</p><p>Acme Reports Record Quarter</p>" + "<p>Sales rose at every site. </p>" * 80
            + "<table>" + "<tr><td>1</td><td>2,345</td></tr>" * 50 + "</table><p>The company raises its full-year 2024 outlook to $3.</p>"
            + "<p>Forward-looking statements: the company expects risks.</p></html>")
    got = releases.excerpt(body)
    assert "Acme Reports Record Quarter" in got and "raises its full-year 2024 outlook to $3." in got
    assert "2,345" not in got and "Forward-looking" not in got and len(got) <= releases.START + releases.OUTLOOK + 5


@pytest.mark.parametrize("text", ["", "[]", "not json", json.dumps({**GOOD, "tone": "buy"}), json.dumps({**GOOD, "extra": 1}), json.dumps({"tone": "neutral"})])
def test_an_answer_in_other_words_is_dropped(text):
    assert releases.answer(text) is None


def test_a_picture_is_not_text():
    assert releases.excerpt("<p>" + "7 Y*9!([@#&$1]" * 200 + "</p>") == ""


def test_the_score_follows_the_fixed_table():
    assert releases.score(releases.answer(json.dumps(GOOD))) == 3.0
    assert releases.score({**GOOD, "one_off": "large gain", "words_match_numbers": "words are better than the numbers"}) == 2.0
    assert releases.score({"guidance": "unchanged", "demand": "mixed", "one_off": "none in the text", "tone": "neutral", "words_match_numbers": "yes"}) == 0.0


def test_the_question_never_mentions_the_share_price():
    assert not any(w in releases.QUESTION.lower() for w in ("stock", "share", "price", "return", "buy"))


def test_only_a_model_on_this_machine_is_asked(monkeypatch, tmp_path):
    monkeypatch.setattr(read_releases.requests, "get", lambda *a, **k: pytest.fail("a request was made"))
    with pytest.raises(SystemExit, match="on this machine"):
        read_releases.main(["--server", "http://example.com:11434", "--replay", str(tmp_path)])


def test_reading_goes_on_where_it_stopped_and_only_the_owner_may_read_the_answers(monkeypatch, tmp_path):
    folder = tmp_path / "sec-releases"
    folder.mkdir()
    (folder / "index.json").write_text(json.dumps([[1, "a", "2024-01-02", "x"], [1, "b", "2024-01-03", "x"]]))
    for name in "ab":
        (folder / f"{name}.html.gz").write_bytes(gzip.compress(b"<p>Acme Reports Record Quarter. The company raises its outlook.</p>"))

    class Reply:
        def __init__(self, body):
            self.json, self.raise_for_status = (lambda: body), (lambda: None)

    asked = []
    monkeypatch.setattr(read_releases.requests, "get", lambda *a, **k: Reply({"models": [{"name": read_releases.MODEL, "digest": "d"}]}))
    monkeypatch.setattr(read_releases.requests, "post", lambda *a, **k: asked.append(1) or Reply({"message": {"content": json.dumps(GOOD)}}))
    old = os.umask(0o022)
    try:
        read_releases.main(["--replay", str(tmp_path), "--limit", "1"])
        read_releases.main(["--replay", str(tmp_path)])
    finally:
        os.umask(old)
    (out,) = (tmp_path / "sec-releases-read").iterdir()
    assert len(asked) == 2 and {json.loads(line)["adsh"] for line in out.read_text().splitlines()} == {"a", "b"}
    assert out.stat().st_mode & 0o077 == 0
