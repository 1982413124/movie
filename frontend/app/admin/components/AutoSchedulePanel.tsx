"use client";
import { useCallback, useEffect, useState } from "react";
import { cinemaApi } from "@/lib/cinema-api";
import { japanDate } from "@/lib/movie-domain.mjs";
import type { Movie, Screen } from "@/lib/cinema-types";
import { Dialog } from "./Shared";
import { useNotice } from "./AdminShell";
import "./planning.css";

type Slot = {
  id: string;
  movie: string;
  room: string;
  day: string;
  start: number;
  end: number;
  fixed: boolean;
  manual: boolean;
  existing?: boolean;
  reserved?: boolean;
  held?: boolean;
  clean?: number;
};
type Rule = { min?: number; max?: number; screen?: string; priority?: boolean; from?: number; until?: number };
type Settings = {
  first: string;
  last: string;
  open: number;
  close: number;
  clean: number;
  step: number;
  trailer: number;
  screens: string[];
  rules: Record<string, Rule>;
  windows: Record<string, number[]>;
};
type Plan = {
  id: string;
  version: number;
  settings: Settings;
  existing: Slot[];
  slots: Slot[];
  stale?: boolean;
  result: { seconds?: number; status: string; edited?: boolean; goals: Record<string, Record<string, number>> };
};
type Draft = { id: string; first: string; last: string; count: number; weekly: boolean };
type Props = { movies: Movie[]; screens: Screen[]; csrf: string; onComplete: () => Promise<void> };
const clock = (n: number) => String(Math.floor(n / 60)).padStart(2, "0") + ":" + String(n % 60).padStart(2, "0");
const minute = (s: string) => Number(s.slice(0, 2)) * 60 + Number(s.slice(3, 5));
const path = "admin/plans";

function eligible(m: Movie, first: string, last: string) {
  return (
    m.candidate &&
    m.is_published &&
    m.duration_minutes &&
    m.release_date &&
    m.release_date <= last &&
    m.screening_start &&
    m.screening_start <= last &&
    m.screening_end &&
    m.screening_end >= first &&
    m.release_date <= m.screening_end
  );
}
function defaults(screens: Screen[], movies: Movie[], first = japanDate(), last = first): Settings {
  return {
    first,
    last,
    open: 600,
    close: 1380,
    step: 5,
    clean: 20,
    trailer: 10,
    windows: {},
    screens: screens.filter((s) => s.is_active).map((s) => s.id),
    rules: Object.fromEntries(movies.filter((m) => eligible(m, first, last)).map((m) => [m.id, {}])),
  };
}
function Time({
  value,
  onChange,
  closing = false,
}: {
  value: number;
  onChange: (n: number) => void;
  closing?: boolean;
}) {
  return (
    <input
      type="time"
      value={clock(value % 1440)}
      onChange={(e) => {
        if (e.target.value) onChange(minute(e.target.value) || (closing ? 1440 : 0));
      }}
    />
  );
}

