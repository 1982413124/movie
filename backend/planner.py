"""Daily CP-SAT scheduling. Times are minutes from local midnight, including 1440."""

import json
import os
import time
import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from ortools.sat.python import cp_model

from auto_schedule import JAPAN, OPEN_MINUTE, CLOSE_MINUTE, LEAD_MINUTES
from demand import ranking
from screening_service import TURNAROUND_MINUTES

PREFERRED = {"S": [200], "A": [200, 120], "B": [120], "C": [120, 70], "D": [70]}
WEIGHTS = dict(opportunity=900, demand=7, capacity=3, time=1, usage=2, priority=1500, debut=400)
DEFAULTS = dict(open=OPEN_MINUTE, close=CLOSE_MINUTE, step=5, clean=TURNAROUND_MINUTES, trailer=10)


class PlanError(ValueError):
    def __init__(self, message, status="INVALID_INPUT"):
        super().__init__(message)
        self.status = status


def require(ok, message):
    if not ok:
        raise PlanError(message)


def number(v, lo, hi):
    return type(v) is int and lo <= v <= hi


def dates(cfg):
    try:
        first, last = (date.fromisoformat(cfg[k]) for k in ("first", "last"))
    except (KeyError, ValueError, TypeError):
        raise PlanError("開始日と終了日を指定してください。") from None
    require(
        datetime.now(JAPAN).date() <= first <= last and (last - first).days < 31,
        "本日以降の31日以内の期間を指定してください。",
    )
    return [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]


def allowed(m, day):
    return (
        m["candidate"]
        and m["is_published"]
        and m["duration_minutes"]
        and m["release_date"]
        and m["release_date"] <= day
        and m["screening_start"]
        and m["screening_end"]
        and m["screening_start"] <= day <= m["screening_end"]
    )


def prepare(cfg, films, rooms):
    days = dates(cfg)
    for k, v in DEFAULTS.items():
        cfg.setdefault(k, v)
    require(
        number(cfg["open"], 0, 1439)
        and number(cfg["close"], 1, 1440)
        and cfg["open"] < cfg["close"]
        and number(cfg["step"], 1, 60)
        and number(cfg["clean"], TURNAROUND_MINUTES, 180)
        and number(cfg["trailer"], 0, 60),
        "営業時間・予告編・清掃（20分以上）・開始単位を確認してください。",
    )
    screens = cfg.setdefault("screens", list(rooms))
    require(
        isinstance(screens, list)
        and screens
        and all(isinstance(s, str) and s in rooms for s in screens)
        and len(set(screens)) == len(screens),
        "利用可能なスクリーンを選んでください。",
    )
    windows = cfg.setdefault("windows", {})
    require(isinstance(windows, dict), "スクリーンの利用時間を確認してください。")
    for s, w in windows.items():
        require(
            s in screens
            and isinstance(w, list)
            and len(w) == 2
            and all(number(i, 0, 1440) for i in w)
            and cfg["open"] <= w[0] < w[1] <= cfg["close"],
            "スクリーンの利用時間を確認してください。",
        )
    rules = cfg.setdefault("rules", {k: {} for k, m in films.items() if any(allowed(m, d) for d in days)})
    require(
        isinstance(rules, dict) and rules,
        "上映候補の公開設定・日本公開日・当館の上映期間・上映時間を確認してください。",
    )
    for k, r in rules.items():
        require(
            k in films and any(allowed(films[k], d) for d in days),
            "対象外の作品があります。上映期間と公開設定を確認してください。",
        )
        require(
            isinstance(r, dict)
            and number(r.get("min", 0), 0, 20)
            and number(r.get("max", 20), 0, 20)
            and r.get("min", 0) <= r.get("max", 20)
            and (not r.get("screen") or r["screen"] in screens)
            and number(r.get("from", 0), 0, 1439)
            and number(r.get("until", 1440), 1, 1440)
            and r.get("from", 0) < r.get("until", 1440),
            "作品ごとの必須条件を確認してください。",
        )
    return days


def bounds(cfg, rule, room, day, now):
    start, end = cfg["windows"].get(room, [cfg["open"], cfg["close"]])
    if day == now.date().isoformat():
        start = max(start, now.hour * 60 + now.minute + LEAD_MINUTES + 1)
    return max(start, rule.get("from", 0)), min(end, rule.get("until", 1440))


def counts(slots):
    return Counter((s["day"], s["movie"]) for s in slots)


