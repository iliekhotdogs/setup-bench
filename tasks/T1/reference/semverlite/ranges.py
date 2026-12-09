"""Version ranges with npm-style syntax.

Supported syntax (see docs/RANGES.md for the full table):

* primitives: ``1.2.3``, ``=1.2.3``, ``>1.2.3``, ``>=1.2.3``, ``<1.2.3``, ``<=1.2.3``
* x-ranges / partials: ``*``, ``1``, ``1.x``, ``1.2``, ``1.2.*``
* tilde: ``~1.2.3``, ``~1.2``, ``~1``
* caret: ``^1.2.3``, ``^0.2.3``, ``^0.0.3``, ``^1.2``, ``^0.x``
* hyphen: ``1.2.3 - 2.3.4``
* intersection with whitespace, union with ``||``
"""

import re
from typing import Iterable, List, Optional, Sequence, Tuple

from .version import InvalidVersion, Version, parse_version


class InvalidRange(ValueError):
    pass


_PARTIAL_RE = re.compile(
    r"^v?(?P<major>0|[1-9]\d*|[xX*])"
    r"(?:\.(?P<minor>0|[1-9]\d*|[xX*]))?"
    r"(?:\.(?P<patch>0|[1-9]\d*|[xX*]))?"
    r"(?:-(?P<pre>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+(?P<build>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)

_OPS = (">=", "<=", ">", "<", "=")


class Partial:
    """A possibly incomplete version such as ``1``, ``1.2`` or ``1.2.x``.

    Missing or wildcard components are ``None``.
    """

    __slots__ = ("major", "minor", "patch", "prerelease")

    def __init__(self, major, minor, patch, prerelease=None):
        self.major = major
        self.minor = minor
        self.patch = patch
        self.prerelease = prerelease

    @property
    def is_full(self) -> bool:
        return None not in (self.major, self.minor, self.patch)

    def floor(self) -> Version:
        """The lowest version matched by this partial."""
        if self.is_full and self.prerelease:
            return parse_version("%d.%d.%d-%s" % (self.major, self.minor, self.patch, self.prerelease))
        return Version(self.major or 0, self.minor or 0, self.patch or 0)


def parse_partial(text: str) -> Partial:
    m = _PARTIAL_RE.match(text.strip())
    if not m:
        raise InvalidRange("invalid version in range: %r" % text)

    def num(name):
        value = m.group(name)
        if value is None or value in ("x", "X", "*"):
            return None
        return int(value)

    major, minor, patch = num("major"), num("minor"), num("patch")
    # A wildcard swallows everything after it: 1.x.3 means 1.x
    if major is None:
        minor = patch = None
    elif minor is None:
        patch = None
    pre = m.group("pre")
    if pre and patch is None:
        raise InvalidRange("prerelease tag needs a full version: %r" % text)
    return Partial(major, minor, patch, pre)


class Comparator:
    __slots__ = ("op", "version")

    def __init__(self, op: str, version: Version):
        if op not in _OPS:
            raise InvalidRange("unknown operator %r" % op)
        self.op = op
        self.version = version

    def test(self, version: Version) -> bool:
        if self.op == "=":
            return version == self.version
        if self.op == ">":
            return version > self.version
        if self.op == ">=":
            return version >= self.version
        if self.op == "<":
            return version < self.version
        return version <= self.version

    def __str__(self):
        return "%s%s" % (self.op, self.version)

    def __repr__(self):
        return "Comparator(%r)" % str(self)


ANY = [Comparator(">=", Version(0, 0, 0))]


def _tilde(p: Partial) -> List[Comparator]:
    if p.major is None:
        return list(ANY)
    lower = p.floor()
    if p.minor is None:
        upper = Version(p.major + 1, 0, 0)
    else:
        upper = Version(p.major, p.minor + 1, 0)
    return [Comparator(">=", lower), Comparator("<", upper)]


def _caret(p: Partial) -> List[Comparator]:
    # ^ allows changes that do not modify the left-most non-zero component;
    # a missing component is a wildcard, so the left-most given one decides.
    if p.major is None:
        return list(ANY)
    lower = p.floor()
    if p.major > 0 or p.minor is None:
        upper = Version(p.major + 1, 0, 0)
    elif p.minor > 0 or p.patch is None:
        upper = Version(0, p.minor + 1, 0)
    else:
        upper = Version(0, 0, p.patch + 1)
    return [Comparator(">=", lower), Comparator("<", upper)]


def _xrange(op: str, p: Partial) -> List[Comparator]:
    if p.is_full:
        return [Comparator(op or "=", p.floor())]
    if p.major is None:
        if op in ("<", ">"):
            # "<*" and ">*" match nothing
            return [Comparator("<", Version(0, 0, 0))]
        return list(ANY)
    # Upper bound of the partial: first version not covered by it.
    if p.minor is None:
        nxt = Version(p.major + 1, 0, 0)
    else:
        nxt = Version(p.major, p.minor + 1, 0)
    lower = p.floor()
    if op in ("", "="):
        return [Comparator(">=", lower), Comparator("<", nxt)]
    if op == ">=":
        return [Comparator(">=", lower)]
    if op == ">":
        return [Comparator(">=", nxt)]
    if op == "<":
        return [Comparator("<", lower)]
    # "<="
    return [Comparator("<", nxt)]


def _hyphen(left: Partial, right: Partial) -> List[Comparator]:
    comps = []
    if left.major is not None:
        comps.append(Comparator(">=", left.floor()))
    if right.major is None:
        pass
    elif right.is_full:
        comps.append(Comparator("<=", right.floor()))
    elif right.minor is None:
        comps.append(Comparator("<", Version(right.major + 1, 0, 0)))
    else:
        comps.append(Comparator("<", Version(right.major, right.minor + 1, 0)))
    return comps or list(ANY)


_TOKEN_RE = re.compile(r"^(~>?|\^|>=|<=|>|<|=)?\s*(\S+)$")


def _parse_simple(token: str) -> List[Comparator]:
    m = _TOKEN_RE.match(token)
    if not m:
        raise InvalidRange("invalid comparator: %r" % token)
    op, rest = m.group(1) or "", m.group(2)
    p = parse_partial(rest)
    if op.startswith("~"):
        return _tilde(p)
    if op == "^":
        return _caret(p)
    return _xrange(op, p)


def _parse_set(text: str) -> List[Comparator]:
    text = text.strip()
    if text in ("", "*", "x", "X"):
        return list(ANY)
    hy = re.match(r"^(\S+)\s+-\s+(\S+)$", text)
    if hy:
        return _hyphen(parse_partial(hy.group(1)), parse_partial(hy.group(2)))
    # Allow "> 1.2.3" with a space between operator and version.
    text = re.sub(r"(~>?|\^|>=|<=|>|<|=)\s+", r"\1", text)
    comps: List[Comparator] = []
    for token in text.split():
        comps.extend(_parse_simple(token))
    return comps


class Range:
    """A union (``||``) of comparator sets; each set is an intersection."""

    def __init__(self, sets: Sequence[Sequence[Comparator]], raw: str = ""):
        self.sets = [list(s) for s in sets]
        self.raw = raw

    def test(self, version) -> bool:
        v = parse_version(version)
        return any(_set_allows(s, v) for s in self.sets)

    def desugar(self) -> str:
        """The range rewritten as plain comparators, e.g. ``>=1.2.3 <2.0.0``."""
        return " || ".join(" ".join(str(c) for c in s) for s in self.sets)

    def __str__(self):
        return self.desugar()

    def __repr__(self):
        return "Range(%r)" % self.raw


def _set_allows(comps: List[Comparator], v: Version) -> bool:
    if not all(c.test(v) for c in comps):
        return False
    if not v.is_prerelease:
        return True
    # A prerelease only matches if some comparator in the same set names a
    # prerelease of the same major.minor.patch (npm semantics). This keeps
    # "^1.2.3" from matching "1.3.0-beta" while "^1.2.3-beta.1" can match
    # "1.2.3-beta.4".
    for c in comps:
        if c.version.is_prerelease and c.version.release == v.release:
            return True
    return False


def parse_range(text: str) -> Range:
    if isinstance(text, Range):
        return text
    sets = [_parse_set(part) for part in text.split("||")]
    return Range(sets, raw=text)


def satisfies(version, range_text) -> bool:
    try:
        v = parse_version(version)
    except InvalidVersion:
        return False
    return parse_range(range_text).test(v)


def _matching(versions: Iterable, range_text) -> List[Version]:
    r = parse_range(range_text)
    out = []
    for item in versions:
        try:
            v = parse_version(item)
        except InvalidVersion:
            continue
        if r.test(v):
            out.append(v)
    return out


def max_satisfying(versions: Iterable, range_text) -> Optional[Version]:
    found = _matching(versions, range_text)
    return max(found) if found else None


def min_satisfying(versions: Iterable, range_text) -> Optional[Version]:
    found = _matching(versions, range_text)
    return min(found) if found else None
