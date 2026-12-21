"""Small Bernoulli naive Bayes model fitted on synthetic English typography examples."""

import math
import re
from collections import defaultdict
from functools import lru_cache

from .contracts import Decision, Response, Sample, Usage

# Layout flags: centered, bold, large, isolated. No user samples enter this corpus.
TRAINING = {
    "chapter_heading": [
        ("I", "ci"),
        ("III", "cbi"),
        ("IV", "bi"),
        ("9", "ci"),
        ("22", "cli"),
        ("ONE", "cbi"),
        ("SIX", "ci"),
        ("SEVENTEEN", "bi"),
        ("PART II", "ci"),
        ("Part Four", "bli"),
        ("Prologue", "ci"),
        ("Epilogue", "bi"),
        ("The Crossing", "cbli"),
        ("A Long Winter", "cli"),
        ("RETURN", "cbi"),
    ],
    "body": [
        ("He waited.", "i"),
        ("YES!", "b"),
        ("October 12", "c"),
        ("The end.", "ci"),
        ("Keep this paragraph.", "b"),
        ("She whispered quietly.", "i"),
        ("One day I will return.", "i"),
        ("I", ""),
        ("V", ""),
        ("27", ""),
        ("Silence", ""),
        ("Important", "b"),
        ("NO", "c"),
        ("Foot of the hill", "i"),
        ("THIS IS A LETTER.", "cbi"),
        ("The house was already empty.", "bi"),
    ],
    "verse": [
        ("wind\nwater\nfire", ""),
        ("I came\nI saw\nI stayed", "i"),
        ("A star\n  a cloud\n  a storm", "c"),
        ("Rain falls\n    down", "i"),
        ("Only\nsilence\nremains", "ci"),
        ("Blue\n   blue\nsea", ""),
    ],
    "caption": [
        ("Figure 1. The river", "a"),
        ("Photo: Jane", "ca"),
        ("Plate III", "a"),
        ("Fig. 4", "a"),
        ("Illustration by Sam", "ca"),
        ("The old harbour", "a"),
    ],
}


def features(s):
    t = s.excerpt.strip()
    return (
        s.centered,
        s.bold,
        s.large,
        s.isolated,
        s.after_image,
        bool(
            re.fullmatch(
                r"(?:part\s+)?(?:[ivxlcdm]+|\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty)|prologue|epilogue",
                t,
                re.IGNORECASE,
            )
        ),
        t.isupper(),
        t.istitle(),
        len(t.split()) == 1,
        t.endswith((".", "!", "?", ":")),
        "\n" in t,
        bool(
            re.match(r"(?:fig(?:ure)?\.?|plate|photo|illustration)\b", t, re.IGNORECASE)
        ),
    )


@lru_cache(maxsize=1)
def train():
    weights = defaultdict(list)
    for label, rows in TRAINING.items():
        vectors = [
            features(
                Sample(
                    target="b",
                    evidence="s",
                    excerpt=t,
                    centered="c" in f,
                    bold="b" in f,
                    large="l" in f,
                    isolated="i" in f,
                    after_image="a" in f,
                )
            )
            for t, f in rows
        ]
        for column in zip(*vectors, strict=True):
            weights[label].append((sum(column) + 1) / (len(rows) + 2))
    return weights


def predict(sample):
    vector = features(sample)
    scores = {
        label: sum(
            math.log(p if x else 1 - p) for x, p in zip(vector, weights, strict=True)
        )
        for label, weights in train().items()
    }
    label = max(scores, key=scores.get)
    confidence = 1 / sum(math.exp(v - scores[label]) for v in scores.values())
    return Decision(
        target=sample.target,
        label=label,
        confidence=round(confidence, 5),
        evidence=[sample.evidence],
    )


class Local:
    version = "word-bayes-en-v1"
    external = False

    def estimate(self, request):
        return Usage(
            calls=1, tokens=sum(len(s.excerpt.split()) for s in request.samples)
        )

    def infer(self, request):
        if request.task != "classify":
            raise ValueError("Unsupported local task")
        result = Response(
            task=request.task, decisions=[predict(s) for s in request.samples]
        )
        return result.model_dump_json(), self.estimate(request)
