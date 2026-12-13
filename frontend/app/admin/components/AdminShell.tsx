"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { AdminSession } from "@/lib/cinema-types";
import { cinemaApi } from "@/lib/cinema-api";
import CinemaMark from "../../components/CinemaMark";
import Icon, { type IconName } from "./Icon";

const NoticeContext = createContext<(message: string, error?: boolean) => void>(() => {});
export const useNotice = () => useContext(NoticeContext);
const navigation: { href: string; label: string; icon: IconName }[] = [
  { href: "/admin", label: "ダッシュボード", icon: "grid" },
  { href: "/admin/movies", label: "作品ライブラリ", icon: "film" },
  { href: "/admin/schedule", label: "上映スケジュール", icon: "calendar" },
  { href: "/admin/reservations", label: "予約一覧", icon: "ticket" },
  { href: "/admin/screens", label: "スクリーン", icon: "screen" },
  { href: "/admin/members", label: "会員管理", icon: "member" },
  { href: "/admin/foods", label: "フード画像", icon: "food" },
  { href: "/admin/banners", label: "広告バナー", icon: "image" },
  { href: "/admin/coupons", label: "クーポン", icon: "coupon" },
];

export default function AdminShell({ session, children }: { session: AdminSession; children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [notice, setNotice] = useState<{ message: string; error: boolean } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    if (!open) return;
    const desktop = window.matchMedia("(min-width: 1001px)");
    const close = () => setOpen(false);
    desktop.addEventListener("change", close);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    document.querySelector<HTMLAnchorElement>('.admin-sidebar [aria-current="page"]')?.focus();
    const keyboard = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    window.addEventListener("keydown", keyboard);
    return () => {
      window.removeEventListener("keydown", keyboard);
      desktop.removeEventListener("change", close);
      document.body.style.overflow = previous;
      document.querySelector<HTMLButtonElement>(".nav-toggle")?.focus({ preventScroll: true });
    };
  }, [open]);
  const notify = useCallback((message: string, error = false) => {
    if (timer.current) clearTimeout(timer.current);
    setNotice({ message, error });
    timer.current = setTimeout(() => setNotice(null), error ? 9000 : 4500);
  }, []);
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);
  async function logout() {
    if (leaving) return;
    setLeaving(true);
    try {
      await cinemaApi("admin/logout", { method: "POST" }, session.csrf_token);
      router.replace("/admin/login"); router.refresh();
    } catch (error) { notify((error as Error).message, true); setLeaving(false); }
  }
  const current = navigation.find(item => item.href === "/admin" ? pathname === item.href : pathname.startsWith(item.href));
  return <NoticeContext.Provider value={notify}>
    <div className={`admin-workspace ${open ? "nav-open" : ""}`}>
      <a inert={open} className="admin-skip" href="#admin-main">本文へ移動</a>
      <aside id="admin-navigation" className="admin-sidebar" aria-label="管理ナビゲーション">
        <Link href="/admin" className="admin-brand"><span className="brand-mark"><CinemaMark /></span><span>HAL CINEMA<small>MANAGEMENT STUDIO</small></span></Link>
        <nav>{navigation.map(item => {
          const selected = current?.href === item.href;
          return <Link href={item.href} key={item.href} onClick={() => setOpen(false)} className={`admin-nav-link ${selected ? "is-active" : ""}`} aria-current={selected ? "page" : undefined}><Icon name={item.icon} /><span>{item.label}</span></Link>;
        })}</nav>
        <div className="sidebar-bottom"><Link href="/movie-now" target="_blank">公開サイトを見る<Icon name="external" size={15} /></Link><div className="sidebar-user"><span className="admin-avatar" aria-hidden="true">{Array.from(session.user.name)[0] || "H"}</span><span><strong>{session.user.name}</strong><small>管理者</small></span><button type="button" className="icon-button" aria-label="ログアウト" disabled={leaving} onClick={logout}><Icon name="logout" /></button></div></div>
      </aside>
      {open && <button className="nav-scrim" aria-label="メニューを閉じる" onClick={() => setOpen(false)} />}
      <div className="admin-body" inert={open}>
        <header className="admin-topbar"><button type="button" className="icon-button nav-toggle" aria-label="メニュー" aria-expanded={open} aria-controls="admin-navigation" onClick={() => setOpen(v => !v)}><Icon name="menu" /></button><div><span className="topbar-prefix">HAL CINEMA</span><span className="topbar-divider">/</span><span>{current?.label ?? "作品の編集"}</span></div><span className="staff-badge"><span />名古屋栄</span></header>
        <main id="admin-main" className="admin-content">{children}</main>
        <footer className="admin-footer"><span>HAL CINEMA · MANAGEMENT STUDIO</span><span>上映日の基準：日本時間</span></footer>
      </div>
      <div className="admin-toast-area" aria-live="polite" aria-atomic="true">{notice && <div className={`admin-toast ${notice.error ? "is-error" : ""}`} role={notice.error ? "alert" : "status"}><Icon name={notice.error ? "alert" : "check"} /><span>{notice.message}</span><button className="icon-button" aria-label="通知を閉じる" onClick={() => setNotice(null)}><Icon name="close" size={16} /></button></div>}</div>
    </div>
  </NoticeContext.Provider>;
}
