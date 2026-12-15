"use client";

import { useEffect, useRef, useState } from "react";
import { ForwardIcon, ArrowPathIcon } from "@heroicons/react/24/outline";
import styles from "./CinemaPreview.module.css";

type Player = {
  destroy(): void;
  playVideo(): void;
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

type Props = { title: string; candidates: string[] };
type Status = "loading" | "ready" | "blocked" | "failed";

// This component is only mounted by an explicitly opened trailer dialog.
export default function CinemaPreview({ title, candidates }: Props) {
  const [index, setIndex] = useState(0);
  const [status, setStatus] = useState<Status>("loading");
  const [attempt, setAttempt] = useState(0);
  const slot = useRef<HTMLDivElement>(null);
  const key = candidates[index];

  useEffect(() => {
    const node = slot.current;
    if (!node || !key) return;
    let active = true;
    let player: Player | undefined;
    let watchdog: number;
    function stop() {
      active = false;
      window.clearTimeout(watchdog);
      player?.destroy();
      node?.replaceChildren();
    }
    const failed = () => {
      if (!active) return;
      stop();
      setStatus("failed");
    };
    void loadPlayer().then(yt => {
      if (!active) return;
      const frame = document.createElement("iframe");
      frame.title = title + " 予告編";
      frame.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
      frame.referrerPolicy = "strict-origin-when-cross-origin";
      frame.src = "https://www.youtube-nocookie.com/embed/" + encodeURIComponent(key)
        + "?enablejsapi=1&playsinline=1&rel=0&origin=" + encodeURIComponent(location.origin);
      node.replaceChildren(frame);
      watchdog = window.setTimeout(failed, 14000);
      player = new yt.Player(frame, { events: {
        onReady({ target }) {
          if (!active) return;
          window.clearTimeout(watchdog);
          setStatus("ready");
          target.playVideo();
        },
        onStateChange({ data }) {
          if (active && data === 1) setStatus("ready");
        },
        onAutoplayBlocked() { if (active) setStatus("blocked"); },
        onError: failed,
      } });
    }).catch(failed);
    return () => { if (active) stop(); };
  }, [key, attempt, title]);

  function play(position: number) {
    setStatus("loading");
    setIndex(position);
    setAttempt(value => value + 1);
  }

  return <>
    <div className={styles.player}>
      <div ref={slot} hidden={status === "failed"} className="h-full w-full" />
      {status === "failed" && <p role="status">予告編を再生できません。<br />
        <button onClick={() => play(index)}><ArrowPathIcon />再試行</button>
        <a href={"https://www.youtube.com/watch?v=" + encodeURIComponent(key)} target="_blank" rel="noopener noreferrer">YouTubeで見る</a>
      </p>}
    </div>
    <div className={styles.controls}>
      <span role="status">{status === "loading" ? "予告編を準備中…" : status === "blocked" ? "動画内の再生ボタンを押してください" : ""}</span>
      {candidates.length > 1 && <button onClick={() => play((index + 1) % candidates.length)}><ForwardIcon />次の動画</button>}
    </div>
  </>;
}
