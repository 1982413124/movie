"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { ChevronLeftIcon, ChevronRightIcon, PauseIcon, PlayIcon } from "@heroicons/react/24/outline";
import { cinemaApi } from "@/lib/cinema-api";
import { useMovieCatalog } from "@/lib/use-movie-catalog";
import type { MovieCardData } from "../data/movieCatalog";
import HomeMovieList from "./HomeMovieList";
import styles from "./FilmStage.module.css";

type Content = { id: number; title: string; body: string; link_url?: string; image_url: string; content_type: string };
type PublicContent = { banners: Content[]; notices: Content[] };
type Slide = { image: string; title: string; link?: string; movie?: MovieCardData };

const picks = [
  "劇場版 薬屋のひとりごと 亡妃の秘宝",
  "VIVANT",
  "魔法使いの夜",
  "バイオレント・ナイト2",
  "仮面ライダーカブト20th 天を継ぐもの",
];

function featureOrder(movie: MovieCardData) {
  const pick = picks.indexOf(movie.title);
  return pick >= 0 ? pick : picks.length + (movie.jpPosition ?? Infinity);
}

function Feature({ slides }: { slides: Slide[] }) {
  const [index, setIndex] = useState(0);
  const [failed, setFailed] = useState<string[]>([]);
  const [paused, setPaused] = useState(false);
  const valid = slides.filter(slide => !failed.includes(slide.image));
  const available = [
    ...valid.filter(slide => !slide.movie),
    ...valid.filter(slide => slide.movie).slice(0, 5),
  ];
  const count = available.length;
  useEffect(() => {
    if (paused || count < 2) return;
    const timer = window.setTimeout(() => setIndex((index + 1) % count), 10_000);
    return () => window.clearTimeout(timer);
  }, [count, index, paused]);

  if (!available.length) return null;
  const current = index % available.length;
  const { image, title, link, movie } = available[current];
  const visual = <Image key={image} fill unoptimized priority alt={movie ? "" : title} src={image}
    onLoad={({ currentTarget: img }) => {
      if (img.naturalWidth < img.naturalHeight || img.naturalWidth < 480) setFailed(old => [...old, image]);
    }}
    onError={() => setFailed(old => [...old, image])} />;
  return <section className={styles.feature} aria-label="注目作品・キャンペーン">
    {movie ? <>
      <div className={styles.featureText}>
        <p>{movie.releaseStatus === "upcoming" ? "近日公開" : "上映中"}</p>
        <h2><Link prefetch={false} href={movie.detailHref}>{title}</Link></h2>
        <div>
          {movie.bookingHref && <Link prefetch={false} className={styles.book} href={movie.bookingHref + "#schedule"}>チケット予約</Link>}
          <Link prefetch={false} href={movie.detailHref}>作品詳細</Link>
        </div>
      </div>
      <Link prefetch={false} className={styles.visual} href={movie.detailHref} aria-label={title}>{visual}</Link>
    </> : link ? <a className={styles.ad} href={link}>{visual}</a> : <div className={styles.ad}>{visual}</div>}
    {available.length > 1 && <div className={styles.controls}>
      <button aria-label="前のビジュアル" onClick={() => setIndex(current + available.length - 1)}><ChevronLeftIcon /></button>
      <span aria-live={paused ? "polite" : "off"}>{current + 1} / {available.length}</span>
      <button aria-label="次のビジュアル" onClick={() => setIndex(current + 1)}><ChevronRightIcon /></button>
      <button aria-label={paused ? "自動切り替えを再開" : "自動切り替えを停止"} onClick={() => setPaused(!paused)}>
        {paused ? <PlayIcon /> : <PauseIcon />}
      </button>
    </div>}
  </section>;
}

export default function FilmStage({ children }: { children: ReactNode }) {
  const catalog = useMovieCatalog();
  const [content, setContent] = useState<PublicContent>({ banners: [], notices: [] });
  useEffect(() => {
    const controller = new AbortController();
    const handle = setTimeout(() => {
      void cinemaApi<PublicContent>("catalog-images?menu=1", { signal: controller.signal })
        .then(setContent).catch(() => { /* The film catalog stays usable without announcements. */ });
    }, 0);
    return () => { clearTimeout(handle); controller.abort(); };
  }, []);
  const slides: Slide[] = content.banners.filter(b => b.image_url)
    .map(b => ({ image: b.image_url, title: b.title, link: b.link_url }));
  const candidates = catalog.movies
    .filter(movie => movie.backdrop && (movie.isShowing || movie.releaseStatus === "upcoming"))
    .sort((a, b) => Number(Boolean(b.bookingHref)) - Number(Boolean(a.bookingHref))
      || Number(b.isShowing) - Number(a.isShowing)
      || featureOrder(a) - featureOrder(b));
  for (const movie of candidates) {
    slides.push({ image: movie.backdrop, title: movie.title, movie });
  }
  const news = content.notices.filter(item => item.content_type === "notice");
  return <div className={styles.stage}>
    {catalog.loading && !slides.length ? <div className={styles.feature} aria-hidden="true" /> : <Feature slides={slides} />}
    <HomeMovieList {...catalog} />
    {news.length > 0 && <section className={styles.news}>
      <h2>お知らせ</h2>
      {news.map(item => <article key={item.id}>
        <h3>{item.link_url ? <a href={item.link_url}>{item.title}</a> : item.title}</h3>
        {item.body && <p>{item.body}</p>}
      </article>)}
    </section>}
    {children}
  </div>;
}
