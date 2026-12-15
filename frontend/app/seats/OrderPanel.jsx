import panelStyles from "../components/BookingSidePanel.module.css";
import Link from "next/link";
import { ticketTypes } from "@/lib/seatSelection.mjs";
import { formatPrice } from "./formatters";

export default function OrderPanel({
  error,
  isProceedDisabled = false,
  onProceed,
  onTicketQuantityChange,
  summary,
  selectedSeatIds,
  ticketCounts,
  ticketSelection,
  validationAttempt = 0,
  availableTicketTypes = ticketTypes,
  movieId,
  expired,
}) {
  const ticketCount = ticketSelection.totalQuantity;
  const totalPrice = ticketSelection.totalPrice;
  const hasError = Boolean(error);

  return (
    <aside className={panelStyles.panel}>
      {summary}
      <div className="seat-choice">
        <strong>選択座席</strong>
        <Link href={movieId ? `/movie-detail?movieId=${encodeURIComponent(movieId)}` : "/movie-detail"} className="shrink-0 text-xs font-bold text-[var(--accent)] underline underline-offset-4">上映回を変更</Link>
      </div>
      <p className="seat-labels" aria-live="polite">{selectedSeatIds.join("、") || (expired ? "仮押さえ期限が切れました。座席を選び直してください。" : "未選択")}</p>
      <TicketTypeControls
        availableTicketTypes={availableTicketTypes}
        onTicketQuantityChange={onTicketQuantityChange}
        ticketCounts={ticketCounts}
      />
      <div className="booking-total"><span>チケット合計</span><strong>{formatPrice(totalPrice)}</strong></div>
      <p
        key={hasError ? validationAttempt : "ticket-hint"}
        aria-live="polite"
        className={`my-2 text-sm ${
          hasError ? "ticket-warning-shake text-[var(--danger)]" : "text-[var(--text-muted)]"
        }`}
      >
        {error || <>{selectedSeatIds.length}席 ／ {ticketCount}枚　{ticketCount === selectedSeatIds.length
          ? ticketCount ? "✓ 枚数が一致しています" : "座席と券種を選んでください"
          : "座席数と枚数を合わせてください"}</>}
      </p>

      <button
        type="button"
        onClick={onProceed}
        disabled={isProceedDisabled}
        className="cinema-button w-full focus-visible:outline-[var(--selection-border)]"
      >
        {isProceedDisabled ? "空席情報を確認中" : "フード選択へ進む"}
      </button>
    </aside>
  );
}

function TicketTypeControls({ onTicketQuantityChange, ticketCounts, availableTicketTypes }) {
  return (
    <div className="ticket-list">
      <h2 className="font-bold">券種・枚数</h2>
      <div>
        {availableTicketTypes.map((ticketType) => {
          const quantity = ticketCounts[ticketType.id] ?? 0;

          return (
            <div
              key={ticketType.id}
              className="grid grid-cols-[minmax(0,1fr)_116px] items-center gap-3 py-1"
            >
              <div className="min-w-0">
                <p className="text-sm font-semibold text-[var(--text-primary)]">{ticketType.label}</p>
                <p className="mt-0.5 font-mono text-xs text-[var(--text-muted)]">
                  {formatPrice(ticketType.price)}
                </p>
              </div>
              <div className="rounded overflow-hidden grid grid-cols-[44px_28px_44px] items-center border border-[var(--border-subtle)] bg-[var(--surface-bg)]">
                <button
                  type="button"
                  aria-label={`${ticketType.label}を減らす`}
                  onClick={() => onTicketQuantityChange(ticketType.id, -1)}
                  disabled={quantity === 0}
                  className="grid h-9 place-items-center text-lg font-semibold text-[var(--text-secondary)] transition-colors hover:bg-[var(--surface-muted)] disabled:cursor-not-allowed disabled:opacity-35"
                >
                  -
                </button>
                <span className="grid h-9 place-items-center bg-[var(--surface-muted)] font-mono text-sm font-black text-[var(--text-primary)]">
                  {quantity}
                </span>
                <button
                  type="button"
                  aria-label={`${ticketType.label}を増やす`}
                  onClick={() => onTicketQuantityChange(ticketType.id, 1)}
                  className="grid h-9 place-items-center bg-[var(--button-bg)] text-lg font-semibold text-white transition-colors hover:bg-[var(--button-hover)]"
                >
                  +
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
