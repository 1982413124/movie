import "./seats.css";

export default function SeatMap({
  seatRows,
  selectedSeatIds,
  selectedScreening,
  onSeatClick,
  disabled = false,
  started = false,
}) {
  const columns = Math.max(0, ...seatRows.map(row => row.seats.length));
  const wing = { 20: 5, 15: 4, 10: 3 }[columns];
  const standard = seatRows.length === ({ 20: 10, 15: 8, 10: 7 })[columns] && seatRows.every(row => row.seats.length === columns &&
    row.seats.every((seat, index) => Number(seat.column) === index + 1));
  const seatGridStyle = { "--seat-columns": columns };

  return (
    <div className="seat-hall">
      <SeatMapHeader selectedScreening={selectedScreening} />

      <div className="auditorium">
        <div className="screen-edge">
          スクリーン
        </div>

        <p id="seat-scroll-hint" className="mb-3 text-xs font-semibold lg:hidden">
          座席表は横にスクロールできます。
        </p>
        <div
          className="seat-pan"
          role="region" aria-label="座席表"
          aria-describedby="seat-scroll-hint"
          tabIndex={0}
        >
          <div className="seat-block" data-aisles={standard ? wing : undefined} style={seatGridStyle}>
            <div className="seat-rows">
              {seatRows.map((row) => (
                <SeatRow
                  key={row.row}
                  row={row}
                  selectedSeatIds={selectedSeatIds}
                  onSeatClick={onSeatClick}
                  started={started}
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
    <div className="hall-heading">
      <h2>{selectedScreening.theaterName}</h2>
      <div className="seat-legend">
        <LegendChip state="free" label="空席" mark="1" />
        <LegendChip state="reserved" label="予約済み" mark="×" />
        <LegendChip state="held" label="仮押さえ中" mark="仮" />
        <LegendChip state="unavailable" label="選択不可" mark="－" />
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

function SeatRow({ row, selectedSeatIds, onSeatClick, started, disabled }) {
  return (
    <div className="seat-grid">
      <span className="row-letter">
        {row.row}
      </span>
      {row.seats.map((seat) => (
        <SeatButton
          key={seat.id}
          seat={seat}
          started={started}
          isSelected={selectedSeatIds.includes(seat.id)}
          onSeatClick={onSeatClick}
          disabled={disabled}
        />
      ))}
    </div>
  );
}

function SeatButton({ seat, isSelected, onSeatClick, disabled, started }) {
  const unavailable = started && seat.status === "available";
  const isReserved = seat.status === "reserved";
  const isHeld = seat.status === "held";

  return (
    <button
      type="button"
      disabled={disabled || isReserved || unavailable}
      aria-pressed={isSelected}
      aria-label={`${seat.label || seat.id} ${
        unavailable ? "選択不可" : isReserved ? "予約済み" : isHeld ? "仮押さえ中・残り時間を確認" : isSelected ? "選択中" : "利用可能"
      }`}
      onClick={() => onSeatClick(seat)}
      className="seat focus-visible:outline-[var(--selection-border)]"
      data-state={unavailable ? "unavailable" : isReserved ? "reserved" : isHeld ? "held" : isSelected ? "chosen" : "free"}
    >
      {unavailable ? "－" : isReserved ? "×" : isHeld ? "仮" : isSelected ? "✓" : seat.column}
    </button>
  );
}
