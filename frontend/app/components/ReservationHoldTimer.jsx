"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { hasAllHeldSeats, readSeatHolds, secondsRemaining } from "@/lib/seatHolds.mjs";
import { useSeatHoldClock } from "@/lib/use-seat-hold-clock";

export default function ReservationHoldTimer({ draft, onReady }) {
  const [snapshot, setSnapshot] = useState(null);
  const [error, setError] = useState("");
  const showingId = draft?.screeningId;
  const now = useSeatHoldClock(snapshot?.server_now);
  const ready = snapshot?.showingId === showingId && !error && hasAllHeldSeats(snapshot, draft?.seatIds, now);
  useEffect(() => { onReady?.(Boolean(ready)); }, [onReady, ready]);
  useEffect(() => {
    if (!showingId) return;
    const controller = new AbortController();
    let pending = false;
    const refresh = async () => {
      if (pending || controller.signal.aborted) return;
      pending = true;
      try {
        const result = await readSeatHolds(showingId, controller.signal);
        if (!controller.signal.aborted) { setSnapshot({ ...result, showingId }); setError(""); }
      } catch {
        if (!controller.signal.aborted) setError("仮押さえの状態を確認できません。通信状態を確認してください。");
      } finally { pending = false; }
    };
    void refresh();
    const timer = setInterval(() => { if (!document.hidden) void refresh(); }, 5000);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      controller.abort(); clearInterval(timer);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [showingId]);

  if (ready) return <HoldCountdown remaining={secondsRemaining(snapshot.expires_at, now)} />;
  return <section className="hold-clock">
      <p role="status" className="text-sm text-[var(--danger)]">{error || (snapshot?.showingId === showingId ? "仮押さえ期限が切れたか、座席の選択が変更されました。" : "仮押さえの残り時間を確認しています…")}
        <Link className="ml-3 underline underline-offset-4" href={showingId ? `/seats?showingId=${encodeURIComponent(showingId)}` : "/seats"}>座席を選び直す</Link></p>
  </section>;
}

export function HoldCountdown({ remaining }) {
  const minutes = String(Math.floor(remaining / 60)).padStart(2, "0");
  const seconds = String(remaining % 60).padStart(2, "0");
  return <div className="hold-clock" data-urgent={remaining <= 120}>
    座席仮押さえ中<span role="timer" aria-live="off">残り {minutes}:{seconds}</span>
  </div>;
}
