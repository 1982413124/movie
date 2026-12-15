"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";
import CinemaPreview from "./CinemaPreview";
import styles from "./CinemaPreview.module.css";

type Props = {
  title: string;
  candidates: string[];
  detailHref: string;
  bookingHref?: string;
  onDismiss: () => void;
};

export default function TrailerDialog({ title, candidates, detailHref, bookingHref, onDismiss }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current!;
    const trigger = document.activeElement;
    node.showModal();
    return () => {
      node.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus({ preventScroll: true });
    };
  }, []);

  return <dialog ref={dialog} className={styles.screen} data-trailer aria-label={title + "の予告編"}
    onClose={event => { if (!event.currentTarget.open) onDismiss(); }}
    onClick={event => {
      if (event.target === event.currentTarget) event.currentTarget.close();
    }}>
    <div>
      <div className={styles.close}><button onClick={() => dialog.current?.close()}>閉じる ×</button></div>
      <CinemaPreview title={title} candidates={candidates} />
      <div className={styles.caption}>
        <strong title={title}>{title}</strong>
        <div>
          <Link href={detailHref + "#information"} prefetch={false} onClick={onDismiss}>作品詳細</Link>
          {bookingHref && <Link href={bookingHref + "#schedule"} prefetch={false} onClick={onDismiss}>チケット予約</Link>}
        </div>
      </div>
    </div>
  </dialog>;
}
