"""04T ledger accounting window: independent of uploaded KCB statement dates.

Stage 1B's 1 September 2025 checkpoint remains an evidence-only anchor.
Changing the bank upload must never shift the rent accounting start.
"""
from datetime import date, datetime

STAGE1B_START = date(2025, 9, 1)


def accounting_window(through):
    """Inclusive date range for evidence-only monthly rent preview."""
    if isinstance(through, datetime):
        through = through.date()
    elif isinstance(through, str):
        try:
            through = date.fromisoformat(through)
        except ValueError as exc:
            raise ValueError("Invalid ledger accounting end date") from exc
    if not isinstance(through, date):
        raise ValueError("Ledger accounting end must be a date")
    if through < STAGE1B_START:
        raise ValueError("Ledger accounting cannot precede Stage 1B evidence checkpoint")
    return STAGE1B_START, through
