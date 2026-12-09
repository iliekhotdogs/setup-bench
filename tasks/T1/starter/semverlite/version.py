"""Version parsing and precedence (SemVer 2.0.0)."""

import functools
import re
from typing import Optional, Tuple, Union

_VERSION_RE = re.compile(
    r"^v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)

Identifier = Union[int, str]


class InvalidVersion(ValueError):
    pass


def _parse_prerelease(text: Optional[str]) -> Tuple[Identifier, ...]:
    if not text:
        return ()
    parts = []
    for part in text.split("."):
        if part.isdigit():
            if len(part) > 1 and part[0] == "0":
                raise InvalidVersion("numeric prerelease identifier has leading zero: %r" % part)
            parts.append(int(part))
        else:
            parts.append(part)
    return tuple(parts)


@functools.total_ordering
class Version:
    """An immutable semantic version. Build metadata is kept but ignored for ordering."""

    __slots__ = ("major", "minor", "patch", "prerelease", "build")

    def __init__(self, major: int, minor: int, patch: int,
                 prerelease: Tuple[Identifier, ...] = (), build: Tuple[str, ...] = ()):
        if min(major, minor, patch) < 0:
            raise InvalidVersion("version components must be non-negative")
        self.major = major
        self.minor = minor
        self.patch = patch
        self.prerelease = tuple(prerelease)
        self.build = tuple(build)

    @property
    def is_prerelease(self) -> bool:
        return bool(self.prerelease)

    @property
    def release(self) -> Tuple[int, int, int]:
        return (self.major, self.minor, self.patch)

    def bump_major(self) -> "Version":
        return Version(self.major + 1, 0, 0)

    def bump_minor(self) -> "Version":
        return Version(self.major, self.minor + 1, 0)

    def bump_patch(self) -> "Version":
        return Version(self.major, self.minor, self.patch + 1)

    def _key(self):
        # A version without prerelease has higher precedence than one with it.
        if not self.prerelease:
            pre = (1,)
        else:
            ids = []
            for ident in self.prerelease:
                # Numeric identifiers sort before alphanumeric ones.
                if isinstance(ident, int):
                    ids.append((0, ident, ""))
                else:
                    ids.append((1, 0, ident))
            pre = (0, tuple(ids))
        return (self.release, pre)

    def __eq__(self, other):
        if not isinstance(other, Version):
            return NotImplemented
        return self._key() == other._key()

    def __lt__(self, other):
        if not isinstance(other, Version):
            return NotImplemented
        a, b = self._key(), other._key()
        if a[0] != b[0]:
            return a[0] < b[0]
        pa, pb = a[1], b[1]
        if pa[0] != pb[0]:
            return pa[0] < pb[0]
        if pa[0] == 1:
            return False
        return pa[1] < pb[1]

    def __hash__(self):
        return hash(self._key())

    def __str__(self):
        text = "%d.%d.%d" % self.release
        if self.prerelease:
            text += "-" + ".".join(str(p) for p in self.prerelease)
        if self.build:
            text += "+" + ".".join(self.build)
        return text

    def __repr__(self):
        return "Version(%r)" % str(self)


def parse_version(text: str) -> Version:
    """Parse a full version string such as ``1.2.3-rc.1+build.5``."""
    if isinstance(text, Version):
        return text
    m = _VERSION_RE.match(text.strip())
    if not m:
        raise InvalidVersion("invalid version: %r" % text)
    major, minor, patch, pre, build = m.groups()
    return Version(int(major), int(minor), int(patch),
                   _parse_prerelease(pre), tuple(build.split(".")) if build else ())


def compare(a, b) -> int:
    """Return -1, 0 or 1, like the classic ``cmp``."""
    va, vb = parse_version(a), parse_version(b)
    if va < vb:
        return -1
    if va > vb:
        return 1
    return 0
