"use client";

import Link from "next/link";
import { useState } from "react";
import { cinemaApi } from "@/lib/cinema-api";
import { useAdminData } from "./useAdminData";
import { useNotice } from "./AdminShell";
import { ErrorState, LoadingRows } from "./Shared";
import { ReservationDetail } from "./Reservations";

type Member = {
  id: number;
  name: string;
  member_code: string;
  email: string;
  created_at: string;
  points: number;
};
type Detail = {
  user: Member;
  membership: {
    rank: string;
    amount: number;
    visits: number;
    month: string;
    monthly: number;
    available: { id: number; label: string }[];
    history: { at: string; label: string; event: string; month: string }[];
  };
  reservations: { id: number; order_num: string; total_amount: number }[];
};
const ranks: Record<string, string> = {
  bronze: "ブロンズ",
  silver: "シルバー",
  gold: "ゴールド",
  platinum: "プラチナ",
};
const events: Record<string, string> = {
  granted: "付与",
  used: "利用",
  revoked: "取消",
  restored: "再有効化",
  expired: "期限切れ",
};

export function Members() {
  const [code, setCode] = useState("");
  const { data, error, reload } = useAdminData<{ members: Member[] }>(
    "members?code=" + encodeURIComponent(code),
  );
  return (
    <div className="admin-page-enter">
      <div className="admin-page-heading">
        <div>
          <p className="eyebrow">MEMBERS</p>
          <h1>会員管理</h1>
          <p className="admin-muted">未入力時は新しい会員から100件を表示します。</p>
        </div>
      </div>
      <form
        className="desk-search"
        onSubmit={(e) => {
          e.preventDefault();
          setCode(String(new FormData(e.currentTarget).get("code")).trim());
        }}
      >
        <label className="admin-field">
          会員ID
          <input name="code" maxLength={20} />
        </label>
        <button className="admin-button primary">検索</button>
      </form>
      {error ? (
        <ErrorState message={error} retry={reload} />
      ) : !data ? (
        <LoadingRows />
      ) : (
        <div className="operation-list">
          {data.members.map((m) => (
            <article className="operation-row" key={m.id}>
              <div>
                <p>{m.member_code}</p>
                <h3>{m.name}</h3>
              </div>
              <Link className="admin-button secondary" href={`/admin/members/${m.id}`}>
                会員詳細
              </Link>
            </article>
          ))}
          {!data.members.length && <p>該当する会員はいません。</p>}
        </div>
      )}
    </div>
  );
}

export function MemberDetail({ id, csrf }: { id: string; csrf: string }) {
  const { data, error, reload } = useAdminData<Detail>("members/" + id);
  const [order, setOrder] = useState<number>();
  const [busy, setBusy] = useState(false);
  const notify = useNotice();
  async function redeemReward(benefitId: number, label: string) {
    if (busy || !window.confirm(label + "を引き渡して利用済みにしますか？")) return;
    setBusy(true);
    try {
      await cinemaApi(`admin/members/${id}/benefits/${benefitId}/use`, { method: "POST" }, csrf);
      notify("特典を利用しました。");
    } catch (cause) {
      notify((cause as Error).message, true);
    } finally {
      await reload();
      setBusy(false);
    }
  }
  if (error) return <ErrorState message={error} retry={reload} />;
  if (!data) return <LoadingRows />;
  const { user, membership: m } = data;
  return (
    <div className="admin-page-enter">
      <Link className="back-link" href="/admin/members">
        会員管理へ
      </Link>
      <div className="admin-page-heading">
        <div>
          <p className="eyebrow">MEMBER · {user.member_code}</p>
          <h1>{user.name}</h1>
          <p className="admin-muted">
            {user.email}　登録日 {user.created_at?.slice(0, 10)}　{user.points}ポイント
          </p>
        </div>
      </div>
      <section className="form-panel desk-form">
        <h2>
          {m.month.slice(0, 7)} のランク　{ranks[m.rank]}
        </h2>
        <p>
          支払額 {m.amount.toLocaleString()}円　来館 {m.visits}回　今月上映の支払済み予約 {m.monthly}件
        </p>
        <h3>利用できる特典</h3>
        {m.available.map((b) => (
          <div className="desk-actions" key={b.id}>
            {b.label}
            <button
              className="admin-button secondary"
              disabled={busy}
              onClick={() => redeemReward(b.id, b.label)}
            >
              利用する
            </button>
          </div>
        ))}
        {!m.available.length && <p>利用できる特典はありません。</p>}
      </section>
      <section className="form-panel desk-form">
        <h2>特典履歴</h2>
        {m.history.map((h, i) => (
          <p key={i}>
            {new Date(h.at).toLocaleString("ja-JP", { timeZone: "Asia/Tokyo" })}　{events[h.event]}　{h.label}
            （{h.month.slice(0, 7)}分）
          </p>
        ))}
        {!m.history.length && <p>履歴はありません。</p>}
      </section>
      <section className="form-panel desk-form">
        <h2>予約履歴</h2>
        {data.reservations.map((r) => (
          <div key={r.id} className="desk-actions">
            {r.order_num}　¥{r.total_amount.toLocaleString()}
            <button className="text-button" onClick={() => setOrder(r.id)}>
              予約詳細
            </button>
          </div>
        ))}
        {!data.reservations.length && <p>履歴はありません。</p>}
      </section>
      {order !== undefined && <ReservationDetail id={order} close={() => setOrder(undefined)} />}
    </div>
  );
}
