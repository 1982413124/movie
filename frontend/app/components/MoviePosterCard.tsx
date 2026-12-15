"use client";

import Image from "next/image";
import Link from "next/link";
import { memo, useEffect, useState } from "react";
import { formatCinemaDate } from "@/lib/cinemaDate.mjs";
import type { MovieCardData } from "../data/movieCatalog";
import TrailerDialog from "./TrailerDialog";
import styles from "./MovieGrid.module.css";

const statuses = { showing: "上映中", upcoming: "近日公開", ended: "上映終了", unscheduled: "当館での上映未定" };
const pageSize = 12;
type Props = { movie: MovieCardData; today: boolean; onPreview: (movie: MovieCardData) => void };

const MoviePosterCard = memo(function MoviePosterCard({ movie, today, onPreview }: Props) {
  const [failed, setFailed] = useState("");
  const booking = movie.bookingHref ? movie.bookingHref + "#schedule" : null;
  const info = today ? movie.nextTimes.join("　") :
    movie.releaseStatus === "showing" && !movie.isShowing ? "当館の上映回なし" :
    movie.releaseStatus === "upcoming" && movie.schedule.match(/^\d{4}-/) ?
      formatCinemaDate(movie.schedule, true) + " 上映開始" : statuses[movie.releaseStatus];
  return <li>
    <div className={styles.poster}>
      <Link href={movie.detailHref} prefetch={false} aria-label={movie.title + "の作品詳細"}>
        {movie.imageSrc && failed !== movie.imageSrc ?
          <Image fill unoptimized src={movie.imageSrc} loading="lazy" alt={movie.imageAlt} onError={() => setFailed(movie.imageSrc)} /> :
          <span>ポスター準備中</span>}
      </Link>
      <div className={styles.actions}>
        {booking && <Link className={styles.book} prefetch={false} href={booking}>チケット予約</Link>}
        <Link prefetch={false} href={movie.detailHref}>作品詳細</Link>
        {movie.previewKeys.length > 0 && <button type="button" onClick={event => { event.currentTarget.focus({ preventScroll: true }); onPreview(movie); }}>予告編</button>}
      </div>
    </div>
    <h2><Link prefetch={false} href={movie.detailHref} title={movie.title}>{movie.title}</Link></h2>
    <p>{info}{!today && movie.runtime.endsWith("min") && <span>{movie.runtime.replace("min", "分")}</span>}</p>
  </li>;
});

export function MovieGrid({ movies, filter, today = false }: { movies: MovieCardData[]; filter: string | Record<string, string | boolean>; today?: boolean }) {
  // The history entry belongs to this list, so separate visits keep separate positions.
  const [restored] = useState(() => {
    const saved = typeof window !== "undefined" ? history.state?.cinemaGrid : null;
    return saved && JSON.stringify(saved.filter) === JSON.stringify(filter) ? saved : null;
  });
  const [limit, setLimit] = useState<number>(restored?.limit ?? pageSize);
  const [preview, setPreview] = useState<MovieCardData | null>(null);
  useEffect(() => {
    if (!restored) return;
    const frame = requestAnimationFrame(() => {
      history.replaceState({ ...history.state, cinemaGrid: null }, "");
      window.scrollTo({ top: restored.top, behavior: "instant" });
    });
    return () => cancelAnimationFrame(frame);
  }, [restored]);
  return <div onClickCapture={event => {
    if (!event.ctrlKey && !event.metaKey && !event.shiftKey && event.target instanceof Element && event.target.closest("a")) {
      history.replaceState({ ...history.state, cinemaGrid: { filter, limit, top: window.scrollY } }, "");
    }
  }}>
    <ul className={styles.grid}>
      {movies.slice(0, limit).map(movie => <MoviePosterCard key={movie.id} movie={movie} today={today} onPreview={setPreview} />)}
    </ul>
    {limit < movies.length && <button className={styles.more} onClick={() => setLimit(limit + pageSize)}>もっと見る</button>}
    {preview && <TrailerDialog title={preview.title} candidates={preview.previewKeys} detailHref={preview.detailHref}
      bookingHref={preview.bookingHref} onDismiss={() => setPreview(null)} />}
  </div>;
}