function Conditions({
  cfg,
  set,
  movies,
  screens,
}: {
  cfg: Settings;
  set: (c: Settings) => void;
  movies: Movie[];
  screens: Screen[];
}) {
  const candidates = movies
    .filter((m) => eligible(m, cfg.first, cfg.last))
    .sort((a, b) => (b.demand_score ?? -1) - (a.demand_score ?? -1) || a.id.localeCompare(b.id));
  const rules = cfg.rules;
  function update(id: string, rule?: Rule) {
    const next = { ...rules };
    if (rule) next[id] = rule;
    else delete next[id];
    set({ ...cfg, rules: next });
  }
  function period(first: string, last: string) {
    const next = defaults(screens, movies, first, last);
    for (const id of Object.keys(next.rules)) if (rules[id]) next.rules[id] = rules[id];
    set({ ...cfg, first, last, rules: next.rules });
  }
  return (
    <>
      <div className="desk-actions">
        <label>
          開始日{" "}
          <input
            type="date"
            value={cfg.first}
            min={japanDate()}
            onChange={(e) => period(e.target.value, e.target.value > cfg.last ? e.target.value : cfg.last)}
          />
        </label>
        <label>
          終了日{" "}
          <input
            type="date"
            value={cfg.last}
            min={cfg.first}
            onChange={(e) => period(cfg.first, e.target.value)}
          />
        </label>
        <span>
          {Object.keys(rules).length}作品 ・ {cfg.screens.length}スクリーン
        </span>
      </div>
      <details>
        <summary>詳細条件と推薦作品を選ぶ</summary>
        <div className="desk-actions">
          <label>
            開館 <Time value={cfg.open} onChange={(open) => set({ ...cfg, open })} />
          </label>
          <label>
            閉館 <Time value={cfg.close} closing onChange={(close) => set({ ...cfg, close })} />
          </label>
          {(["trailer", "clean", "step"] as const).map((k, i) => (
            <label key={k}>
              {["予告", "清掃", "開始単位"][i]}{" "}
              <input
                type="number"
                min={[0, 20, 1][i]}
                value={cfg[k]}
                onChange={(e) => set({ ...cfg, [k]: Number(e.target.value) })}
              />{" "}
              分
            </label>
          ))}
        </div>
        <div className="room-options">
          {screens
            .filter((s) => s.is_active)
            .map((s) => {
              const window = cfg.windows[s.id] ?? [cfg.open, cfg.close];
              const active = cfg.screens.includes(s.id);
              return (
                <div key={s.id}>
                  <label>
                    <input
                      type="checkbox"
                      checked={active}
                      onChange={() => {
                        const windows = { ...cfg.windows };
                        delete windows[s.id];
                        set({
                          ...cfg,
                          windows,
                          screens: active ? cfg.screens.filter((k) => k !== s.id) : [...cfg.screens, s.id],
                        });
                      }}
                    />{" "}
                    {s.name} · {s.seat_count}席
                  </label>
                  {active &&
                    window.map((v, i) => (
                      <Time
                        key={i}
                        value={v}
                        closing={!!i}
                        onChange={(n) =>
                          set({ ...cfg, windows: { ...cfg.windows, [s.id]: i ? [window[0], n] : [n, window[1]] } })
                        }
                      />
                    ))}
                </div>
              );
            })}
        </div>
        <div className="desk-actions">
          <b>上映候補 · 需要順</b>
          <button onClick={() => set({ ...cfg, rules: defaults(screens, movies, cfg.first, cfg.last).rules })}>
            全選択
          </button>
          <button onClick={() => set({ ...cfg, rules: {} })}>全解除</button>
        </div>
        <p>
          回数は既存回を含む上映可能日ごとの指定です。期間を変えると対象作品を選び直します。閉館 00:00 は翌日です。
        </p>
        <div className="candidate-options">
          {candidates.map((m) => {
            const rule = rules[m.id];
            return (
              <div key={m.id} className="desk-actions">
                <label>
                  <input type="checkbox" checked={!!rule} onChange={() => update(m.id, rule ? undefined : {})} />{" "}
                  {m.demand_score ?? "—"}　{m.title}
                </label>
                {rule && (
                  <>
                    <label>
                      <input
                        type="checkbox"
                        checked={!!rule.priority}
                        onChange={(e) => update(m.id, { ...rule, priority: e.target.checked })}
                      />{" "}
                      優先
                    </label>
                    {(["min", "max"] as const).map((k) => (
                      <label key={k}>
                        {k === "min" ? "最低" : "最大"}{" "}
                        <input
                          type="number"
                          min={0}
                          max={20}
                          placeholder="自動"
                          value={rule[k] ?? ""}
                          onChange={(e) =>
                            update(m.id, { ...rule, [k]: e.target.value ? Number(e.target.value) : undefined })
                          }
                        />
                      </label>
                    ))}
                    <select
                      aria-label="指定スクリーン"
                      value={rule.screen ?? ""}
                      onChange={(e) => update(m.id, { ...rule, screen: e.target.value })}
                    >
                      <option value="">全室</option>
                      {screens
                        .filter((s) => cfg.screens.includes(s.id))
                        .map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name}
                          </option>
                        ))}
                    </select>
                    <Time value={rule.from ?? cfg.open} onChange={(from) => update(m.id, { ...rule, from })} />〜
                    <Time
                      closing
                      value={rule.until ?? cfg.close}
                      onChange={(until) => update(m.id, { ...rule, until })}
                    />
                  </>
                )}
              </div>
            );
          })}
        </div>
      </details>
    </>
  );
}

