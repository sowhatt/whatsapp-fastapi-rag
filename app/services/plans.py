"""Formules commerciales : pour l'instant, seule la taille de l'équipe en dépend."""

PLAN_LABELS = {"starter": "Starter", "pro": "Pro", "business": "Business"}
# Nombre maximal de membres d'équipe (hors propriétaire).
PLAN_TEAM_LIMITS = {"starter": 0, "pro": 5, "business": 50}


def normalize_plan(plan: str | None) -> str:
    value = (plan or "pro").strip().lower()
    return value if value in PLAN_TEAM_LIMITS else "pro"


def team_limit(plan: str | None) -> int:
    return PLAN_TEAM_LIMITS[normalize_plan(plan)]


def plan_label(plan: str | None) -> str:
    return PLAN_LABELS[normalize_plan(plan)]
