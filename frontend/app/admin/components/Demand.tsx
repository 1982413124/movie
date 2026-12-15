"use client";
import { useCallback, useEffect, useState } from "react";
import type { Movie } from "@/lib/cinema-types";
import { cinemaApi } from "@/lib/cinema-api";
import { useNotice } from "./AdminShell";
import { Dialog } from "./Shared";

type State = {
  busy: boolean;
  finished?: string;
  summary?: { added: number; updated: number; error: number; paused: number; message?: string; missing: number };
};
type Props = { csrf: string; load: () => Promise<void> };
const stamp = (s?: string) => (s ? new Date(s).toLocaleString("ja-JP", { timeZone: "Asia/Tokyo" }) : "未取得");

export function CatalogActions({
  csrf,
  load,
  scope,
  change,
}: Props & { scope: string; change: (v: string) => void }) {
  const [state, setState] = useState<State>();
  const notify = useNotice();
  const refresh = useCallback(async () => {
    try {
      const next = await cinemaApi<State>("admin/catalog");
      setState(next);
      if (!next.busy) await load();
    } catch (e) {
      notify((e as Error).message, true);
    }
  }, [notify, load]);
  useEffect(() => {
    if (state && !state.busy) return;
    const timer = setTimeout(refresh, state?.busy ? 4000 : 0);
    return () => clearTimeout(timer);
  }, [refresh, state]);
  async function run(action: string) {
    try {
      await cinemaApi("admin/catalog/" + action, { method: "POST" }, csrf);
      if (action === "sync") setState({ busy: true });
      else {
        await load();
        notify("需要スコアを再計算しました。");
      }
    } catch (e) {
      notify((e as Error).message, true);
    }
  }
  const s = state?.summary;
  return (
    <div className="catalog-actions desk-actions">
      <select aria-label="ランキング対象" value={scope} onChange={(e) => change(e.target.value)}>
        <option value="all">全作品</option>
        <option value="upcoming">日本公開予定</option>
        <option value="playing">当館上映中</option>
        <option value="candidate">当館上映候補</option>
        <option value="pending">確認待ち・非公開</option>
        <option value="unmatched">TMDB未照合</option>
      </select>
      <button className="admin-button secondary" disabled={state?.busy} onClick={() => run("sync")}>
        {state?.busy ? "同期中…" : "TMDB一括同期"}
      </button>
      <button className="admin-button secondary" disabled={state?.busy} onClick={() => run("scores")}>
        需要を再計算
      </button>
      <small role="status">
        {state?.busy
          ? "画面を移動しても同期を続けます"
          : s
            ? `最終同期 ${stamp(state?.finished)} ・ 新規 ${s.added}件 / 更新 ${s.updated}件 / 失敗 ${s.error + s.paused}件 ${s.message ?? ""}`
            : ""}
      </small>
    </div>
  );
}

export function DemandInfo({ movie: m, csrf, load }: Props & { movie: Movie }) {
  const [open, setOpen] = useState(false);
  const notify = useNotice();
  const b = m.demand_basis;
  const rate = b?.rate == null ? "—" : (b.rate * 100).toFixed(1) + "%";
  async function change() {
    try {
      await cinemaApi(
        "admin/catalog/" + m.id + "/candidate",
        { method: "PUT", body: JSON.stringify({ candidate: !m.candidate, updated_at: m.updated_at }) },
        csrf,
      );
      await load();
      setOpen(false);
      notify("上映候補を更新しました。");
    } catch (e) {
      notify((e as Error).message, true);
    }
  }
  return (
    <div className="demand-info">
      <button onClick={() => setOpen(true)} title={"集計 " + stamp(m.demand_calculated_at)}>
        <strong>{m.rank ? `${m.position}位 ${m.rank} ・ 需要 ${m.demand_score}` : "評価データ不足"}</strong>
        <small>
          TMDB {m.tmdb_popularity?.toFixed(2) ?? "—"} / 予約 {rate}
        </small>
        <small>{m.candidate ? "上映候補" : "候補に追加"} ›</small>
      </button>
      {open && (
        <Dialog title={m.title} onClose={() => setOpen(false)}>
          <p>
            需要 {m.demand_score ?? "評価データ不足"} ・ 集計 {stamp(m.demand_calculated_at)}
          </p>
          <p>
            TMDB人気度 {m.tmdb_popularity ?? "未取得"}（{stamp(m.popularity_updated_at)}）
          </p>
          <p>
            直近7日間の予約率 {rate}（販売 {b?.sold ?? 0} / 供給 {b?.supply ?? 0} 席）
          </p>
          <p>
            決済済みの座席　直近7日 {b?.recent ?? 0}席 / 前7日 {b?.previous ?? 0}席
          </p>
          <p className="admin-muted">指標ごとの点数と補正後の重みです。欠損した指標は計算から除きます。</p>
          {Object.entries(b?.weights ?? {}).map(([k, w]) => (
            <p key={k}>
              {({ P: "人気度の順位", O: "予約率", G: "予約の伸び" } as Record<string, string>)[k]}　
              {b?.metrics[k]?.toFixed(2)}点 × {w.toFixed(2)}
            </p>
          ))}
          <p>編成には作品の公開、当館の上映期間、日本公開日、上映時間の設定が必要です。</p>
          <div className="dialog-actions">
            <button className="admin-button secondary" onClick={() => setOpen(false)}>
              閉じる
            </button>
            <button className="admin-button primary" onClick={change}>
              {m.candidate ? "上映候補から外す" : "上映候補に追加"}
            </button>
          </div>
        </Dialog>
      )}
    </div>
  );
}
