"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { useAdminData } from "./useAdminData";
import { Dialog, ErrorState, LoadingRows } from "./Shared";

type Order = {
  id: number;
  order_num: string;
  user_id: number | null;
  member_code: string | null;
  email: string | null;
  total_amount: number;
  subtotal_amount: number;
  coupon_code: string | null;
  coupon_discount_amount: number;
  points_used: number;
  order_status: string;
  created_at: string;
  seat_count: number;
  movie_title: string | null;
};
type Detail = Order & {
  seats: {
    seat_label: string;
    show_date: string;
    showing_time: string;
    screen_name: string;
    ticket_type_label: string;
    price_at_purchase: number;
  }[];
  foods: { name: string; quantity: number; subtotal: number }[];
  payments: { payment_status: string; payment_amount: number }[];
  emails: {
    event_type: string;
    status: string;
    attempts: number;
    last_error: string | null;
    next_attempt_at: string;
  }[];
};

const statuses: Record<string, string> = {
  paid: "支払済み",
  pending: "決済待ち",
  cancelled: "キャンセル",
  expired: "期限切れ",
  refunded: "返金済み",
  failed: "失敗",
  unpaid: "未払い",
};
const stamp = (iso: string) => new Date(iso).toLocaleString("ja-JP", { timeZone: "Asia/Tokyo" });
const yen = (amount: number) => "¥" + amount.toLocaleString("ja-JP");

export function ReservationDetail({ id, close }: { id: number; close: () => void }) {
  const { data: r, error, reload } = useAdminData<Detail>("reservations/" + id);
  return (
    <Dialog title="予約詳細" onClose={close}>
      {error ? (
        <ErrorState message={error} retry={reload} />
      ) : !r ? (
        <LoadingRows />
      ) : (
        <div className="desk-detail">
          <div>
            <p>
              {r.order_num}　{statuses[r.order_status]}
            </p>
            <h3>{r.movie_title ?? "フード注文"}</h3>
          </div>
          <dl>
            <div>
              <dt>予約者</dt>
              <dd>
                {r.user_id === null ? (
                  "ゲスト"
                ) : (
                  <Link className="text-button" href={`/admin/members/${r.user_id}`}>
                    会員詳細 · {r.member_code}
                  </Link>
                )}
              </dd>
            </div>
            <div>
              <dt>連絡先</dt>
              <dd>{r.email || "未登録"}</dd>
            </div>
            <div>
              <dt>予約日時</dt>
              <dd>{stamp(r.created_at)}</dd>
            </div>
          </dl>
          {r.seats.map((s, i) => (
            <p key={i}>
              {s.show_date} {s.showing_time}　{s.screen_name}　{s.seat_label}　{s.ticket_type_label}{" "}
              {yen(s.price_at_purchase)}
            </p>
          ))}
          {r.foods.map((f, i) => (
            <p key={i}>
              {f.name} × {f.quantity}　{yen(f.subtotal)}
            </p>
          ))}
          <dl>
            <div>
              <dt>小計</dt>
              <dd>{yen(r.subtotal_amount)}</dd>
            </div>
            {r.coupon_code && (
              <div>
                <dt>{r.coupon_code}</dt>
                <dd>−{yen(r.coupon_discount_amount)}</dd>
              </div>
            )}
            {r.points_used > 0 && (
              <div>
                <dt>ポイント</dt>
                <dd>−{yen(r.points_used)}</dd>
              </div>
            )}
            <div>
              <dt>購入金額</dt>
              <dd>{yen(r.total_amount)}</dd>
            </div>
            {r.payments.map((p, i) => (
              <div key={i}>
                <dt>決済</dt>
                <dd>
                  {statuses[p.payment_status]}　{yen(p.payment_amount)}
                </dd>
              </div>
            ))}
          </dl>
          {r.emails.map((m) => (
            <p key={m.event_type}>
              {m.event_type === "CONFIRMED" ? "予約確認" : "取消通知"}メール{"　"}
              {m.status === "sent"
                ? "送信済み"
                : m.attempts || m.last_error
                  ? `再試行中（${m.last_error ?? m.attempts + "回"}）次回 ${stamp(m.next_attempt_at)}`
                  : "送信待ち"}
            </p>
          ))}
        </div>
      )}
    </Dialog>
  );
}

