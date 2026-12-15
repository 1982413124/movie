"use client";

import { useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { cinemaApi } from "@/lib/cinema-api";
import type { AdminSession, Movie, Screen, Showing } from "@/lib/cinema-types";
import { japanDate } from "@/lib/movie-domain.mjs";
import { useNotice } from "./AdminShell";
import { ErrorState, LoadingRows } from "./Shared";
import Icon from "./Icon";
import AutoSchedulePanel from "./AutoSchedulePanel";
import { useAdminData } from "./useAdminData";

type Data = {
  screens: Screen[];
  showings: Showing[];
  layouts: Record<string, [number, number]>;
  theaters: { id: number; theater_name: string }[];
  tickets: { id: string; label: string; current_price: number }[];
};

export default function Operations({
  session,
  view,
}: {
  session: AdminSession;
  view: "schedule" | "screens";
}) {
  const { data, error, reload } = useAdminData<Data>("operations");
  const [editing, setEditing] = useState<Showing>();
  const [formError, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [date, setDate] = useState("");
  const formRef = useRef<HTMLFormElement>(null);
  const notify = useNotice();
  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !data) return;
    const form = new FormData(event.currentTarget);
    const prices: Record<string, number> = {};
    for (const ticket of data.tickets) {
      const value = form.get("price-" + ticket.id);
      if (value) prices[ticket.id] = Number(value);
    }
    const payload =
      view === "screens"
        ? { name: form.get("name"), layout: form.get("layout"), theater_id: Number(form.get("theater")) }
        : {
            movie_id: form.get("movie"),
            screen_id: form.get("screen"),
            show_date: form.get("date"),
            start_time: form.get("time"),
            updated_at: editing?.updated_at,
            prices,
          };
    const path = view === "screens" ? "screens" : editing ? "showings/" + editing.id : "showings";
    setBusy(true);
    setError("");
    try {
      await cinemaApi(
        "admin/" + path,
        { method: editing ? "PUT" : "POST", body: JSON.stringify(payload) },
        session.csrf_token,
      );
      notify(view === "screens" ? "スクリーンと座席を登録しました。" : "上映回を保存しました。");
      formRef.current?.reset();
      setEditing(undefined);
      if (date && view === "schedule") setDate(String(form.get("date")));
      await reload();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (error) return <ErrorState message={error} retry={reload} />;
  if (!data) return <LoadingRows />;
  const title = view === "screens" ? "スクリーン" : "上映スケジュール";
  const edit = (showing?: Showing) => {
    setEditing(showing);
    setError("");
    formRef.current?.scrollIntoView({ block: "center" });
  };
  return (
    <div className="admin-page-enter">
      <div className="admin-page-heading">
        <div>
          <p className="eyebrow">THEATER OPERATIONS</p>
          <h1>{title}</h1>
          <p className="admin-muted">
            {view === "schedule"
              ? "日付とスクリーンを選び、上映回と料金を設定します。"
              : "座席数は選択した配置から計算します。"}
          </p>
        </div>
      </div>
      {view === "screens" ? (
        <>
          <form className="form-panel desk-form" onSubmit={save} ref={formRef}>
            <h2>スクリーンを登録</h2>
            <div className="desk-fields">
              <label className="admin-field">
                劇場
                <select name="theater" required>
                  {data.theaters.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.theater_name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="admin-field">
                スクリーン名
                <input name="name" required maxLength={100} />
              </label>
              <label className="admin-field">
                座席配置
                <select name="layout" required defaultValue="">
                  <option disabled value="">
                    配置を選択
                  </option>
                  {Object.entries(data.layouts).map(([id, [rows, cols]]) => (
                    <option key={id} value={id}>
                      {rows}列 × {cols}席（計{rows * cols}席）
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {!data.theaters.length && <p>劇場が登録されていません。</p>}
            {formError && (
              <p role="alert" className="admin-inline-error">
                {formError}
              </p>
            )}
            <button className="admin-button primary" disabled={busy || !data.theaters.length}>
              座席を一括生成して登録
            </button>
          </form>
          <div className="operations-grid">
            {data.screens.map((screen) => (
              <section className="screen-card" key={screen.id}>
                <Icon name="screen" size={34} />
                <p className="eyebrow">{screen.theater_name}</p>
                <h2>{screen.name}</h2>
                <strong>{screen.seat_count}</strong>
                <small>席</small>
              </section>
            ))}
          </div>
        </>
      ) : (
        <Schedule
          {...{ editing, edit, data, formRef, formError, busy, save, reload, date, setDate }}
          csrf={session.csrf_token}
        />
      )}
    </div>
  );
}

function Schedule({
  data,
  csrf,
  editing,
  edit,
  date,
  setDate,
  formRef,
  formError,
  busy,
  save,
  reload,
}: {
  data: Data;
  csrf: string;
  editing?: Showing;
  edit: (s?: Showing) => void;
  date: string;
  setDate: (v: string) => void;
  formRef: React.RefObject<HTMLFormElement | null>;
  formError: string;
  busy: boolean;
  save: (e: React.FormEvent<HTMLFormElement>) => Promise<void>;
  reload: () => Promise<void>;
}) {
  const [limit,setLimit] = useState(80);
  const catalog = useAdminData<{ movies: Movie[] }>("movies");
  const missing = useSearchParams().get("issue") === "missing";
  if (catalog.error) return <ErrorState message={catalog.error} retry={catalog.reload} />;
  if (!catalog.data) return <LoadingRows />;
  const movies = catalog.data.movies;
  const today = japanDate();
  const visible = data.showings.filter((s) => (date ? s.show_date === date : s.show_date >= today));
  const locked = editing && (editing.has_reservations || editing.held_count > 0);
  const outstanding = !missing
    ? []
    : movies.filter(
        (movie) =>
          movie.is_published &&
          movie.status === "NOW_SHOWING" &&
          !data.showings.some(
            (s) =>
              s.movie_id === movie.id &&
              new Date(s.show_date + "T" + s.start_time + "+09:00").getTime() > Date.now(),
          ),
      );
  return (
    <>
      {missing && (
        <div className="form-panel desk-form">
          <h2>今後の上映回がない作品</h2>
          {outstanding.map((m) => (
            <p key={m.id}>{m.title}</p>
          ))}
          {!outstanding.length && "該当なし"}
        </div>
      )}
      <AutoSchedulePanel screens={data.screens} movies={movies} csrf={csrf} onComplete={reload} />
      <form className="form-panel desk-form" key={editing?.id ?? "new"} onSubmit={save} ref={formRef}>
        <h2>{editing ? "上映回を編集" : "上映回を追加"}</h2>
        <p>終了時刻は作品の長さから計算します。前後の上映とは20分以上空けてください。</p>
        {locked && <p>予約履歴または仮押さえがあるため、料金のみ変更できます。</p>}
        <div className="desk-fields">
          <label className="admin-field">
            作品
            <select required name="movie" defaultValue={editing?.movie_id ?? ""}>
              <option value="">作品を選択</option>
              {movies
                .filter((m) => !locked || m.id === editing.movie_id)
                .map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.title}
                  </option>
                ))}
            </select>
          </label>
          <label className="admin-field">
            スクリーン
            <select required name="screen" defaultValue={editing?.screen_id ?? ""}>
              <option value="">スクリーンを選択</option>
              {data.screens
                .filter((s) => !locked || s.id === editing.screen_id)
                .map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} · {s.seat_count}席
                  </option>
                ))}
            </select>
          </label>
          <label className="admin-field">
            上映日
            <input
              name="date"
              type="date"
              required
              readOnly={locked}
              min={today}
              defaultValue={editing?.show_date ?? today}
            />
          </label>
          <label className="admin-field">
            開始時刻
            <input
              name="time"
              type="time"
              required
              readOnly={locked}
              defaultValue={editing?.start_time.slice(0, 5) ?? "10:00"}
            />
          </label>
        </div>
        <h3>個別価格（円）</h3>
        <p>空欄は既定価格です。0円も設定できます。購入済みの料金は変わりません。</p>
        <div className="desk-fields">
          {data.tickets.map((t) => (
            <label key={t.id} className="admin-field">
              {t.label}（既定 {t.current_price.toLocaleString()}円）
              <input
                type="number"
                min={0}
                max={1000000}
                step={1}
                name={"price-" + t.id}
                defaultValue={editing?.prices?.[t.id] ?? ""}
                placeholder="既定価格"
              />
            </label>
          ))}
        </div>
        {formError && (
          <p role="alert" className="admin-inline-error">
            {formError}
          </p>
        )}
        <div className="desk-actions">
          <button className="admin-button primary" disabled={busy}>
            {editing ? "上映回を更新" : "上映回を登録"}
          </button>
          {editing && (
            <button className="admin-button secondary" type="button" disabled={busy} onClick={() => edit()}>
              編集をやめる
            </button>
          )}
        </div>
      </form>
      <label className="admin-field">
        上映日で絞り込み
        <input type="date" value={date} onChange={(e) => {setDate(e.target.value);setLimit(80)}} />
      </label>
      <div className="operation-list">
        {visible.slice(0,limit).map((s) => (
          <article className="operation-row" key={s.id}>
            <div>
              <p>
                {s.show_date}　{s.start_time.slice(0, 5)}〜{s.end_time.slice(0, 5)}　{s.screen_name}
              </p>
              <h3>{s.movie_title}</h3>
              <p>
                予約 {s.reserved_count}席　仮押さえ {s.held_count}席　個別価格{" "}
                {Object.keys(s.prices ?? {}).length}種
              </p>
            </div>
            <button className="admin-button secondary" disabled={busy} onClick={() => edit(s)}>
              編集
            </button>
          </article>
        ))}
        {visible.length>limit&&<button className="admin-button secondary" onClick={()=>setLimit(limit+80)}>さらに表示（残り{visible.length-limit}回）</button>}
        {!visible.length && <p>上映回はありません。</p>}
      </div>
    </>
  );
}
