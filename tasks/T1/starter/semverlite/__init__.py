"""semverlite: a small, dependency-free semantic version and range library."""

from .version import Version, parse_version, compare
from .ranges import Range, parse_range, satisfies, max_satisfying, min_satisfying

__all__ = [
    "Version",
    "parse_version",
    "compare",
    "Range",
    "parse_range",
    "satisfies",
    "max_satisfying",
    "min_satisfying",
]

__version__ = "0.4.1"
