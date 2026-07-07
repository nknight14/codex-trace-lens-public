"""Versioned JSON contract names shared by Trace Lens scripts."""

PERFORMANCE_SCHEMA = "codex.trace.performance.v1"
COMPARISON_SCHEMA = "codex.trace.performance.compare.v1"
TRENDS_SCHEMA = "codex.trace.performance.trends.v1"
PLANNER_ARTIFACT_SCHEMA = "codex.trace.planner_artifact.v1"
DELEGATION_SCORECARD_SCHEMA = "codex.trace.delegation_scorecard.v1"
METRICS_BUNDLE_SCHEMA = "codex.trace.metrics_bundle.v1"
COORDINATION_MODES = (
    "main-only",
    "scout-only",
    "execute-only",
    "execute-review",
    "multi-round",
    "critic-only",
    "human-gated",
    "external-probe",
)
DELEGATION_POLICIES = (
    "adaptive",
    "delegation-heavy-dogfood",
    "data_collection",
    "other",
)
WORK_PACKAGE_SOURCES = (
    "scout_drafted",
    "backlog_wave",
    "end_session_batch",
    "direct_main",
    "other",
)
