"""Créneaux libres d'un agenda. Heures locales de la boutique, sans fuseau.

Même contenu dans Shop et dans Online : modifier les deux.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

BUSY = ("requested", "confirmed")
DEFAULT_HOURS = {"open_days": "123456", "opens_at": 9 * 60, "closes_at": 19 * 60, "capacity": 1}
STEP = 30


def is_free(start: datetime, minutes: int, busy: list[tuple[datetime, int]], capacity: int) -> bool:
    """Vrai si, à aucun moment du rendez-vous, il n'y a déjà `capacity` personnes prises."""
    end = start + timedelta(minutes=minutes)
    taken = [(s, s + timedelta(minutes=m)) for s, m in busy if s < end and s + timedelta(minutes=m) > start]
    moments = [start] + [s for s, _ in taken if s > start]
    return all(sum(1 for s, e in taken if s <= moment < e) < capacity for moment in moments)


def free_slots(
    day: date, minutes: int, busy: list[tuple[datetime, int]], *,
    open_days: str, opens_at: int, closes_at: int, capacity: int, now: datetime,
) -> list[str]:
    if str(day.isoweekday()) not in open_days:
        return []
    midnight = datetime.combine(day, datetime.min.time())
    # Une longue prestation (couture sur plusieurs heures) peut dépasser la fermeture : on propose l'arrivée.
    last = max(opens_at, closes_at - min(minutes, closes_at - opens_at))
    slots = []
    for minute in range(opens_at, last + 1, STEP):
        start = midnight + timedelta(minutes=minute)
        if start > now and is_free(start, minutes, busy, capacity):
            slots.append(start.strftime("%H:%M"))
    return slots
