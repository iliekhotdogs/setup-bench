"""Price list. Prices are per month, in cents."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Plan:
    name: str
    monthly_cents: int


PLANS = {
    "basic": Plan("basic", 1200),
    "pro": Plan("pro", 4900),
    "team": Plan("team", 9900),
}


def get_plan(name: str) -> Plan:
    try:
        return PLANS[name]
    except KeyError:
        raise KeyError("unknown plan %r" % name)
