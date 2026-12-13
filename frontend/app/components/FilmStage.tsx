"use client";

import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import Link from "next/link";
import Image from "next/image";
import { ChevronLeftIcon, ChevronRightIcon, MagnifyingGlassIcon, TicketIcon } from "@heroicons/react/24/outline";
import { useMovieCatalog } from "@/lib/use-movie-catalog";
import { formatCinemaDate } from "@/lib/cinemaDate.mjs";
import type { MovieCardData } from "../data/movieCatalog";
import { useReducedMotion } from "./useReducedMotion";

import CinemaPreview from "./CinemaPreview";
import styles from "./FilmStage.module.css";

const filters = ["すべて", "本日", "当館で上映中", "当館の上映予定", "日本公開中", "日本公開予定", "予告編"] as const;
type Filter = typeof filters[number];

function priority(movie: MovieCardData) {
  if (movie.releaseStatus === "ended") return 6;
  if (movie.isToday) return 0;
  if (movie.bookingHref) return 1;
  if (movie.jpPosition && movie.imageSrc && movie.backdrop) return 2;
  if (movie.releaseStatus === "showing") return 3;
  return movie.jpPosition || movie.releaseStatus === "upcoming" ? 4 : 5;
}

function availability(movie: MovieCardData) {
  if (movie.nextDate) {
    return [movie.isToday ? "本日" : formatCinemaDate(movie.nextDate, true), ...movie.nextTimes].join("　");
  }
  if (movie.releaseStatus === "ended") return "当館での上映は終了しました";
  if (movie.releaseStatus === "upcoming") return formatCinemaDate(movie.schedule, true) + " より上映予定";
  return movie.jpPosition && movie.releaseStatus === "unscheduled" ? "日本公開中　当館の上映未定" : "現在予約できる上映回はありません";
}

function Poster({ movie, selected }: { movie: MovieCardData; selected: boolean }) {
  const [failed, setFailed] = useState("");
  return movie.imageSrc && failed !== movie.imageSrc
    ? <Image src={movie.imageSrc} fill alt="" unoptimized loading={selected ? "eager" : "lazy"} draggable={false} onError={() => setFailed(movie.imageSrc)} />
    : <span>{movie.title}</span>;
}

