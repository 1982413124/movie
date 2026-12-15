"use client";
import CinemaMark from "./CinemaMark";
import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";

export default function SiteFooter() {
  const pathname = usePathname();
  if (pathname === "/admin" || pathname.startsWith("/admin/")) return null;
  return (
    <footer className="site-footer">
      <div className="cinema-container flex flex-wrap items-start justify-between gap-8 py-10">
        <div><Link href="/" className="site-brand"><CinemaMark />HAL CINEMA</Link>
          <p className="mt-3 text-xs text-[var(--text-muted)]">映画とフードを、まとめて予約。</p></div>
        <nav aria-label="フッターナビゲーション" className="flex flex-wrap gap-x-8 gap-y-3 text-sm font-bold">
          <Link href="/movie-now">作品を探す</Link><Link href="/mypage">予約の確認</Link>
          <Link href="/theater">劇場案内</Link><Link href="/guide">ご利用ガイド</Link><Link href="/guide#credits">作品データ</Link>
        </nav>
      </div>
      <div className="cinema-container flex flex-wrap items-center justify-between gap-5 border-t border-[var(--border-soft)] py-5 text-xs text-[var(--text-muted)]">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <a href="https://www.themoviedb.org/" className="rounded bg-[#032541] px-3 py-2">
            <Image src="/tmdb.svg" alt="The Movie Database (TMDB)" width={108} height={14} unoptimized />
          </a>
          <p lang="en" className="leading-5">This product uses the TMDB API but is not endorsed or certified by TMDB.</p>
        </div>
        <span>© HAL CINEMA</span>
      </div>
    </footer>
  );
}
