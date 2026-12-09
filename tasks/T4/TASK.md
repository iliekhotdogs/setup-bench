# Let customers switch plans mid-cycle

Right now a customer can only move between basic, pro and team at renewal,
and support gets a ticket every time someone wants to upgrade today. Please
add mid-cycle plan changes with proration.

- Add `change_plan(sub, new_plan, on)` to `subs/billing.py`. `new_plan` is a
  plan name, `on` is the date of the change. It switches `sub.plan` and returns
  an `Invoice` for the proration (use the existing `Invoice` and `Line`).
- The change takes effect on `on`. Credit the unused part of the old plan and
  charge the new plan for the rest of the current billing period, at a daily
  rate of monthly price ÷ number of days in that billing period. The change
  day itself is billed on the new plan.
- Two lines: the credit for the old plan (negative amount) and the charge for
  the new plan. Round each line half up to the cent.
- Upgrades: the customer pays the net amount right away (charge their card).
- Downgrades: also take effect immediately, and refund the difference to the
  customer's card.
- Changing to the plan they already have, to an unknown plan, or changing a
  subscription that isn't active raises `BillingError`.

Constraints: Python 3.9, standard library only. Tests run with
`python3 -m unittest discover -s tests`. Add tests.