export default function FilmStage({ children }: { children: ReactNode }) {
  const { movies, loading, error, reload } = useMovieCatalog();
  const [selected, setSelected] = useState("");
  const [filter, setFilter] = useState<Filter>("すべて");
  const reduced = useReducedMotion();
  const rail = useRef<HTMLDivElement>(null);
  const panning = useRef(false);
  const films = movies.filter(movie => {
    if (filter === "本日") return movie.isToday;
    if (filter === "日本公開中") return movie.jpPosition !== null;
    if (filter === "当館で上映中") return movie.releaseStatus === "showing";
    if (filter === "予告編") return movie.previewKeys.length > 0;
    if (filter === "日本公開予定") return movie.jpUpcoming;
    if (filter === "当館の上映予定") return movie.releaseStatus === "upcoming";
    return movie.releaseStatus !== "ended";
  }).sort((a, b) => filter === "日本公開予定" ? (a.releaseDate ?? "").localeCompare(b.releaseDate ?? "") : priority(a) - priority(b) || (a.jpPosition ?? Infinity) - (b.jpPosition ?? Infinity));
  const index = Math.max(0, films.findIndex(film => film.id === selected));
  const movie = films[index];
  const multiple = films.length > 1;

  useEffect(() => {
    function today() {
      if (window.location.hash !== "#today") return;
      setSelected("");
      setFilter("本日");
      history.replaceState(null, "", location.pathname + location.search);
    }
    today();
    window.addEventListener("hashchange", today);
    return () => window.removeEventListener("hashchange", today);
  }, []);

  useEffect(() => {
    const row = rail.current;
    const button = row?.querySelector<HTMLButtonElement>('[aria-pressed="true"]');
    if (!row || !button) return;
    // Anchor the selected poster on the left until the end of the rail.
    const offset = button.offsetLeft - parseFloat(getComputedStyle(row).paddingLeft);
    row.scrollTo({ left: offset, behavior: reduced ? "instant" : "smooth" });
  }, [movie?.id, index, reduced, filter]);

  function finishPan() {
    const row = rail.current;
    if (!row || !panning.current) return;
    panning.current = false;
    const left = row.scrollLeft + parseFloat(getComputedStyle(row).paddingLeft);
    const covers = Array.from(row.querySelectorAll("button"));
    const nearest = covers.reduce((a, b) => Math.abs(b.offsetLeft - left) < Math.abs(a.offsetLeft - left) ? b : a);
    select(covers.indexOf(nearest));
  }

  function select(next: number, focus = false) {
    panning.current = false;
    const position = (next + films.length) % films.length;
    setSelected(films[position].id);
    if (focus) rail.current?.querySelectorAll("button")[position]?.focus({ preventScroll: true });
  }
  function navigate(event: KeyboardEvent<HTMLButtonElement>, position: number) {
    const destinations: Record<string, number> = {
      ArrowLeft: position - 1, ArrowRight: position + 1, Home: 0, End: films.length - 1,
    };
    if (!(event.key in destinations)) return;
    event.preventDefault();
    select(destinations[event.key], true);
  }

  return <section className={styles.stage} aria-label="映画を選ぶ">
    <h1>上映作品</h1>
    <div className={styles.bar}>
      <div className={styles.filters} role="group" aria-label="作品の絞り込み">
        {filters.map(name => <button key={name} aria-pressed={filter === name}
          onClick={() => { setSelected(""); setFilter(name); }}>{name}</button>)}
      </div>
      {multiple && <div className={styles.move}>
        <span>{index + 1}　/　{films.length}</span>
        <button aria-label="前の作品" onClick={() => select(index - 1)}><ChevronLeftIcon /></button>
        <button aria-label="次の作品" onClick={() => select(index + 1)}><ChevronRightIcon /></button>
      </div>}
    </div>
    {movie ? <>
      <div ref={rail} className={styles.rail} role="group" aria-label="作品ポスター"
        onTouchMove={() => { panning.current = true; }}
        onWheel={event => { if (event.deltaX) panning.current = true; }}
        onScrollEnd={finishPan}>
        {films.map((film, position) => <button key={film.id} aria-pressed={position === index} aria-label={film.title}
          tabIndex={position === index ? 0 : -1} onKeyDown={e => navigate(e, position)}
          onClick={() => select(position)}>
          <span className={styles.cover}><Poster movie={film} selected={position === index} /></span>
          <strong>{film.title}</strong>
        </button>)}
      </div>
      <div className={styles.details}>
        <div className={styles.info} aria-live="polite" aria-atomic="true">
          <div key={movie.id} className={styles.copy}>
            <h2><Link href={movie.detailHref}>{movie.title}</Link></h2>
            <p>{movie.releaseDate ? movie.releaseDate.replaceAll("-", ".") + (movie.jpUpcoming ? " 日本公開予定" : " 日本公開") : "日本公開日未定"}</p>
            <p className={styles.synopsis}>{movie.synopsis}</p>
            <div className={styles.meta}>
              <span>{movie.genre}</span><span>{movie.runtime.replace("min", "分")}</span>
              {movie.ageRating && <span>{movie.ageRating}</span>}
            </div>
            <p>{availability(movie)}</p>
          </div>
          <div className={styles.actions}>
            <Link href={movie.detailHref}>作品詳細</Link>
            {movie.bookingHref && <Link href={movie.bookingHref}>
              <TicketIcon />上映時間・予約
            </Link>}
            <Link href="/movie-now"><MagnifyingGlassIcon />作品一覧</Link>
          </div>
        </div>
        {movie.previewKeys.length > 0 && <CinemaPreview key={movie.id + movie.previewKeys.join(",")}
          title={movie.title} candidates={movie.previewKeys} />}
      </div>
    </> : <div className={styles.empty} role="status">
      {loading ? "作品を読み込んでいます…" : error ? <>{error}<button onClick={reload}>再読み込み</button></>
        : <>{filter === "本日" ? "本日の上映回はありません。" : "該当する作品はありません。"}<Link href="/movie-now">作品一覧を見る</Link></>}
    </div>}
    {children}
  </section>;
}
