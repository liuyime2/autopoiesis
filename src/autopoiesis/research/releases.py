"""What a language model on this machine is asked about an earnings release, and what is done with its answer. Research only.

The model is asked for facts that are in the text, never for a price, a forecast or an opinion of the share. It answers in fixed
words; any other answer is dropped. A model remembers what it was trained on, so its answers are tested only on releases from after
its training ended.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from autopoiesis.research import filings

CHOICES = {
    "guidance": ("raised", "lowered or withdrawn", "unchanged", "given for the first time", "none in the text"),
    "demand": ("stronger", "weaker", "mixed", "none in the text"),
    "one_off": ("large gain", "large cost", "none in the text"),
    "tone": ("very negative", "negative", "neutral", "positive", "very positive"),
    "words_match_numbers": ("yes", "words are better than the numbers", "words are worse than the numbers"),
}
QUOTE = "sentence_about_guidance"  # copied first: without it the model called a stated increase "not mentioned"
SCHEMA = {"type": "object", "required": [QUOTE, *CHOICES],
          "properties": {QUOTE: {"type": "string", "maxLength": 160}, **{k: {"type": "string", "enum": list(v)} for k, v in CHOICES.items()}}}
QUESTION = (
    "You read a company's earnings release and report what it says, in JSON. Do not guess and do not judge the company.\n"
    f"1. {QUOTE}: copy the words that say what the company now expects for the coming quarter or year (guidance, outlook, forecast). "
    'Write "none" only if there are none.\n'
    '2. guidance: "raised" if those words say increases, raises, raised, higher than before; "lowered or withdrawn" if they say lowers, reduces, '
    'cuts, withdraws; "unchanged" if they say reaffirms, maintains, still expects; "given for the first time" if a figure is given and nothing is '
    "said about an earlier one.\n"
    "3. demand: how customers' demand, orders or volumes are described.\n"
    "4. one_off: a large gain or cost that will not come again, such as an impairment or a sale of a business.\n"
    "5. tone: the tone of management's own words.\n"
    "6. words_match_numbers: whether management's words fit the figures.\n\nRELEASE:\n"
)
START, OUTLOOK = 1100, 1300  # characters: together with the question about 800 tokens
_LOOKING_AHEAD = re.compile(r"\b(guidance|outlook|forecast|expects?|anticipates?|raises?|raising|lowers?|lowering|reaffirms?|reiterates?|full[- ]year 20\d\d)\b", re.I)
_LEGAL = re.compile(r"forward-looking|safe harbor|securities litigation|conference call|webcast|risks and uncertainties|non-gaap (?:financial )?measure", re.I)
_BEGINS = re.compile(r"\b(?:reports?|reported|announces?|announced|delivers?|posts?|results)\b", re.I)


def excerpt(release: str) -> str:
    """The start of the release from its headline, then the sentences about the company's own forecast."""
    text = re.sub(r"\s+", " ", filings._plain(filings._TABLE.sub(filings._table, filings._HIDDEN.sub(" ", release)))).strip()
    if sum(c.isalpha() or c == " " for c in text) < 0.7 * len(text):
        return ""  # a picture or a scanned page, not text
    first = _BEGINS.search(text)
    text = text[max(0, first.start() - 120):] if first and first.start() < 3000 else text
    start, rest = text[:START], text[START:]
    ahead, size = [], 0
    for sentence in re.split(r"(?<=[.!?;•])\s+", rest):
        if _LOOKING_AHEAD.search(sentence) and not _LEGAL.search(sentence) and len(sentence) > 30:
            ahead.append(sentence[:400])
            size += len(ahead[-1])
            if size > OUTLOOK:
                break
    return start + "\n...\n" + " ".join(ahead)[:OUTLOOK]


def request(model: str, release: str) -> dict[str, Any]:
    return {"model": model, "stream": False, "format": SCHEMA, "messages": [{"role": "user", "content": QUESTION + excerpt(release)}],
            "options": {"temperature": 0, "seed": 1, "num_ctx": 1536, "num_predict": 140}}


def fingerprint(model: str, digest: str) -> str:
    """Changes when the model, the question, the choices or the way the text is cut change."""
    cut = [START, OUTLOOK, _LOOKING_AHEAD.pattern, _LEGAL.pattern, _BEGINS.pattern]
    return hashlib.sha256(json.dumps([model, digest, QUESTION, SCHEMA, cut, request(model, "x")["options"]], sort_keys=True).encode()).hexdigest()[:12]


def answer(text: str) -> dict[str, str] | None:
    """The answer, or None when it is not exactly in the asked words."""
    try:
        got = json.loads(text)
    except ValueError:
        return None
    if not isinstance(got, dict) or not isinstance(got.pop(QUOTE, None), str) or set(got) != set(CHOICES) or any(got[k] not in v for k, v in CHOICES.items()):
        return None
    return got


def score(got: dict[str, str]) -> float:
    """One number, fixed before any return was read: good news counts up, a one-off gain and words better than the figures count down."""
    return (
        {"raised": 1.0, "lowered or withdrawn": -1.0}.get(got["guidance"], 0.0)
        + {"stronger": 1.0, "weaker": -1.0}.get(got["demand"], 0.0)
        + (CHOICES["tone"].index(got["tone"]) - 2) / 2
        + {"large gain": -0.5, "large cost": 0.5}.get(got["one_off"], 0.0)
        + {"words are better than the numbers": -0.5, "words are worse than the numbers": 0.5}.get(got["words_match_numbers"], 0.0)
    )
