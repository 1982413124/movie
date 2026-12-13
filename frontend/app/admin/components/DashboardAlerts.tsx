"use client";

import Link from "next/link";
import { useEffect } from "react";
import Icon from "./Icon";
import { useAdminData } from "./useAdminData";

const issues = [
  ["ALERT-001", "TMDb同期エラー", "/admin/movies?issue=sync"],
  ["ALERT-002", "今後の上映回がない公開中の作品", "/admin/schedule?issue=missing"],
  ["ALERT-003", "予約通知メールの再試行", "/admin/reservations?retry=1"],
];

export default function DashboardAlerts() {
  const { data, error, reload } = useAdminData<Record<string, number>>("alerts");
  useEffect(() => {
    window.addEventListener("focus", reload);
    const timer = setInterval(reload, 60000);
    return () => {
      window.removeEventListener("focus", reload);
      clearInterval(timer);
    };
  }, [reload]);
  if (error)
    return (
      <button className="admin-inline-error" onClick={reload}>
        問題の件数を取得できませんでした。再試行
      </button>
    );
  if (!data) return null;
  const pending = issues.filter(([id]) => data[id] > 0);
  return pending.length ? (
    <section className="desk-alerts">
      <h2>対応が必要な項目</h2>
      {pending.map(([id, title, href]) => (
        <Link key={id} href={href}>
          <Icon name="alert" />
          {title}
          <strong>{data[id]}件</strong>
          <Icon name="arrow" />
        </Link>
      ))}
    </section>
  ) : null;
}
