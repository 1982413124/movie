import "./seats.css";

export default function SeatMap({
  seatRows,
  selectedSeatIds,
  selectedScreening,
  onSeatClick,
  disabled = false,
}) {
  const columns = seatRows[0]?.seats.map((seat) => seat.column) ?? [];
  const seatGridStyle = { "--seat-columns": columns.length };

  return (
    <div className="seat-hall p-6">
      <SeatMapHeader selectedScreening={selectedScreening} />

      <div className="auditorium">
        <div className="screen-edge">
          スクリーン
        </div>

        <p id="seat-scroll-hint" className="mb-3 text-xs font-semibold lg:hidden">
          座席表は横にスクロールできます。
        </p>
        <div
          className="seat-pan overflow-x-auto"
          role="region" aria-label="座席表"
          aria-describedby="seat-scroll-hint"
          tabIndex={0}
        >
          <div className="seat-block" style={seatGridStyle}>
            <div
              className="seat-grid mb-3 grid gap-x-2 text-center font-mono text-[11px] text-[var(--text-muted)] lg:gap-x-1"
              style={seatGridStyle}
            >
              <span />
              {columns.map((column) => (
                <span key={column}>{column}</span>
              ))}
            </div>

            <div className="grid gap-y-2">
              {seatRows.map((row) => (
                <SeatRow
                  key={row.row}
                  row={row}
                  selectedSeatIds={selectedSeatIds}
                  onSeatClick={onSeatClick}
                  seatGridStyle={seatGridStyle}
                  disabled={disabled}
                />
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function SeatMapHeader({ selectedScreening }) {
  return (
    <div className="mb-5 flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
      <div>
        <h2 className="text-lg font-black uppercase tracking-[0.08em] text-[var(--text-primary)]">
          {selectedScreening.theaterName}
        </h2>
        <p className="mt-1 text-xs text-[var(--text-muted)]">
          空席のみ複数選択できます。選択済みの座席は再度押すと解除されます。
        </p>
      </div>

      <div className="seat-legend">
        <LegendChip state="free" label="利用可能" />
        <LegendChip state="reserved" label="予約済み" mark="×" />
        <LegendChip state="held" label="仮押さえ中" mark="仮" />
        <LegendChip state="chosen" label="選択中" mark="✓" />
      </div>
    </div>
  );
}

function LegendChip({ state, label, mark }) {
  return (
    <span>
      <span className="seat" data-state={state} aria-hidden="true">{mark}</span>
      {label}
    </span>
  );
}

function SeatRow({ row, selectedSeatIds, onSeatClick, seatGridStyle, disabled }) {
  return (
    <div
      className="seat-grid grid items-center gap-x-2 lg:gap-x-1"
      style={seatGridStyle}
    >
      <span className="font-mono text-[11px] font-semibold text-[var(--text-muted)]">
        {row.row}
      </span>
      {row.seats.map((seat) => (
        <SeatButton
          key={seat.id}
          seat={seat}
          isSelected={selectedSeatIds.includes(seat.id)}
          onSeatClick={onSeatClick}
          disabled={disabled}
        />
      ))}
    </div>
  );
}

function SeatButton({ seat, isSelected, onSeatClick, disabled }) {
  const isReserved = seat.status === "reserved";
  const isHeld = seat.status === "held";

  return (
    <button
      type="button"
      disabled={disabled || isReserved}
      aria-pressed={isSelected}
      aria-label={`${seat.label || seat.id} ${
        isReserved ? "予約済み" : isHeld ? "仮押さえ中・残り時間を確認" : isSelected ? "選択中" : "利用可能"
      }`}
      onClick={() => onSeatClick(seat)}
      className="seat focus-visible:outline-[var(--selection-border)]"
      data-state={isReserved ? "reserved" : isHeld ? "held" : isSelected ? "chosen" : "free"}
    >
      {isReserved ? "×" : isHeld ? "仮" : isSelected ? "✓" : seat.column}
    </button>
  );
}
