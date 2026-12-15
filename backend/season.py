"""Plan a whole catalog without changing publication settings or writing to the DB."""

from calendar import monthrange
from collections import Counter
from datetime import date, timedelta

from demand import ranking
from planner import allowed, prepare, solve_day, validate


def season_end(release, rank):
    """Inclusive last day. Clamp a missing calendar anniversary to month end."""
    months = {"S": 3, "A": 2, "B": 1}.get(rank)
    if not months:
        return release + timedelta(days=13 if rank == "C" else 6)
    year, month = divmod(release.year * 12 + release.month - 1 + months, 12)
    last = monthrange(year, month + 1)[1]
    if release.day > last:
        return date(year, month + 1, last)
    return date(year, month + 1, release.day) - timedelta(days=1)


def season_day(cfg, films, rooms, occupied, history, credit, seconds):
    """Rotate scarce slots across days. Award fractional shares before packing rooms."""
    day = cfg["first"]
    active = [m for m in films.values() if allowed(m, day)]
    if not active:
        return []
    prepare(cfg, films, rooms)
    ranked = ranking(active) + [m for m in active if m["demand_score"] is None]
    # Re-rank the day's lineup independently from the catalog used for season length.
    demand = {}
    for index, m in enumerate(ranked):
        rank = m.get("rank", "D")
        demand[m["id"]] = {"S": 7, "A": 3.6, "B": 1.8, "C": 1, "D": 0.6}[rank] / (1 + index / len(active))
    cost = {k: films[k]["duration_minutes"] + cfg["trailer"] + cfg["clean"] for k in demand}
    available = (cfg["close"] - cfg["open"] + cfg["clean"]) * len(rooms)
    done = Counter()
    for s in occupied:
        if s["day"] == day:
            done[s["movie"]] += 1
            available -= max(0, s["end"] + s["clean"] - max(s["start"], cfg["open"]))
    scale = max(0, available) / sum(cost[k] * w for k, w in demand.items())
    queue = []
    for k, weight in demand.items():
        m = films[k]
        maximum = m.get("target", (0, 1))[1]
        credit[k] = min(maximum, credit[k] + scale * weight) - done[k]
        for i in range(maximum - done[k]):
            debut = not i and not done[k] and m["release_date"] == day
            unseen = not i and not done[k] and not history[k]
            urgent = debut or (unseen and m["screening_end"] == day)
            queue.append((not urgent, i - credit[k] - (0.65 if unseen else 0), -weight, k))
    # The solver may use the reserve choices when long films leave short gaps.
    budget = 1.10 * available
    for k, rule in cfg["rules"].items():
        rule["max"] = done[k]
    for regular, _, _, k in sorted(queue):
        if budget <= 0 and regular:
            break
        rule = cfg["rules"][k]
        rule["max"] += 1
        if not regular or (budget >= cost[k] + 0.5 * available and rule["max"] <= 2):
            rule["min"] = rule["max"]
        if demand[k] >= 5:
            rule["priority"] = True
        budget -= cost[k]
    slots, _, _ = solve_day(cfg, films, rooms, occupied, day, history, seconds, spacing=60)
    validate(cfg, films, rooms, occupied, slots)
    history.update(s["movie"] for s in slots)
    credit.subtract(s["movie"] for s in slots)
    return slots
