"""Rolling JST membership ranks and calendar-month benefits. All transitions run under the member row lock."""

from datetime import timedelta

from database.db import db_conn
from reservation_policy import JST, now_jst

RANKS = (("bronze", "ブロンズ", 0), ("silver", "シルバー", 3),
         ("gold", "ゴールド", 6), ("platinum", "プラチナ", 12))
REWARDS = {
    "silver": "Sドリンク1杯無料",
    "gold": "Mドリンク1杯無料",
    "platinum": "ポップコーンS無料",
    "monthly": "月間鑑賞・Mドリンク1杯無料",
}


def record(cur, benefit_id, event, now):
    cur.execute(
        "INSERT INTO benefit_history(benefit_id,event,occurred_at) VALUES (%s,%s,%s)",
        (benefit_id, event, now),
    )


def refresh_membership(cur, user_id, *, at=None):
    if user_id is None:
        return None
    cur.execute("SELECT membership_rank,rank_month FROM users WHERE id=%s FOR NO KEY UPDATE", (user_id,))
    current = cur.fetchone()
    if not current:
        return None
    now = (at or now_jst()).astimezone(JST)
    month = now.date().replace(day=1)
    until = (month + timedelta(days=32)).replace(day=1)
    # PostgreSQL clamps leap days to the last day of the target month.
    # Completion is local cinema time, including showings ending at 24:00.
    cur.execute(
        """WITH valid AS (
            SELECT DISTINCT o.id AS order_id, sh.id AS showing_id, sh.show_date,
                   sh.show_date + sh.end_time AS finished
            FROM orders o
            JOIN reservation_seats rs ON rs.order_id=o.id AND rs.released_at IS NULL
            JOIN showings sh ON sh.id=rs.showing_id
            WHERE o.user_id=%s AND o.order_status='paid'
              AND (SELECT payment_status FROM payments WHERE order_id=o.id
                   ORDER BY id DESC LIMIT 1)='paid'
        )
        SELECT count(DISTINCT showing_id) FILTER (
                   WHERE finished BETWEEN local_now - interval '12 months' AND local_now),
               count(DISTINCT order_id) FILTER (WHERE show_date >= %s AND show_date < %s)
        FROM valid CROSS JOIN (SELECT %s::timestamptz AT TIME ZONE 'Asia/Tokyo' AS local_now) t""",
        (user_id, month, until, now),
    )
    visits, monthly = cur.fetchone()
    qualified = [key for key, _, minimum in RANKS if visits >= minimum]
    rank = qualified[-1]
    if (rank, month) != current:
        cur.execute("UPDATE users SET membership_rank=%s, rank_month=%s WHERE id=%s", (rank, month, user_id))
    if monthly >= 3:
        qualified.append("monthly")
    cur.execute(
        """UPDATE membership_benefits SET status='expired'
        WHERE user_id=%s AND benefit_month<%s AND status='available' RETURNING id""",
        (user_id, month),
    )
    for (benefit_id,) in cur.fetchall():
        record(cur, benefit_id, "expired", now)
    cur.execute(
        "SELECT id,kind,status FROM membership_benefits WHERE user_id=%s AND benefit_month=%s",
        (user_id, month),
    )
    existing = {kind: (bid, state) for bid, kind, state in cur.fetchall()}
    for kind in REWARDS:
        previous = existing.get(kind)
        if previous is None:
            if kind in qualified:
                cur.execute(
                    """INSERT INTO membership_benefits(user_id,benefit_month,kind,status,granted_at)
                    VALUES (%s,%s,%s,'available',%s) RETURNING id""",
                    (user_id, month, kind, now),
                )
                record(cur, cur.fetchone()[0], "granted", now)
            continue
        benefit_id, state = previous
        # Earned tier rewards survive a rolling downgrade until month end.
        if kind != "monthly" and state == "available":
            continue
        eligible = kind in qualified
        if state == "used" or eligible == (state == "available"):
            continue
        cur.execute(
            "UPDATE membership_benefits SET status=%s WHERE id=%s",
            ("available" if eligible else "revoked", benefit_id),
        )
        record(cur, benefit_id, "restored" if eligible else "revoked", now)
    return dict(month=month.isoformat(), rank=rank, visits=visits, monthly=monthly,
                ranks=[dict(id=k, label=label, minimum=n, benefit=REWARDS.get(k, "予約履歴を確認"))
                       for k, label, n in RANKS])


def refresh_all():
    with db_conn() as conn:
        ids = conn.execute("SELECT id FROM users WHERE role='USER' ORDER BY id").fetchall()
        conn.commit()
        for (user_id,) in ids:
            with conn.transaction(), conn.cursor() as cur:
                refresh_membership(cur, user_id)


def redeem(cur, user_id, benefit_id):
    now = now_jst()
    refresh_membership(cur, user_id, at=now)
    cur.execute(
        """UPDATE membership_benefits SET status='used',used_at=%s
        WHERE id=%s AND user_id=%s AND benefit_month=%s AND status='available' RETURNING id""",
        (now, benefit_id, user_id, now.date().replace(day=1)),
    )
    if not cur.fetchone():
        return False
    record(cur, benefit_id, "used", now)
    return True


def member_summary(conn, user_id):
    with conn.cursor() as cur:
        summary = refresh_membership(cur, user_id)
        if not summary:
            return None
        cur.execute(
            """SELECT id,kind FROM membership_benefits WHERE user_id=%s AND status='available'
            AND benefit_month=%s ORDER BY id""",
            (user_id, summary["month"]),
        )
        summary["available"] = [dict(id=bid, label=REWARDS[kind]) for bid, kind in cur.fetchall()]
        cur.execute(
            """SELECT b.benefit_month,b.kind,h.event,h.occurred_at
            FROM membership_benefits b JOIN benefit_history h ON b.id=h.benefit_id
            WHERE b.user_id=%s ORDER BY h.id DESC""",
            (user_id,),
        )
        summary["history"] = [
            dict(month=m.isoformat(), label=REWARDS[k], event=e, at=t.isoformat())
            for m, k, e, t in cur.fetchall()
        ]
        return summary
