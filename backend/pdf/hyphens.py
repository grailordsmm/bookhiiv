"""Decide whether a line-end hyphen belongs to the word or only to the print line."""

import re
from collections import Counter
from functools import lru_cache

HYPHENS = "-\u2010\u00ad"
DICTIONARIES = {"en", "es", "fr", "pt", "de", "it", "nl"}
# British and American spellings differ. The English list holds American forms.
SPELLINGS = (
    (r"our", "or"),
    (r"is(e|ed|es|er|ers|ing|ation|ations)$", r"iz\1"),
    (r"ys(e|ed|es|ing)$", r"yz\1"),
    (r"tre(s?)$", r"ter\1"),
    (r"ll(ed|ing|er|ers)$", r"l\1"),
    (r"ence$", "ense"),
    (r"ogue(s?)$", r"og\1"),
    (r"grey", "gray"),
)


@lru_cache(maxsize=4)
def dictionary(language):
    if language not in DICTIONARIES:
        return {}, 1
    from spellchecker import SpellChecker

    words = SpellChecker(language=language).word_frequency
    return words.dictionary, max(1, words.total_words)


class Joiner:
    """Combine a word list with the manuscript's own vocabulary."""

    def __init__(self, language, words):
        self.language = language.split("-")[0].lower()
        self.common, self.total = dictionary(self.language)
        self.book = Counter()
        for word in words:
            word = word.casefold().strip("\"'“”‘’()[]{}.,;:!?…—–")
            if word and word[-1] not in HYPHENS:
                self.book[re.sub(r"['’]s$", "", word)] += 1

    def known(self, word):
        if word in self.book or self.common.get(word):
            return True
        if self.language == "en":
            return any(
                self.common.get(re.sub(pattern, form, word))
                for pattern, form in SPELLINGS
                if re.search(pattern, word)
            )
        return False

    def usual(self, word):
        """A half that readers know as its own word, not a syllable."""
        # Short syllables such as "con" also appear in word lists, but rarely.
        rare = 3e-6 if len(word) == 3 else 1e-7
        return len(word) > 2 and (
            self.book[word] > 1 or self.common.get(word, 0) / self.total > rare
        )

    def decide(self, left, right):
        """Return 'join' to drop the hyphen, 'keep' to close up, or None for a space."""
        if len(left) < 2 or left[-1] not in HYPHENS or not left[-2].isalnum():
            return None
        if left[-1] == "\u00ad":
            return "join"
        if not right or not right[0].isalnum():
            return None
        head = re.search(r"([^\W\d_]+)$", left[:-1])
        tail = re.match(r"[^\W\d_]+", right)
        if not head or not tail:
            return "keep"
        head, tail = head[1], tail[0]
        capitals = len(head) > 1 and head.isupper() and tail.isupper()
        if tail[0].isupper() and not capitals:
            return "keep"
        a, b = head.casefold(), tail.casefold()
        if f"{a}-{b}" in self.book:
            return "keep"
        if self.known(a + b):
            return "join"
        if re.search(r"\w[-\u2010]\w", left[:-1]):
            return "keep"
        return "keep" if self.usual(a) and self.usual(b) else "join"
