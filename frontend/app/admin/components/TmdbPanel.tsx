"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { cinemaApi } from "@/lib/cinema-api";
import type { Movie } from "@/lib/cinema-types";
import { Dialog, Poster } from "./Shared";
import { useNotice } from "./AdminShell";

type Result = { id: number; title: string; year: string; existing: string | null };
type Preview = Partial<Movie> & { source: number; revision: string };
const labels = {
  title: "タイトル",
  genre: "ジャンル",
  age_rating: "年齢区分",
  duration_minutes: "上映時間（分）",
  release_date: "日本公開日",
  synopsis: "あらすじ",
  director: "監督",
  cast_members: "キャスト",
  official_site_url: "公式サイト",
  trailer_url: "予告編",
};

export function SyncStatus({ movie }: { movie: Movie }) {
  if (!movie.tmdb_id) return <span className="admin-muted">手動登録</span>;
  return (
    <span className={movie.sync_error ? "field-error" : "admin-muted"}>
      TMDb #{movie.tmdb_id} · {movie.auto_sync_enabled ? "自動同期" : "同期停止中"}
      {movie.last_synced_at && (
        <> · {new Date(movie.last_synced_at).toLocaleString("ja-JP", { timeZone: "Asia/Tokyo" })}</>
      )}
      {movie.sync_error && <> · {movie.sync_error}</>}
    </span>
  );
}

export default function TmdbPanel({
  csrf,
  movie,
  reload,
  disabled,
}: {
  csrf: string;
  movie?: Movie;
  reload?: () => void;
  disabled?: boolean;
}) {
  const router = useRouter();
  const notify = useNotice();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [items, setItems] = useState<Result[] | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      await action();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function inspect(source: number) {
    void run(async () => {
      setPreview(null);
      setPreview({ ...(await cinemaApi<Omit<Preview, "source">>(`admin/tmdb/${source}`)), source });
    });
  }
  function save() {
    if (!preview) return;
    void run(async () => {
      if (movie && !movie.tmdb_id) {
        await cinemaApi(`admin/movies/${movie.id}/link`, {
          method: "POST",
          body: JSON.stringify({updated_at:movie.updated_at,source:preview.source,revision:preview.revision}),
        },csrf);
        notify("作品情報を維持してTMDBの統計を紐付けました。");
        reload?.();
      } else if (movie) {
        await cinemaApi(
          `admin/movies/${movie.id}/sync`,
          {
            method: "POST",
            body: JSON.stringify({
              updated_at: movie.updated_at,
              revision: preview.revision,
              confirm_overwrite: true,
            }),
          },
          csrf,
        );
        notify("作品情報を同期しました。");
        reload?.();
      } else {
        const result = await cinemaApi<{ id: string }>(
          `admin/tmdb/${preview.source}/import`,
          { method: "POST" },
          csrf,
        );
        notify("非公開で取り込みました。上映期間を設定してください。");
        router.push(`/admin/movies/${result.id}/edit`);
      }
      setOpen(false);
    });
  }
  return (
    <>
      <button
        type="button"
        className="admin-button secondary"
        disabled={disabled}
        onClick={() => {
          setOpen(true);
          setPreview(null);
          setItems(null);
          setError("");
          if (movie?.tmdb_id) inspect(movie.tmdb_id);
        }}
      >
        {movie?.tmdb_id ? "再取得の内容を確認" : movie ? "TMDBを照合" : "TMDbで検索"}
      </button>
      {open && (
        <Dialog
          title={movie ? "作品情報の同期" : "TMDbから映画を取り込む"}
          busy={busy}
          onClose={() => {
            setOpen(false);
            if (error && movie) reload?.();
          }}
        >
          {!movie?.tmdb_id && (
            <form
              className="desk-search"
              onSubmit={(event) => {
                event.preventDefault();
                const query = String(new FormData(event.currentTarget).get("query")).trim();
                void run(async () => {
                  setItems(null);
                  setPreview(null);
                  setItems(
                    (
                      await cinemaApi<{ results: Result[] }>(
                        `admin/tmdb/search?q=${encodeURIComponent(query)}`,
                      )
                    ).results,
                  );
                });
              }}
            >
              <label className="admin-field">
                作品名
                <input required name="query" defaultValue={movie?.title} maxLength={150} />
              </label>
              <button className="admin-button secondary" disabled={busy}>
                検索
              </button>
            </form>
          )}
          {items && !preview && (
            <div className="operation-list">
              {!items.length && <p>該当する作品はありません。</p>}
              {items.map((item) => (
                <div key={item.id} className="desk-actions">
                  <strong>
                    {item.title} {item.year}
                  </strong>
                  {item.existing ? (
                    <Link className="text-button" href={`/admin/movies/${item.existing}/edit`}>
                      取込済み · 編集
                    </Link>
                  ) : (
                    <button
                      type="button"
                      className="text-button"
                      disabled={busy}
                      onClick={() => inspect(item.id)}
                    >
                      プレビュー
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
          {preview && (
            <div className="desk-detail">
              {movie && (
                <p>
                  手動で変更した項目、取得できない項目、配給、上映期間、公開設定は残ります。今後の上映回がある作品の上映時間は変わりません。
                </p>
              )}
              {preview.poster_image && <Poster src={preview.poster_image} title={preview.title || ""} />}
              {preview.backdrop_image && (
                <Image src={preview.backdrop_image} alt="背景画像" width={320} height={180}
                  style={{ maxWidth: "100%", height: "auto" }} unoptimized />
              )}
              <dl>
                {(Object.keys(labels) as (keyof typeof labels)[]).map(
                  (key) =>
                    preview[key] && (
                      <div key={key}>
                        <dt>{labels[key]}</dt>
                        <dd>{preview[key]}</dd>
                      </div>
                    ),
                )}
              </dl>
              <div className="dialog-actions">
                {!movie?.tmdb_id && (
                  <button type="button" className="admin-button secondary" onClick={() => setPreview(null)}>
                    検索結果へ
                  </button>
                )}
                <button type="button" className="admin-button primary" disabled={busy} onClick={save}>
                  {movie?.tmdb_id ? "同期する" : movie ? "同一作品と確認して統計を紐付ける" : "非公開で取り込む"}
                </button>
              </div>
            </div>
          )}
          {busy && <p role="status">TMDbに接続中…</p>}
          {error && (
            <p className="admin-inline-error" role="alert">
              {error}
            </p>
          )}
          <p className="admin-muted">
            This product uses the TMDB API but is not endorsed or certified by TMDB.
          </p>
        </Dialog>
      )}
    </>
  );
}