def validate(cfg, films, rooms, existing, slots, partial=False):
    days = prepare(cfg, films, rooms)
    require(isinstance(slots, list) and all(isinstance(s, dict) for s in slots), "上映回を確認してください。")
    now = datetime.now(JAPAN)
    occupied = defaultdict(list)
    ids = set()
    for index, s in enumerate(existing + slots):
        room, day, key, start, end = (s.get(k) for k in ("room", "day", "movie", "start", "end"))
        if index >= len(existing):
            require(
                isinstance(s.get("id"), str)
                and s["id"] not in ids
                and not s.get("existing")
                and isinstance(key, str)
                and key in cfg["rules"]
                and room in cfg["screens"]
                and day in days
                and allowed(films[key], day),
                "公開状態・上映日・使用スクリーンを確認してください。",
            )
            ids.add(s["id"])
            r = cfg["rules"][key]
            lo, hi = bounds(cfg, r, room, day, now)
            require(
                number(start, lo, hi)
                and start % cfg["step"] == 0
                and number(end, start + 1, hi)
                and end == start + cfg["trailer"] + films[key]["duration_minutes"]
                and (not r.get("screen") or r["screen"] == room),
                f"{day} {films[key]['title']} の時刻・指定スクリーンを確認してください。",
            )
        occupied[room].append(
            (
                date.fromisoformat(day).toordinal() * 1440 + start,
                date.fromisoformat(day).toordinal() * 1440
                + end
                + (max(s["clean"], cfg["clean"]) if s.get("existing") else cfg["clean"]),
                bool(s.get("existing")),
            )
        )
    for intervals in occupied.values():
        stop = 0
        new_stop = 0
        for a, b, old in sorted(intervals):
            require(a >= (new_stop if old else stop), "同じスクリーンで上映または清掃が重なります。")
            stop = max(stop, b)
            if not old:
                new_stop = b
    n = counts(existing + slots)
    for k, r in cfg["rules"].items():
        for day in days:
            if allowed(films[k], day):
                if n[day, k] > r.get("max", 10000) or (not partial and n[day, k] < r.get("min", 0)):
                    raise PlanError(f"{day} {films[k]['title']} の指定回数に収まりません。", "INFEASIBLE")


