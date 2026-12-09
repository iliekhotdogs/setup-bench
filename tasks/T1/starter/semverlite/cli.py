"""Command line interface: ``python -m semverlite <command> ...``."""

import argparse
import sys

from .ranges import InvalidRange, max_satisfying, min_satisfying, parse_range, satisfies
from .version import InvalidVersion, parse_version


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="semverlite", description="Semantic version helper")
    sub = p.add_subparsers(dest="command")

    s = sub.add_parser("satisfies", help="exit 0 if VERSION is in RANGE, 1 otherwise")
    s.add_argument("version")
    s.add_argument("range")

    for name in ("max-satisfying", "min-satisfying"):
        m = sub.add_parser(name, help="print the %s version in RANGE" % name.split("-")[0])
        m.add_argument("range")
        m.add_argument("versions", nargs="+")

    d = sub.add_parser("desugar", help="print RANGE as plain comparators")
    d.add_argument("range")

    so = sub.add_parser("sort", help="print versions in ascending precedence")
    so.add_argument("versions", nargs="+")
    return p


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "satisfies":
            ok = satisfies(args.version, args.range)
            print("yes" if ok else "no")
            return 0 if ok else 1
        if args.command in ("max-satisfying", "min-satisfying"):
            fn = max_satisfying if args.command == "max-satisfying" else min_satisfying
            found = fn(args.versions, args.range)
            if found is None:
                print("no version satisfies %s" % args.range, file=sys.stderr)
                return 1
            print(found)
            return 0
        if args.command == "desugar":
            print(parse_range(args.range).desugar())
            return 0
        if args.command == "sort":
            for v in sorted(parse_version(x) for x in args.versions):
                print(v)
            return 0
    except (InvalidRange, InvalidVersion) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    _build_parser().print_help()
    return 2
