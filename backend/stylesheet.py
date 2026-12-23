"""Prune, merge and lay out generated CSS without changing what it does."""

import re

# Alternative names that set the same thing.
ALIASES = {"word-wrap": "overflow-wrap"}


def class_names(css):
    return set(re.findall(r"\.([A-Za-z_][\w-]*)", re.sub(r"\{[^{}]*\}", "{}", css)))


def parse(css):
    """Return (prelude, body) pairs. A body is declarations or nested rules."""
    rules, i = [], 0
    while (start := css.find("{", i)) >= 0:
        depth, end = 1, start + 1
        while depth:
            depth += {"{": 1, "}": -1}.get(css[end], 0)
            end += 1
        prelude, inner = css[i:start].strip(), css[start + 1 : end - 1]
        if "{" in inner:
            rules.append((prelude, parse(inner)))
        else:
            pairs = [d.split(":", 1) for d in inner.split(";") if d.strip()]
            body = [(k.strip(), re.sub(r"\s+", " ", v.strip())) for k, v in pairs]
            names = [re.sub(r"\s+", " ", s.strip()) for s in prelude.split(",")]
            rules.append((tuple(names), body))
        i = end
    return rules


def subject(selector):
    """The tag and classes a selector asks of the element it styles."""
    last = re.sub(r":+[\w-]+(?:\([^)]*\))?|\[[^]]*\]", "", selector)
    last = re.split(r"[\s+>~]+", last.strip())[-1]
    tag = re.match(r"[a-z][a-z0-9]*", last)
    return tag and tag[0], class_names(last)


def matches(selector, used):
    tag, classes = subject(selector)
    return [e for e in used if (not tag or e[0] == tag) and classes <= e[1]]


def prune(rules, used):
    """Drop rules for classes this book lacks. Plain tag rules stay."""
    present = set().union(*(classes for _, classes in used))
    kept = []
    for names, body in rules:
        if isinstance(names, str):
            if body := prune(body, used):
                kept.append((names, body))
            continue
        names = tuple(
            n
            for n in names
            if class_names(n) <= present and (not subject(n)[1] or matches(n, used))
        )
        if names and body:
            kept.append((names, body))
    return kept


def weight(selector):
    classes = len(re.findall(r"\.[A-Za-z_]|(?<!:):[a-z]|\[", selector))
    return classes, len(re.findall(r"(?:^|[\s+>~(])[a-z][a-z0-9]*|::", selector))


def family(name):
    return ALIASES.get(name, name.removeprefix("page-"))


def overlap(a, b):
    a, b = family(a), family(b)
    return (
        a == b
        or a.startswith(b + "-")
        or b.startswith(a + "-")
        or {a, b} == {"font", "line-height"}
    )


def resets(later, earlier):
    """A later declaration replaces an earlier one of the same or a longer name."""
    return (
        later == earlier
        or earlier.startswith(later + "-")
        or (later, earlier) == ("font", "line-height")
    )


def blocks_move(rule, names, body, used):
    """Moving a declaration past a rule matters only if both could decide it."""
    others, theirs = rule
    if isinstance(others, str):
        return any(blocks_move(r, names, body, used) for r in theirs)
    if not any(overlap(p, q) for p, _ in body for q, _ in theirs):
        return False
    for a in names:
        for b in others:
            if weight(a) != weight(b):
                continue
            if subject(a)[1] or subject(b)[1]:
                if any(e in matches(b, used) for e in matches(a, used)):
                    return True
            elif subject(a)[0] == subject(b)[0]:
                return True
    return False


def merge(rules, used):
    rules = list(rules)
    last = {}
    i = len(rules) - 1
    while i >= 0:
        names, body = rules[i]
        if isinstance(names, str) or names[0].startswith("@"):
            i -= 1
            continue
        target = last.get(names)
        if target is not None:
            j = next(k for k in range(i + 1, len(rules)) if rules[k] is target)
            if not any(blocks_move(r, names, body, used) for r in rules[i + 1 : j]):
                kept = [
                    d for d in body if not any(resets(p, d[0]) for p, _ in target[1])
                ]
                target[1][:0] = kept
                del rules[i]
                i -= 1
                continue
        rules[i] = last[names] = (names, list(body))
        i -= 1
    return rules


def write(rules, indent=""):
    parts = []
    for names, body in rules:
        if isinstance(names, str):
            inner = write(body, indent + "  ")
            parts.append(f"{indent}{names} {{\n{inner}{indent}}}\n")
            continue
        lines = "".join(f"{indent}  {k}: {v};\n" for k, v in body)
        parts.append(indent + f",\n{indent}".join(names) + f" {{\n{lines}{indent}}}\n")
    return "\n".join(parts)


def tidy(css, used):
    """Keep only rules this book can use, one declaration per line."""
    return write(merge(prune(parse(css), used), used))