export default function Reservations({ csrf }: { csrf: string }) {
  const retry = useSearchParams().get("retry") === "1";
  const [filters, setFilters] = useState<Record<string, string>>(retry ? { retry: "1" } : {});
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<number>();
  const { data, error, reload } = useAdminData<{ reservations: Order[]; more: boolean }>(
    "reservations/search",
    csrf,
    JSON.stringify({ ...filters, offset: String(offset) }),
  );
  return (
    <div className="admin-page-enter">
      <div className="admin-page-heading">
        <div>
          <p className="eyebrow">RESERVATIONS</p>
          <h1>予約一覧</h1>
          <p className="admin-muted">メールアドレスは会員とゲストの両方を完全一致で検索します。</p>
        </div>
      </div>
      <form
        className="form-panel desk-form"
        onSubmit={(event) => {
          event.preventDefault();
          setOffset(0);
          setFilters(Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>);
        }}
      >
        <div className="desk-fields">
          <label className="admin-field">
            メールアドレス
            <input type="email" name="email" maxLength={255} />
          </label>
          <label className="admin-field">
            会員ID
            <input name="member_id" />
          </label>
          <label className="admin-field">
            予約番号
            <input name="order_num" />
          </label>
          <label className="admin-field">
            作品名
            <input name="movie" />
          </label>
          <label className="admin-field">
            予約日
            <input name="created_date" type="date" />
          </label>
          <label className="admin-field">
            上映日
            <input name="show_date" type="date" />
          </label>
          <label className="admin-field">
            状態
            <select name="status">
              <option value="">すべて</option>
              {["paid", "pending", "cancelled", "expired"].map((k) => (
                <option key={k} value={k}>
                  {statuses[k]}
                </option>
              ))}
            </select>
          </label>
          <label className="admin-field">
            並び順
            <select name="sort">
              <option value="latest">新しい順</option>
              <option value="oldest">古い順</option>
            </select>
          </label>
        </div>
        <div className="desk-actions">
          <button className="admin-button primary">検索</button>
          <label className="desk-check">
            <input name="retry" type="checkbox" value="1" defaultChecked={retry} />
            メール再試行中のみ
          </label>
        </div>
      </form>
      {error ? (
        <ErrorState message={error} retry={reload} />
      ) : !data ? (
        <LoadingRows />
      ) : (
        <div className="operation-list">
          {!data.reservations.length && <p>該当する予約はありません。</p>}
          {data.reservations.map((r) => (
            <article className="operation-row" key={r.id}>
              <div>
                <p>
                  {r.order_num}　{r.user_id === null ? "ゲスト" : "会員 " + r.member_code}　{r.email}
                </p>
                <h3>{r.movie_title || "フード注文"}</h3>
                <p>
                  {stamp(r.created_at)}　{r.seat_count}席　{statuses[r.order_status]}　{yen(r.total_amount)}
                </p>
              </div>
              <button className="admin-button secondary" onClick={() => setSelected(r.id)}>
                予約詳細
              </button>
            </article>
          ))}
          <div className="desk-actions">
            {offset > 0 && (
              <button className="text-button" onClick={() => setOffset(offset - 100)}>
                前の100件
              </button>
            )}
            {data.more && (
              <button className="text-button" onClick={() => setOffset(offset + 100)}>
                次の100件
              </button>
            )}
          </div>
        </div>
      )}
      {selected !== undefined && <ReservationDetail id={selected} close={() => setSelected(undefined)} />}
    </div>
  );
}