function Timeline({
  plan,
  movies,
  screens,
  edit,
  day,
  setDay,
}: {
  plan: Plan;
  movies: Movie[];
  screens: Screen[];
  edit: (s: Slot) => void;
  day: string;
  setDay: (v: string) => void;
}) {
  const { settings: c, result } = plan;
  const rooms = screens.filter((s) => c.screens.includes(s.id));
  const films = new Map(movies.map((m) => [m.id, m]));
  const all = [...plan.existing, ...plan.slots].filter((s) => s.day >= c.first && s.day <= c.last);
  const shown = all.filter((s) => c.screens.includes(s.room));
  const seats = (slots: Slot[]) =>
    slots.reduce((n, s) => n + (rooms.find((r) => r.id === s.room)?.seat_count ?? 0), 0);
  const days = (Date.parse(c.last) - Date.parse(c.first)) / 86400000 + 1;
  const minutes =
    rooms.reduce((n, r) => n + (c.windows[r.id]?.[1] ?? c.close) - (c.windows[r.id]?.[0] ?? c.open), 0) * days;
  const use = shown.reduce(
    (n, s) =>
      n +
      Math.max(
        0,
        Math.min(s.end, c.windows[s.room]?.[1] ?? c.close) - Math.max(s.start, c.windows[s.room]?.[0] ?? c.open),
      ),
    0,
  );
  const tally = Object.keys(c.rules).map((k) => {
    const rows = all.filter((s) => s.movie === k);
    const missing = Object.entries(result.goals).reduce(
      (n, [d, g]) => n + Math.max(0, (g[k] ?? 0) - rows.filter((s) => s.day === d).length),
      0,
    );
    return { k, rows, missing };
  });
  const [highlight, inspect] = useState("");
  const span = c.close - c.open;
  const pct = (v: number) => (100 * v) / span + "%";
  return (
    <div className="plan-preview">
      <div className="desk-actions">
        <h3>上映案 ・ 追加 {plan.slots.length}回</h3>
        <span>
          {result.edited ? "手動修正済み ・ 生成時 " : ""}
          {result.status} {result.seconds != null && result.seconds + "秒"}
        </span>
        <b>{plan.stale ? "再生成が必要です" : "保存時の制約違反 0件"}</b>
      </div>
      <p>
        既存を含む選択室の合計　{new Set(shown.map((s) => s.movie)).size}作品 / {shown.length}回 /{" "}
        {seats(shown).toLocaleString()}席 / 稼働率 {((use * 100) / minutes).toFixed(1)}%（予告・本編 ÷
        利用可能時間）
      </p>
      <details>
        <summary>
          作品別の回数・座席数　未割り当て {tally.filter((t) => !t.rows.length).length}作品 ／ 目標未達{" "}
          {tally.filter((t) => t.missing).length}作品
        </summary>
        <div className="candidate-options">
          {tally.map(({ k, rows, missing }) => (
            <p key={k}>
              {films.get(k)?.title}　{rows.length}回 ・ {seats(rows.filter((s) => c.screens.includes(s.room)))}
              席（選択室）{" "}
              {missing > 0
                ? `目標まで${missing}回 ・ 空き枠と指定条件の範囲で他作品と調整`
                : !rows.length
                  ? "目標0回"
                  : ""}
            </p>
          ))}
        </div>
      </details>
      <div className="desk-actions">
        <label>
          表示日{" "}
          <select
            value={day}
            onChange={(e) => {
              inspect("");
              setDay(e.target.value);
            }}
          >
            {Array.from({ length: days }, (_, i) =>
              new Date(Date.parse(c.first) + i * 86400000).toISOString().slice(0, 10),
            ).map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
        </label>
        <small>上映ブロックを選んで編集 ・ 斜線は清掃 ・ 既存回は変更不可</small>
      </div>
      <p className="plan-inspect">
        {highlight || "短い枠は「自・手・固・既」で表示。枠にカーソルを合わせると作品名と時刻を確認できます。"}
      </p>
      <div className="plan-scroll">
        <div style={{ minWidth: Math.max(1000, span * 1.55 + 112) }}>
          <div className="plan-track">
            <b>SCREEN</b>
            <div>
              {Array.from({ length: Math.ceil(span / 60) }, (_, i) => (
                <span style={{ left: pct(i * 60) }} key={i}>
                  {clock(c.open + i * 60)}
                </span>
              ))}
            </div>
          </div>
          {rooms.map((room) => (
            <div className="plan-track" key={room.id}>
              <b>
                {room.name}
                <small>{room.seat_count}席</small>
              </b>
              <div style={{ backgroundSize: pct(60) + " 100%" }}>
                {shown
                  .filter((s) => s.day === day && s.room === room.id && s.end > c.open && s.start < c.close)
                  .map((s) => {
                    const name = films.get(s.movie)?.title;
                    const label = s.existing
                      ? "既存" + (s.reserved ? "・予約" : "") + (s.held ? "・仮押さえ" : "")
                      : (s.fixed ? "固定・" : "") + (s.manual ? "手動" : "自動");
                    const compact = s.end - s.start < 65;
                    const info =
                      room.name +
                      "　" +
                      clock(s.start) +
                      "〜" +
                      clock(s.end) +
                      "（" +
                      (s.end - s.start) +
                      "分） " +
                      label +
                      "　" +
                      name;
                    return (
                      <div key={s.id}>
                        <button
                          aria-label={info}
                          data-compact={compact}
                          onMouseEnter={() => inspect(info)}
                          onFocus={() => inspect(info)}
                          className={s.existing ? "old" : s.fixed ? "fixed" : s.manual ? "manual" : "new"}
                          title={name + " " + clock(s.start) + "〜" + clock(s.end) + " " + label}
                          aria-disabled={s.existing}
                          onClick={() => (s.existing ? inspect(info) : edit(s))}
                          style={{ left: pct(s.start - c.open), width: pct(s.end - s.start) }}
                        >
                          {compact ? (
                            <strong>{label[0]}</strong>
                          ) : (
                            <>
                              <small>
                                {clock(s.start)}–{clock(s.end)}
                              </small>
                              <strong>{name}</strong>
                              <small>
                                {s.end - s.start}分 · {label}
                              </small>
                            </>
                          )}
                        </button>
                        <i title="清掃" style={{ left: pct(s.end - c.open), width: pct(s.clean ?? c.clean) }} />
                      </div>
                    );
                  })}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export default function AutoSchedulePanel({ movies, screens, csrf, onComplete }: Props) {
  const [cfg, set] = useState(() => defaults(screens, movies));
  const [plan, show] = useState<Plan>();
  const [drafts, list] = useState<Draft[]>([]);
  const [day, setDay] = useState(cfg.first);
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  const [slot, edit] = useState<Slot>();
  const [confirm, ask] = useState("");
  const notify = useNotice();
  const reload = useCallback(
    () =>
      cinemaApi<{ plans: Draft[] }>(path)
        .then((r) => list(r.plans))
        .catch((e) => fail(e.message)),
    [],
  );
  useEffect(() => {
    void reload();
  }, [reload]);
  const changed = plan && JSON.stringify(cfg) !== JSON.stringify(plan.settings);
  const selected = movies.filter((m) => cfg.rules[m.id] && eligible(m, day, day));
  const existing = plan?.slots.find((s) => s.id === slot?.id);
  async function run(action: string, id = plan?.id, slots = plan?.slots) {
    wait(true);
    fail("");
    try {
      const url =
        action === "create"
          ? path
          : path + "/" + id + (["publish", "regenerate"].includes(action) ? "/" + action : "");
      const method =
        action === "load" ? "GET" : action === "delete" ? "DELETE" : action === "save" ? "PUT" : "POST";
      const body =
        action === "load"
          ? undefined
          : JSON.stringify(action === "create" ? cfg : { version: plan?.version, slots, settings: cfg });
      const p = await cinemaApi<Plan & { message?: string }>(
        url,
        { method, body, signal: AbortSignal.timeout(90000) },
        csrf,
      );
      if (p.message) {
        notify(p.message);
        show(undefined);
        await onComplete();
      } else {
        show(p);
        set(p.settings);
        setDay(action === "save" ? day : p.settings.first);
        if (action !== "load") notify("下書きを保存しました。");
      }
      edit(undefined);
      await reload();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
      ask("");
    }
  }
  function add() {
    const movie = selected[0];
    edit({
      id: crypto.randomUUID(),
      movie: movie.id,
      day,
      room: cfg.screens[0],
      start: cfg.open,
      end: cfg.open + (movie.duration_minutes ?? 0) + cfg.trailer,
      manual: true,
      fixed: false,
    });
  }
  function update(s: Slot) {
    edit({ ...s, end: s.start + (movies.find((m) => m.id === s.movie)?.duration_minutes ?? 0) + cfg.trailer });
  }
  return (
    <section className="form-panel planning">
      <div className="desk-actions">
        <h2>スケジュール自動生成</h2>
        <select
          aria-label="保存した下書き"
          disabled={busy}
          value={plan?.id ?? ""}
          onChange={(e) => {
            if (e.target.value) void run("load", e.target.value);
            else {
              show(undefined);
              set(defaults(screens, movies));
              fail("");
            }
          }}
        >
          <option value="">新しい下書き（保存済み {drafts.length}件）</option>
          {drafts.map((d) => (
            <option value={d.id} key={d.id}>
              {d.weekly ? "定期 " : ""}
              {d.first}〜{d.last} ・ {d.count}回 #{d.id.slice(0, 5)}
            </option>
          ))}
        </select>
      </div>
      <p>公開中で上映期間のある候補から編成します。既存の回はそのまま残り、承認後に追加分の販売を始めます。</p>
      <fieldset disabled={busy}>
        <Conditions cfg={cfg} set={set} movies={movies} screens={screens} />
        <div className="desk-actions">
          <button className="admin-button primary" onClick={() => run(plan ? "regenerate" : "create")}>
            {busy ? "処理中…" : plan ? "固定を残して再生成" : "スケジュール自動生成"}
          </button>
          {plan && (
            <>
              <button className="admin-button secondary" onClick={() => run("load")}>
                保存内容に戻す
              </button>
              <button className="admin-button secondary" onClick={() => ask("delete")}>
                下書き破棄
              </button>
            </>
          )}
        </div>
      </fieldset>
      {error && (
        <p className="admin-inline-error" role="alert">
          {error}
        </p>
      )}
      {changed && <p>条件を変更しました。再生成すると下の上映案に反映されます。</p>}
      {plan && (
        <fieldset disabled={busy || changed || plan.stale}>
          <Timeline
            key={plan.id + plan.version}
            {...{ plan, movies, screens, day, setDay }}
            edit={(s) => {
              fail("");
              edit(s);
            }}
          />
          <div className="desk-actions">
            <button className="admin-button secondary" disabled={!selected.length} onClick={add}>
              上映回を追加
            </button>
            <button className="admin-button secondary" onClick={() => run("save")}>
              下書き保存
            </button>
            <button className="admin-button primary" disabled={!plan.slots.length} onClick={() => ask("publish")}>
              承認・公開
            </button>
            <small>生成・修正のたびに下書きを保存します。</small>
          </div>
        </fieldset>
      )}
      {slot && plan && (
        <Dialog title={existing ? "上映回を編集" : "上映回を追加"} busy={busy} onClose={() => edit(undefined)}>
          <div className="planning slot-editor">
            <label>
              作品{" "}
              <select
                disabled={existing?.fixed}
                value={slot.movie}
                onChange={(e) => update({ ...slot, movie: e.target.value })}
              >
                {selected.map((m) => (
                  <option value={m.id} key={m.id}>
                    {m.title}
                  </option>
                ))}
              </select>
            </label>
            <label>
              スクリーン{" "}
              <select
                disabled={existing?.fixed}
                value={slot.room}
                onChange={(e) => update({ ...slot, room: e.target.value })}
              >
                {screens
                  .filter((s) => cfg.screens.includes(s.id))
                  .map((s) => (
                    <option value={s.id} key={s.id}>
                      {s.name}
                    </option>
                  ))}
              </select>
            </label>
            <fieldset disabled={existing?.fixed}>
              開始 <Time value={slot.start} onChange={(start) => update({ ...slot, start })} />
              　終了 {clock(slot.end)}
            </fieldset>
            <label>
              <input
                type="checkbox"
                checked={slot.fixed}
                onChange={(e) => edit({ ...slot, fixed: e.target.checked })}
              />{" "}
              再生成時に固定
            </label>
            {error && (
              <p role="alert" className="admin-inline-error">
                {error}
              </p>
            )}
            <div className="dialog-actions">
              {existing && (
                <button
                  className="admin-button secondary"
                  disabled={busy || existing.fixed}
                  onClick={() =>
                    run(
                      "save",
                      plan.id,
                      plan.slots.filter((s) => s.id !== slot.id),
                    )
                  }
                >
                  この回を削除
                </button>
              )}
              <button
                className="admin-button primary"
                disabled={busy}
                onClick={() => run("save", plan.id, [...plan.slots.filter((s) => s.id !== slot.id), slot])}
              >
                変更を保存
              </button>
            </div>
          </div>
        </Dialog>
      )}
      {confirm && plan && (
        <Dialog
          title={confirm === "delete" ? "下書きを破棄しますか？" : "この上映案を承認・公開しますか？"}
          onClose={() => ask("")}
          busy={busy}
        >
          <p>
            {cfg.first}〜{cfg.last} ・ {plan.slots.length}回{" "}
            {confirm === "publish" ? "の販売を開始します。" : "の下書きを削除します。"}
          </p>
          <div className="dialog-actions">
            <button className="admin-button secondary" disabled={busy} onClick={() => ask("")}>
              キャンセル
            </button>
            <button className="admin-button primary" disabled={busy} onClick={() => run(confirm)}>
              {confirm === "delete" ? "破棄する" : "公開する"}
            </button>
          </div>
        </Dialog>
      )}
    </section>
  );
}
