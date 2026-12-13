"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { cinemaApi } from "@/lib/cinema-api";

export function useAdminData<T>(path: string, csrf?: string, search?: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);
  const reload = useCallback(() => {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    return cinemaApi<T>(
      "admin/" + path,
      {
        method: search ? "POST" : "GET",
        body: search,
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
      },
      csrf,
    )
      .then((result) => {
        if (!controller.signal.aborted) {
          setData(result);
          setError("");
        }
      })
      .catch((cause: Error) => {
        if (!controller.signal.aborted) setError((cause as Error).message);
      });
  }, [path, csrf, search]);
  useEffect(() => {
    void reload();
    return () => active.current?.abort();
  }, [reload]);
  return { data, error, reload };
}
