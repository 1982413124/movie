import Link from "next/link";
import { formatCinemaDate } from "@/lib/cinemaDate.mjs";
import TicketPoster from "../components/TicketPoster";
import { getFoodPickupWindow } from "@/lib/reservationExperience.mjs";
import { formatPrice } from "../seats/formatters";

export default function ReservationPanel({ summary, draft }) {
  const dateTime = draft.screeningDate && draft.screeningTime
    ? formatCinemaDate(draft.screeningDate, true) + " " + draft.screeningTime +
      (draft.endTime ? " ～ " + (draft.endDayOffset ? "翌" : "") + draft.endTime : "")
    : summary.screeningDatetime;
  return (
    <section className="bg-[var(--surface-bg)] p-6">
      <div className="ticket-stub grid gap-5 border-b border-[var(--border-subtle)] pb-6 md:grid-cols-[150px_minmax(0,1fr)]">
        <TicketPoster src={summary.moviePoster} title={summary.posterLabel} />
        <dl className="grid content-start gap-1">
          <DetailRow label="作品名" value={summary.movieTitle} />
          <DetailRow label="上映館" value={summary.theaterName} />
          <DetailRow label="上映日時" value={dateTime} />
          <DetailRow label="スクリーン" value={summary.screenName} />
          <DetailRow label="座席" value={summary.seatNum} />
          <DetailRow label="券種" value={summary.ticketSummary + "（計" + summary.ticketNum + "枚）"} />
          <DetailRow label="チケット小計" value={formatPrice(summary.ticketTotalPrice)} />
        </dl>
        <Link className="cinema-text-link" href={`/seats?showingId=${encodeURIComponent(draft.screeningId)}`}>座席・券種を変更</Link>
      </div>

      <FoodSummary summary={summary} />

      <div className="mt-6 flex items-end justify-between gap-4">
        <div>
          <p className="text-sm font-semibold text-[var(--text-primary)]">割引前金額</p>
          <p className="mt-1 text-xs text-[var(--text-muted)]">税込</p>
        </div>
        <p className="font-mono text-xl font-semibold text-[var(--text-primary)]">
          {formatPrice(summary.totalPrice)}
        </p>
      </div>
    </section>
  );
}

function FoodSummary({ summary }) {
  const hasFood = summary.foodItems?.length > 0;
  const pickup = getFoodPickupWindow(summary.showStartAt);

  return (
    <div className="border-b border-[var(--border-subtle)] py-3">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-bold">フード注文</h2>
        <Link className="cinema-text-link" href="/food">フードを変更</Link>
      </div>
      <dl>
        {hasFood ? summary.foodItems.map((item) => (
          <DetailRow
            key={item.id}
            label={`${item.name} x ${item.quantity}`}
            value={formatPrice(item.lineTotal)}
            alignRight
          />
        )) : (
          <DetailRow label="フード" value="注文なし" alignRight />
        )}
        <DetailRow label="フード小計" value={formatPrice(summary.foodTotalPrice)} alignRight />
      </dl>
      {hasFood ? (
        <div className="mt-4 border-l-4 border-[var(--danger)] bg-[var(--selection-soft)] p-4 text-sm leading-6 text-[var(--text-secondary)]">
          <p className="font-bold text-[var(--text-primary)]">受取時間 {pickup.timeLabel}</p>
          <p>受取場所 {pickup.locationLabel}</p>
        </div>
      ) : null}
    </div>
  );
}

function DetailRow({ label, value, alignRight = false }) {
  return (
    <div className={alignRight ? "flex justify-between gap-3 py-1" : "grid grid-cols-[110px_minmax(0,1fr)] gap-2 py-1"}>
      <dt className="text-sm font-semibold text-[var(--text-secondary)]">{label}</dt>
      <dd className={`min-w-0 text-sm text-[var(--text-primary)] ${alignRight ? "text-right" : ""}`}>{value}</dd>
    </div>
  );
}
