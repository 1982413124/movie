"""Read-only benchmark on a common season, without existing shows."""

from datetime import timedelta
from database.db import db_conn
from movie_repository import list_movies
from movie_domain import japan_today
from planner import generate, validate, allowed


if __name__ == "__main__":
    first = japan_today() + timedelta(days=1)
    with db_conn() as db:
        rooms = {
            k: dict(seat_count=n)
            for k, n in db.execute("SELECT id,seat_count FROM screens WHERE is_active ORDER BY id")
        }
    movies = [
        m
        for m in list_movies(admin=True)
        if allowed(m, first.isoformat()) and allowed(m, (first + timedelta(days=13)).isoformat())
    ]
    movies.sort(key=lambda m: m.get("position", 1000000))
    for size, length in [(10, 1), (20, 7), (30, 14)]:
        assert len(movies) >= size and len(rooms) == 8
        films = {m["id"]: m for m in movies[:size]}
        cfg = dict(first=first.isoformat(), last=(first + timedelta(days=length - 1)).isoformat())
        slots, result = generate(cfg, films, rooms, [], [])
        validate(cfg, films, rooms, [], slots)
        print(
            size,
            length,
            result["seconds"],
            result["status"],
            len(slots),
            len(set(s["room"] for s in slots)),
            sum(rooms[s["room"]]["seat_count"] for s in slots),
            round(100 * sum(s["end"] - s["start"] for s in slots) / (780 * 8 * length), 2),
            size - len(set(s["movie"] for s in slots)),
            flush=True,
        )
