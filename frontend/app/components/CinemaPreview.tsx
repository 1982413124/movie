"use client";

import { useEffect, useRef, useState } from "react";
import { PlayIcon, ForwardIcon, ArrowPathIcon } from "@heroicons/react/24/outline";
import { useReducedMotion } from "./useReducedMotion";
import styles from "./CinemaPreview.module.css";

type Player = {
  destroy(): void;
  mute(): void;
  playVideo(): void;
  pauseVideo(): void;
  getPlayerState(): number;
};
type YouTube = { Player: new (frame: HTMLIFrameElement, options: {
  events: {
    onReady(event: { target: Player }): void;
    onStateChange(event: { data: number }): void;
    onError(): void;
    onAutoplayBlocked(): void;
  };
}) => Player };
type YouTubeWindow = Window & { YT?: YouTube; onYouTubeIframeAPIReady?: () => void };

let api: Promise<YouTube> | undefined;
function loadPlayer() {
  const host = window as YouTubeWindow;
  if (host.YT?.Player) return Promise.resolve(host.YT);
  if (!api) {
    api = new Promise<YouTube>((resolve, reject) => {
      const script = document.createElement("script");
      const failed = () => {
        window.clearTimeout(timer);
        script.remove();
        api = undefined;
        reject(new Error("予告編を読み込めませんでした"));
      };
      const timer = window.setTimeout(failed, 10000);
      host.onYouTubeIframeAPIReady = () => {
        window.clearTimeout(timer);
        if (host.YT?.Player) resolve(host.YT);
        else failed();
      };
      script.onerror = failed;
      script.src = "https://www.youtube.com/iframe_api";
      document.head.append(script);
    });
  }
  return api;
}

type Props = { title: string; candidates: string[]; requested?: boolean };
type Status = "loading" | "ready" | "blocked" | "stopped" | "failed";

export default function CinemaPreview({ title, candidates, requested = false }: Props) {
  const reduced = useReducedMotion();
  const [manual, setManual] = useState(requested);
  const [index, setIndex] = useState(0);
  const [status, setStatus] = useState<Status>("loading");
  const [attempt, setAttempt] = useState(0);
  const errors = useRef(0);
  const slot = useRef<HTMLDivElement>(null);
  const player = useRef<Player | null>(null);
  const key = candidates[index];
  const enabled = manual || !reduced;
  const failed = status === "failed";

  useEffect(() => {
    const node = slot.current;
    if (!node || !enabled || failed || !key) return;
    let visible = false, active = true, starting = false, resume = false;
    let delay = 0, watchdog = 0;
    const available = () => visible && !document.hidden && !document.querySelector("dialog[open]:not([data-trailer])");
    const stop = () => {
      active = false;
      window.clearTimeout(delay);
      window.clearTimeout(watchdog);
      player.current?.destroy();
      player.current = null;
      node.replaceChildren();
    };
    const next = (error: boolean) => {
      if (!active) return;
      stop();
      // Bound automatic retries even when the provider rejects every embed.
      if (error && ++errors.current >= 3) setStatus("failed");
      else if (index + 1 < candidates.length && (!reduced || error)) {
        setStatus("loading");
        setIndex(index + 1);
      } else setStatus(error ? "failed" : "stopped");
    };
    const blocked = () => {
      if (!active) return;
      window.clearTimeout(watchdog);
      setStatus("blocked");
    };
    const start = async () => {
      if (!active || !available()) return;
      starting = true;
      try {
        const yt = await loadPlayer();
        if (!active || !available()) { starting = false; return; }
        const frame = document.createElement("iframe");
        frame.title = title + " 予告編";
        frame.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
        frame.referrerPolicy = "strict-origin-when-cross-origin";
        frame.src = "https://www.youtube-nocookie.com/embed/" + encodeURIComponent(key)
          + "?enablejsapi=1&playsinline=1&rel=0&origin=" + encodeURIComponent(location.origin);
        node.replaceChildren(frame);
        watchdog = window.setTimeout(() => next(true), 14000);
        player.current = new yt.Player(frame, { events: {
          onReady({ target }) {
            if (!active) return;
            target.mute();
            window.clearTimeout(watchdog);
            if (available()) {
              watchdog = window.setTimeout(blocked, 9000);
              target.playVideo();
            } else resume = true;
          },
          onStateChange({ data }) {
            if (!active) return;
            if (data === 0) next(false);
            if (data !== 1) return;
            window.clearTimeout(watchdog);
            errors.current = 0;
            setStatus("ready");
            if (!available()) { resume = true; player.current?.pauseVideo(); }
          },
          onAutoplayBlocked: blocked,
          onError: () => next(true),
        } });
      } catch {
        if (active) { stop(); setStatus("failed"); }
      }
    };
    function update() {
      if (!active) return;
      window.clearTimeout(delay);
      const current = player.current;
      if (available()) {
        if (!starting) delay = window.setTimeout(start, manual ? 0 : 440);
        if (resume && current) { resume = false; current.playVideo(); }
      } else if (current && [1, 3].includes(current.getPlayerState?.())) {
        resume = true;
        current.pauseVideo();
      }
    }
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.intersectionRatio > 0.5 && node.clientWidth >= 200 && node.clientHeight >= 200;
      update();
    }, { threshold: [0, .5, .51, 1] });
    const dialogs = new MutationObserver(update);
    dialogs.observe(document.body, { subtree: true, attributes: true, attributeFilter: ["open"] });
    observer.observe(node);
    document.addEventListener("visibilitychange", update);
    return () => {
      observer.disconnect();
      dialogs.disconnect();
      document.removeEventListener("visibilitychange", update);
      stop();
    };
  }, [attempt, candidates.length, enabled, failed, index, key, manual, reduced, title]);

  function play(position: number) {
    errors.current = 0;
    setStatus("loading");
    setManual(true);
    setIndex(position);
    setAttempt(value => value + 1);
  }

  const waiting = !enabled || failed || status === "stopped";
  return <aside className={styles.preview} data-waiting={waiting} aria-label="予告編">
    {!waiting && <div className={styles.player} ref={slot} />}
    <div className={styles.controls}>
      {waiting ? <>
        {failed && <span role="status">予告編を再生できません</span>}
        <button onClick={() => play(failed ? (index + 1) % candidates.length : 0)}>
          {failed ? <><ArrowPathIcon />再試行</> : <><PlayIcon />予告編を再生</>}
        </button>
      </> : <>
        {status === "blocked" ? <button onClick={() => player.current?.playVideo()}><PlayIcon />予告編を再生</button>
          : <span>{status === "loading" ? "予告編を準備中" : "予告編"}</span>}
        {candidates.length > 1 && <button onClick={() => play((index + 1) % candidates.length)}><ForwardIcon />次の動画</button>}
      </>}
    </div>
  </aside>;
}
