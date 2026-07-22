DEFAULT_TT_LIMIT = 180_000
MIN_TT_LIMIT = 40_000
MAX_TT_LIMIT = 220_000


def estimate_tt_limit(space_limit_mb: float | None) -> int:
    """Estimate a safe transposition-table entry limit from the referee memory cap."""
    if space_limit_mb is None or space_limit_mb <= 0:
        return DEFAULT_TT_LIMIT

    # A Python dict entry containing a 64-bit key and a small tuple has nontrivial
    # overhead. Use a conservative average so the agent stays below 250MB.
    approx_entry_mb = 0.00016
    budget_for_tt_mb = space_limit_mb * 0.45
    return int(max(MIN_TT_LIMIT, min(MAX_TT_LIMIT, budget_for_tt_mb / approx_entry_mb)))
