"use client";

import { useState } from "react";
import { cinemaApi } from "@/lib/cinema-api";
import { useAdminData } from "./useAdminData";
import { useNotice } from "./AdminShell";
import { Dialog, ErrorState, LoadingRows, Poster } from "./Shared";
import ThumbnailInput from "./ThumbnailInput";

type Item = {
  id?: string | number;
  title: string;
  content_type?: string;
  updated_at?: string;
  image_url: string | null;
  is_active?: boolean;
};

export default function CatalogImages({ csrf, kind }: { csrf: string; kind: "foods" | "banners" }) {
  const banner = kind === "banners";
  const { data, error, reload } = useAdminData<Record<typeof kind, Item[]>>("catalog-images");
  const [item, setItem] = useState<Item>();
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [failure, setError] = useState("");
  const notify = useNotice();
  function edit(row?: Item) {
    setError("");
    setItem(row);
  }
  async function save(remove = false) {
    if (!item || busy || uploading) return;
    setBusy(true);
    setError("");
    try {
      const path = banner
        ? "admin/banners" + (item.id ? "/" + item.id : "")
        : "admin/foods/" + item.id + "/image";
      const result = await cinemaApi<{ message: string }>(
        path,
        { method: remove ? "DELETE" : item.id ? "PUT" : "POST", body: JSON.stringify(item) },
        csrf,
      );
      notify(result.message);
      setItem(undefined);
      await reload();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (error) return <ErrorState message={error} retry={reload} />;
  if (!data) return <LoadingRows />;
  const items = banner ? data.banners.filter(row => row.content_type === "banner") : data.foods;
  return (
    <div className="admin-page-enter">
      <div className="admin-page-heading">
        <div>
          <p className="eyebrow">FOOD MENU</p>
          <h1>{banner ? "広告バナー" : "フード画像"}</h1>
          <p className="admin-muted">
            {banner
              ? "公開中のバナーはフード選択画面の先頭に表示します。"
              : "画像を削除すると、既定の商品表示に戻ります。"}
          </p>
        </div>
        {banner && (
          <button
            className="admin-button primary"
            onClick={() => edit({ title: "", image_url: null, is_active: false })}
          >
            バナーを追加
          </button>
        )}
      </div>
      <div className="operation-list">
        {items.map((row) => (
          <article className="operation-row" key={row.id}>
            <div className="desk-actions">
              <Poster src={row.image_url} title={row.title} />
              <div>
                <h3>{row.title}</h3>
                <p>
                  {banner ? (row.is_active ? "公開中" : "非公開") : row.image_url ? "登録済み" : "既定の画像"}
                </p>
              </div>
            </div>
            <button className="admin-button secondary" onClick={() => edit(row)}>
              編集
            </button>
          </article>
        ))}
        {!items.length && <p>登録はありません。</p>}
      </div>
      {item && (
        <Dialog title={banner ? "バナーの編集" : item.title} busy={busy || uploading} onClose={() => edit()}>
          <form
            className="desk-detail"
            onSubmit={(e) => {
              e.preventDefault();
              void save();
            }}
          >
            {banner && (
              <label className="admin-field">
                タイトル
                <input
                  required
                  maxLength={150}
                  value={item.title}
                  onChange={(e) => setItem({ ...item, title: e.target.value })}
                />
              </label>
            )}
            <ThumbnailInput
              value={item.image_url || ""}
              onChange={(url) =>
                setItem(
                  (old) => old && { ...old, image_url: url || null, is_active: url ? old.is_active : false },
                )
              }
              onBusy={setUploading}
              onPreview={() => {}}
              csrf={csrf}
              disabled={busy}
            />
            {banner && (
              <label className="desk-check">
                <input
                  type="checkbox"
                  disabled={!item.image_url}
                  checked={Boolean(item.is_active)}
                  onChange={(e) => setItem({ ...item, is_active: e.target.checked })}
                />
                公開する
              </label>
            )}
            {failure && (
              <p role="alert" className="admin-inline-error">
                {failure}
              </p>
            )}
            <div className="dialog-actions">
              {banner && item.id && (
                <button
                  type="button"
                  className="text-button"
                  disabled={busy || uploading}
                  onClick={() => {
                    if (window.confirm("このバナーを削除しますか？")) void save(true);
                  }}
                >
                  バナーを削除
                </button>
              )}
              <button
                type="button"
                className="admin-button secondary"
                onClick={() => edit()}
                disabled={busy || uploading}
              >
                キャンセル
              </button>
              <button className="admin-button primary" disabled={busy || uploading}>
                保存
              </button>
            </div>
          </form>
        </Dialog>
      )}
    </div>
  );
}
