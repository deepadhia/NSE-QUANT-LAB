"""Versioned research evaluation infrastructure v2 (non-production, zero frozen mutations)."""
from .eligibility import (
    compute_unverified_factor_flags,
    deduplicate_signals_v2,
    filter_eligible_bars_v2,
    filter_eligible_panel_v2,
    is_explicitly_verified_series,
)
from .horizons import (
    DEFAULT_HORIZONS_V2,
    attach_exact_outcomes_v2,
    compute_exact_outcomes_for_symbol_v2,
)
from .inference import (
    benjamini_hochberg_family,
    dependence_aware_inference,
    episode_dependence_diagnostics,
    finite_cluster_bootstrap_ci,
    tail_concentration_summary,
)
from .matching import (
    compute_balance_diagnostics,
    match_controls_v2,
)
from .multibagger import (
    evaluate_episode_capture_v2,
    evaluate_missed_tm_capture_v2,
    extract_multibagger_episodes_v2,
)
from .overlay_parity import (
    assert_overlay_candidate_parity,
    evaluate_rank_overlay_diagnostics_v2,
)
from .selection import (
    evaluate_weekly_capped_suite_v2,
    select_equal_budget_weekly_candidates,
)

__all__ = [
    "is_explicitly_verified_series",
    "compute_unverified_factor_flags",
    "filter_eligible_bars_v2",
    "filter_eligible_panel_v2",
    "deduplicate_signals_v2",
    "DEFAULT_HORIZONS_V2",
    "compute_exact_outcomes_for_symbol_v2",
    "attach_exact_outcomes_v2",
    "compute_balance_diagnostics",
    "match_controls_v2",
    "extract_multibagger_episodes_v2",
    "evaluate_episode_capture_v2",
    "evaluate_missed_tm_capture_v2",
    "select_equal_budget_weekly_candidates",
    "evaluate_weekly_capped_suite_v2",
    "finite_cluster_bootstrap_ci",
    "dependence_aware_inference",
    "episode_dependence_diagnostics",
    "tail_concentration_summary",
    "benjamini_hochberg_family",
    "assert_overlay_candidate_parity",
    "evaluate_rank_overlay_diagnostics_v2",
]
