"use client";

import { useState } from "react";
import { cinemaApi } from "@/lib/cinema-api";
import { useAdminData } from "./useAdminData";
import { useNotice } from "./AdminShell";
import { ErrorState, LoadingRows } from "./Shared";

type Coupon = {
  id: number;
  code: string;
  name: string;
  discount_type: "FIXED" | "PERCENT";
  discount_value: number;
  starts_at: string | null;
  expires_at: string;
  is_active: boolean;
  updated_at: string;
  minimum_amount: number;
  members_only: boolean;
};

function japanTime(value?: string | null) {
  return value ? new Date(Date.parse(value) + 9 * 3600000).toISOString().slice(0, 19) : "";
}

export default function Coupons({ csrf }: { csrf: string }) {
  const { data, error, reload } = useAdminData<{ coupons: Coupon[] }>("coupons");
  const [editing, setEditing] = useState<Coupon>();
  const [busy, setBusy] = useState(false);
  const [failure, setError] = useState("");
  const notify = useNotice();
  function edit(row?: Coupon) {
    setEditing(row);
    setError("");
    window.scrollTo(0, 0);
  }
  async function save(payload: object, row?: Coupon) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await cinemaApi<{ message: string }>(
        row ? "admin/coupons/" + row.id : "admin/coupons",
        { method: row ? "PUT" : "POST", body: JSON.stringify({ ...payload, updated_at: row?.updated_at }) },
        csrf,
      );
      notify(result.message);
      if (row?.id === editing?.id) setEditing(undefined);
      await reload();
      return true;
    } catch (cause) {
      setError((cause as Error).message);
      notify((cause as Error).message, true);
    } finally {
      setBusy(false);
    }
  }
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const stamp = (key: string, previous?: string | null) => {
      const value = String(fields.get(key) || "");
      if (!value) return null;
      if (previous && japanTime(previous).replace(/:00$/, "") === value) return previous;
      return value + "+09:00";
    };
    if (
      await save(
        {
          code: fields.get("code"),
          name: fields.get("name"),
          discount_type: fields.get("type"),
          discount_value: Number(fields.get("value")),
          minimum_amount: Number(fields.get("minimum")),
          members_only: fields.has("members"),
          is_active: fields.has("active"),
          starts_at: stamp("start", editing?.starts_at),
          expires_at: stamp("end", editing?.expires_at),
        },
        editing,
      )
    )
      form.reset();
  }
  if (error) return <ErrorState message={error} retry={reload} />;
  if (!data) return <LoadingRows />;
  return (
    <div className="admin-page-enter">
      <div className="admin-page-heading">
        <div>
          <p className="eyebrow">PROMOTIONS</p>
          <h1>クーポン</h1>
          <p className="admin-muted">利用条件の変更は、次の購入から適用されます。</p>
        </div>
      </div>
      <form className="form-panel desk-form" key={editing?.id ?? "new"} onSubmit={submit}>
        <h2>{editing ? "クーポンを編集" : "クーポンを新規登録"}</h2>
        <div className="desk-fields">
          <label className="admin-field">
            コード
            <input
              required
              name="code"
              minLength={3}
              maxLength={40}
              defaultValue={editing?.code}
              placeholder="HAL500"
            />
          </label>
          <label className="admin-field">
            名称
            <input required name="name" maxLength={100} defaultValue={editing?.name} />
          </label>
          <label className="admin-field">
            割引方式
            <select name="type" defaultValue={editing?.discount_type}>
              <option value="FIXED">固定額（円）</option>
              <option value="PERCENT">割合（%）</option>
            </select>
          </label>
          <label className="admin-field">
            割引額・割引率
            <input name="value" type="number" min={1} required defaultValue={editing?.discount_value} />
          </label>
          <label className="admin-field">
            利用開始（日本時間、任意）
            <input name="start" type="datetime-local" step={1} defaultValue={japanTime(editing?.starts_at)} />
          </label>
          <label className="admin-field">
            有効期限（日本時間）
            <input
              name="end"
              type="datetime-local"
              step={1}
              required
              defaultValue={japanTime(editing?.expires_at)}
            />
          </label>
          <label className="admin-field">
            最低利用額（割引前、円）
            <input
              name="minimum"
              type="number"
              required
              min={0}
              defaultValue={editing?.minimum_amount ?? 0}
            />
          </label>
        </div>
        <div className="desk-actions">
          <label className="desk-check">
            <input type="checkbox" name="active" defaultChecked={editing?.is_active ?? true} />
            有効
          </label>
          <label className="desk-check">
            <input type="checkbox" name="members" defaultChecked={editing?.members_only} />
            会員限定
          </label>
        </div>
        {failure && (
          <p role="alert" className="admin-inline-error">
            {failure}
          </p>
        )}
        <div className="desk-actions">
          <button className="admin-button primary" disabled={busy}>
            {editing ? "変更を保存" : "クーポンを登録"}
          </button>
          {editing && (
            <button type="button" className="admin-button secondary" onClick={() => edit()} disabled={busy}>
              キャンセル
            </button>
          )}
        </div>
      </form>
      <div className="operation-list">
        {!data.coupons.length && <p>登録済みのクーポンはありません。</p>}
        {data.coupons.map((row) => (
          <article className="operation-row" key={row.id}>
            <div>
              <p>
                {row.code}　{row.is_active ? "有効" : "無効"}　{row.members_only ? "会員限定" : "全員"}
              </p>
              <h3>
                {row.name}　{row.discount_value.toLocaleString()}
                {row.discount_type === "FIXED" ? "円" : "%"}引き
              </h3>
              <p>
                {row.minimum_amount.toLocaleString()}円以上　{japanTime(row.starts_at).replace("T", " ")} 〜{" "}
                {japanTime(row.expires_at).replace("T", " ")}
              </p>
            </div>
            <div className="desk-actions">
              <button className="admin-button secondary" disabled={busy} onClick={() => edit(row)}>
                編集
              </button>
              <button
                className="text-button"
                disabled={busy || Boolean(editing)}
                onClick={() => save({ ...row, is_active: !row.is_active }, row)}
              >
                {row.is_active ? "無効化" : "有効化"}
              </button>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
