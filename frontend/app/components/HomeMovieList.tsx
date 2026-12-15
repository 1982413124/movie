"use client";

import { useEffect, useState } from "react";
import type { MovieCardData } from "../data/movieCatalog";
import { MovieGrid } from "./MoviePosterCard";
import styles from "./FilmStage.module.css";

const labels = { showing: "上映中", upcoming: "近日公開", all: "すべての作品" };
type Category = keyof typeof labels | "today";
type Props = { movies: MovieCardData[]; loading: boolean; error: string; reload: () => void };

export default function HomeMovieList({ movies, loading, error, reload }: Props) {
  const [category, setCategory] = useState<Category>("showing");
  useEffect(() => {
    function restore() {
      const saved = history.state?.cinemaGrid?.filter;
      if (location.hash === "#today") {
        setCategory("today");
        history.replaceState({ ...history.state, cinemaGrid: null }, "", location.pathname + location.search);
        document.getElementById("lineup")?.scrollIntoView();
      } else if (saved === "today" || saved === "showing" || saved === "upcoming" || saved === "all") setCategory(saved);
    }
    restore();
    window.addEventListener("hashchange", restore);
    return () => window.removeEventListener("hashchange", restore);
  }, []);
  const visible = movies.filter(movie => category === "all" ||
    (category === "today" ? movie.isToday : category === "showing" ? movie.isShowing : movie.releaseStatus === category));
  function choose(value: Category) {
    history.replaceState({ ...history.state, cinemaGrid: null }, "", location.pathname + location.search);
    setCategory(value);
  }
  return <section id="lineup" className={styles.list} aria-label="上映作品">
    <h1 className="sr-only">HAL CINEMA 上映作品</h1>
    <div className={styles.bar}>
      <button className={styles.today} aria-pressed={category === "today"} onClick={() => choose("today")}>本日の上映スケジュール</button>
      <div className={styles.categories} role="group" aria-label="作品の分類">
        {(Object.keys(labels) as (keyof typeof labels)[]).map(key =>
          <button key={key} aria-pressed={category === key} onClick={() => choose(key)}>{labels[key]}</button>)}
      </div>
    </div>
    {loading ? <p role="status">作品を読み込んでいます…</p> :
      error ? <div role="alert">{error} <button className="cinema-text-link" onClick={reload}>再読み込み</button></div> :
      visible.length ? <MovieGrid key={category} movies={visible} filter={category} today={category === "today"} /> :
      <p role="status">{category === "today" ? "本日予約できる上映回はありません。" : "該当する作品はありません。"}</p>}
  </section>;
}