def solve_day(cfg, films, rooms, occupied, day, history, limit, *, spacing=0):
    model = cp_model.CpModel()
    now = datetime.now(JAPAN)
    step, clean = cfg["step"], cfg["clean"]
    weight = WEIGHTS | json.loads(os.getenv("HAL_PLAN_WEIGHTS", "{}"))
    # Merge blocked intervals so legacy gaps shorter than a requested buffer remain protected.
    busy = defaultdict(list)
    current = date.fromisoformat(day)
    for s in occupied:
        offset = (date.fromisoformat(s["day"]) - current).days * 1440
        a, b = s["start"] + offset, s["end"] + offset + max(clean, s.get("clean", 0))
        if b > 0 and a < 1440 + clean:
            busy[s["room"]].append((a, b))
    intervals = defaultdict(list)
    for room, spans in busy.items():
        merged = []
        for a, b in sorted(spans):
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        for a, b in merged:
            intervals[room].append(model.new_fixed_size_interval_var(a, b - a, ""))
    candidates = [films[k] for k in cfg["rules"] if allowed(films[k], day)]
    ranked = ranking(candidates)
    candidates = ranked + sorted((m for m in candidates if m["demand_score"] is None), key=lambda m: m["id"])
    existing = counts(occupied)
    objective = []
    choices = []
    hints = []
    goals = {}
    for index, m in enumerate(candidates):
        k = m["id"]
        rule = cfg["rules"][k]
        duration = m["duration_minutes"] + cfg["trailer"]
        rank = m.get("rank", "C")
        score = m["demand_score"] if m["demand_score"] is not None else 35
        basis = m.get("demand_basis") or {}
        weekday = basis.get("weekend" if current.weekday() >= 5 else "weekday")
        if weekday is not None and basis.get("rate") is not None:
            score = max(0, min(100, score + 30 * (weekday - basis["rate"])))
        low, high = m.get("target", (1, 1))
        target = high if current.weekday() >= 5 or score >= 75 or rule.get("priority") else low
        target = min(rule.get("max", 20), max(rule.get("min", 0), target))
        goals[k] = target
        done = existing[day, k]
        required = max(0, rule.get("min", 0) - done)
        # A D title can receive a first opportunity even on a low target day.
        count = max(0, min(rule.get("max", 20), max(target, int(not history[k]))) - done)
        previous = None
        for i in range(count):
            used = model.new_bool_var("")
            tick = model.new_int_var(0, 1439 // step, "")
            start = tick * step
            if i < required:
                model.add(used == 1)
            if previous is not None:
                model.add(used <= previous[0])
                model.add(start >= previous[1] + spacing).only_enforce_if(used)
            previous = (used, start)
            room_vars = {}
            for room in cfg["screens"]:
                if rule.get("screen") and room != rule["screen"]:
                    continue
                lo, hi = bounds(cfg, rule, room, day, now)
                if lo + duration > hi:
                    continue
                present = model.new_bool_var("")
                model.add(start >= lo).only_enforce_if(present)
                model.add(start + duration <= hi).only_enforce_if(present)
                intervals[room].append(
                    model.new_optional_fixed_size_interval_var(start, duration + clean, present, "")
                )
                room_vars[room] = present
                distance = min(abs(rooms[room]["seat_count"] - cap) for cap in PREFERRED[rank])
                objective.append(-distance * weight["capacity"] * present)
                choices.append((k, room, duration, tick, present))
            model.add(sum(room_vars.values()) == used)
            # Stagger preferred finishes, and spread repeat performances over the day.
            span = max(0, cfg["close"] - duration - cfg["open"])
            ideal = (
                cfg["open"] + round(span * i / (count - 1))
                if count > 1
                else min(cfg["open"] + span, 1080 if score >= 55 else 840)
            )
            ideal = max(cfg["open"], min(cfg["open"] + span, ideal + (index % 7 - 3) * step - duration % 30))
            deviation = model.new_int_var(0, 1440, "")
            model.add(deviation >= start - ideal).only_enforce_if(used)
            model.add(deviation >= ideal - start).only_enforce_if(used)
            reward = 500 + round(score * weight["demand"]) + duration * weight["usage"]
            if not i and not done:
                reward += weight["opportunity"] + round(2200 / (1 + history[k]))
                if (current - date.fromisoformat(m["release_date"])).days < 7:
                    reward += weight["debut"]
            if rule.get("priority"):
                reward += weight["priority"]
            objective.extend([reward * used, -weight["time"] * deviation])
            hints.append(
                (
                    i >= required,
                    i,
                    -reward,
                    index,
                    k,
                    rule,
                    room_vars,
                    tick,
                    used,
                    deviation,
                    ideal,
                    duration,
                    rank,
                )
            )
    # Seed a feasible incumbent before the bounded search, mandatory jobs first.
    ends = Counter()
    last_start = {}
    failed = set()
    for _, i, _, _, key, rule, options, tick, used, deviation, ideal, duration, rank in sorted(hints):
        possible = []
        if key not in failed:
            for room in options:
                lo, hi = bounds(cfg, rule, room, day, now)
                cursor = max(lo, last_start.get(key, 0))
                for a, b in sorted(busy[room]) + [(hi + clean, 1440 + clean)]:
                    t = ((cursor + step - 1) // step) * step
                    if t + duration + clean <= a and t + duration <= hi:
                        distance = min(abs(rooms[room]["seat_count"] - cap) for cap in PREFERRED[rank])
                        cost = t + distance * 2 + ends[(t + duration) // 10] * 12 + abs(t - ideal) * 0.15
                        possible.append((cost, t, room))
                        break
                    cursor = max(cursor, b)
        t, selected = 0, None
        if possible:
            _, t, selected = min(possible)
            last_start[key] = t + max(step, 60, spacing)
            ends[(t + duration) // 10] += 1
            busy[selected].append((t, t + duration + clean))
        else:
            failed.add(key)
        model.add_hint(tick, t // step)
        model.add_hint(used, int(bool(possible)))
        model.add_hint(deviation, abs(t - ideal) if possible else 0)
        for room, var in options.items():
            model.add_hint(var, int(room == selected))
    for group in intervals.values():
        model.add_no_overlap(group)
    model.maximize(sum(objective))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 1
    solver.parameters.cp_model_presolve = False
    solver.parameters.max_time_in_seconds = limit
    solver.parameters.max_deterministic_time = limit * 0.45
    status = solver.status_name(solver.solve(model))
    if status not in ("OPTIMAL", "FEASIBLE"):
        raise PlanError(f"{day} は {status}。最低回数・時間帯・空き枠を確認してください。", status)
    slots = []
    for key, room, duration, tick, present in choices:
        if solver.value(present):
            start = solver.value(tick) * step
            slots.append(
                dict(
                    id=uuid.uuid4().hex,
                    movie=key,
                    room=room,
                    day=day,
                    start=start,
                    end=start + duration,
                    fixed=False,
                    manual=False,
                )
            )
    return slots, status, goals


def generate(cfg, films, rooms, existing, fixed):
    start = time.monotonic()
    days = prepare(cfg, films, rooms)
    validate(cfg, films, rooms, existing, fixed, partial=True)
    slots = list(fixed)
    history = Counter(s["movie"] for s in existing + slots if s["day"] in days)
    statuses = []
    goals = {}
    for day in days:
        rows, status, goals[day] = solve_day(
            cfg, films, rooms, existing + slots, day, history, float(os.getenv("HAL_SOLVE_SECONDS", "0.6"))
        )
        slots.extend(rows)
        statuses.append(status)
        history.update(s["movie"] for s in rows)
    validate(cfg, films, rooms, existing, slots)
    return slots, dict(
        status="OPTIMAL" if set(statuses) == {"OPTIMAL"} else "FEASIBLE",
        seconds=round(time.monotonic() - start, 3),
        goals=goals,
    )
