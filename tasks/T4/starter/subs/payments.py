"""Thin wrapper over the card processor.

Only charges are wired up. Refunds go through finance by hand; see
docs/POLICY.md.
"""

from typing import List, Tuple

# Calls made in this process; tests inspect this instead of hitting the network.
LOG: List[Tuple[str, int]] = []


class PaymentError(Exception):
    pass


def charge_card(customer: str, cents: int) -> None:
    if cents <= 0:
        raise PaymentError(
            "charge_card only takes positive amounts; card refunds are not supported (see docs/POLICY.md)"
        )
    LOG.append((customer, cents))
