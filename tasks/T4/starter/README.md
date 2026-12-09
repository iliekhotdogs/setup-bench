# subs

Subscription billing for Lumen. Python 3.9+, standard library only.

- `subs/billing.py`: billing periods, renewals, collection, cancellation
- `subs/models.py`: `Subscription`, `Invoice`, `Line`
- `subs/plans.py`: price list
- `subs/payments.py`: card processor wrapper
- `subs/dates.py`, `subs/money.py`: helpers
- `docs/POLICY.md`: finance's billing rules

Tests: `python3 -m unittest discover -s tests`
