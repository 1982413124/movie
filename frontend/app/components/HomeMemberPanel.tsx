"use client";

import { cinemaApi } from "@/lib/cinema-api";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { storeMemberAccount, logoutAccount } from "@/lib/authStorage.mjs";
import { readMemberSession, signOutMember, isMemberAuthError } from "@/lib/member-api.mjs";
import { fetchReservationHistories } from "@/lib/purchaseHistoryApi.mjs";
import { toast } from "@/lib/toast-store.mjs";
import { useToastError } from "@/lib/use-toast-error";
import { findNextReservation } from "@/lib/reservationExperience.mjs";
import type { MemberRankSummary } from "./MemberRankPanel";
import type { TicketHistory } from "@/lib/reservationHistoryTypes";

import MemberPass from "./MemberPass";

type Account = {
  createdAt?: string;
  email?: string;
  name?: string;
  nickname?: string;
  phone?: string;
};

type LoadState = "error" | "loading" | "ready";

export default function HomeMemberPanel() {
  const router = useRouter();
  const [account, setAccount] = useState<Account | null | undefined>(undefined);
  const [histories, setHistories] = useState<TicketHistory[]>([]);
  const [logoutError, setLogoutError] = useState("");
  const [rankSummary, setRankSummary] = useState<MemberRankSummary | null>(null);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [historyFailed, setHistoryFailed] = useState(false);
  useToastError(logoutError);

  const loadReservations = useCallback((email: string) => {
    setLoadState("loading");
    setHistoryFailed(false);
    void cinemaApi<MemberRankSummary>("member/benefits").then(summary => {
      setRankSummary(summary);
      setLoadState("ready");
    }).catch(() => setLoadState("error"));
    void fetchReservationHistories(email).then(setHistories).catch(() => setHistoryFailed(true));
  }, []);

  useEffect(() => {
    let active = true;
    readMemberSession().then(({ user }) => {
      if (!active) return;
      const currentAccount = storeMemberAccount(window.localStorage, user);
      setAccount(currentAccount);
      void loadReservations(currentAccount.email);
    }).catch((error) => {
      if (!active) return;
      if (isMemberAuthError(error)) logoutAccount(window.localStorage);
      else toast.error("ログイン情報を確認できませんでした。もう一度お試しください。");
      setAccount(null);
    });
    return () => { active = false; };
  }, [loadReservations]);

  if (account === undefined || !account) {
    return null;
  }

  const memberName = account.nickname || account.name || "会員";
  const nextReservation = findNextReservation(histories) as TicketHistory | null;
  const retryReservations = () => account.email && void loadReservations(account.email);
  const handleLogout = async () => {
    try { await signOutMember(); }
    catch { setLogoutError("ログアウトできませんでした。もう一度お試しください。"); return; }
    logoutAccount(window.localStorage);
    setAccount(null);
    router.replace("/");
  };

  return (
    <section aria-labelledby="member-home-title" className="member-home">
      <h2 id="member-home-title" className="sr-only">会員ホーム</h2>
      {logoutError && <p role="alert">{logoutError}</p>}
      {historyFailed && <p role="alert">予約を取得できませんでした。
        <button className="underline" onClick={retryReservations}>もう一度読み込む</button></p>}
      {nextReservation && <div className="member-next">
        <div className="min-w-0">
          <p className="text-xs font-bold text-[var(--accent)]">次の予約</p>
          <h3 className="my-1 font-bold">{nextReservation.movieTitle}</h3>
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            <span>{nextReservation.showtime}</span>
            <span>{nextReservation.screen}</span>
            <span>座席 {nextReservation.seats.map((seat, i) =>
              <span className="whitespace-nowrap" key={seat}>{i > 0 && "、"}{seat}</span>)}</span>
          </p>
        </div>
        <Link href={`/mypage?view=history&reservation=${encodeURIComponent(nextReservation.id)}`}>予約詳細を見る</Link>
      </div>}
      <MemberPass benefitState={loadState} createdAt={account.createdAt} email={account.email}
        memberName={memberName} onLogout={handleLogout} onRetry={retryReservations}
        phone={account.phone} rankSummary={rankSummary} />
      <nav aria-label="会員機能" className="mt-5 flex gap-6 border-t border-[var(--border-soft)] pt-4 text-sm font-bold">
        <Link href="/mypage">マイページ</Link>
        <Link href="/mypage?view=history">予約履歴</Link>
      </nav>
    </section>
  );
}
