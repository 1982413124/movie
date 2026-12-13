"use client";

import { useEffect, useState } from "react";
import { cinemaApi } from "./cinema-api";
import { useToastError } from "./use-toast-error";
import { toMovieCard } from "./public-movie-catalog.mjs";
import type { Movie, Showing } from "./cinema-types";
import type { MovieCardData } from "@/app/data/movieCatalog";

type CatalogMovie = Movie & { showtimes: Pick<Showing, "movie_id" | "show_date" | "start_time">[] };

let pending: Promise<{ movies: MovieCardData[]; updating: boolean }> | null = null;

function loadCatalog() {
  if (!pending) {
    pending = cinemaApi<{ movies: CatalogMovie[]; updating: boolean }>("movies?include=showtimes&progress=1")
      .then(({ movies, updating }) => ({ updating, movies: movies.map(movie => toMovieCard(movie, movie.showtimes)) }))
      .finally(() => { pending = null; });
  }
  return pending;
}

export function useMovieCatalog() {
  const [movies, setMovies] = useState<MovieCardData[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useToastError(error);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    let timer = 0;
    const refresh = () => {
      window.clearTimeout(timer);
      if (document.visibilityState !== "visible") return;
      void loadCatalog().then(result => {
        if (!active) return;
        setMovies(result.movies);
        setError("");
        setLoading(result.updating && !result.movies.length);
        window.clearTimeout(timer);
        if (result.updating) timer = window.setTimeout(refresh, result.movies.length ? 15000 : 4000);
      }).catch((cause: Error) => {
        if (active) { setError(cause.message); setLoading(false); }
      });
    };
    refresh();
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      active = false;
      window.clearTimeout(timer);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [attempt]);
  return { movies, loading, error, reload: () => setAttempt(value => value + 1) };
}
