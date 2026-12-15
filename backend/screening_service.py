"""Shared seat preparation and room-clearance rules for manual/automatic scheduling."""
from datetime import datetime, timedelta

TURNAROUND_MINUTES = 20
# Use the same column counts as legacy seat creation.
LAYOUTS = {"small": (7, 10), "medium": (8, 15), "large": (10, 20)}
TICKET_PRICES = """SELECT t.id, t.label, COALESCE(p.price, t.current_price) AS price
    FROM ticket_types t LEFT JOIN showing_ticket_prices p
    ON p.ticket_type_id=t.id AND p.showing_id=%s"""


def room_has_conflict(cur, screen_id, show_date, start, end, exclude=None, cleaning=TURNAROUND_MINUTES):
    clearance = timedelta(minutes=cleaning)
    cur.execute("""SELECT 1 FROM showings WHERE screen_id = %s AND id IS DISTINCT FROM %s
        AND show_date BETWEEN %s::date - 1 AND %s::date + 1
        AND show_date + start_time < %s AND show_date + end_time + cleaning_minutes * interval '1 minute' > %s LIMIT 1""",
                (screen_id, exclude, show_date, show_date, datetime.combine(show_date, end) + clearance,
                 datetime.combine(show_date, start)))
    return cur.fetchone() is not None


def ensure_screen_seats(cur, screen):
    # Retain every existing seat ID, including seats referenced by purchases.
    columns = 20 if screen["seat_count"] >= 200 else 15 if screen["seat_count"] >= 120 else 10
    seats = []
    for index in range(screen["seat_count"]):
        row, number = chr(65 + index // columns), index % columns + 1
        label = f"{row}-{number}"
        seats.append((f"{screen['id']}-{label}", screen["id"], row, number, label))
    cur.executemany("""INSERT INTO seats (id, screen_id, row_name, seat_number, seat_label)
        VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""", seats)
