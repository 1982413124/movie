"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { CakeIcon, IdentificationIcon, QuestionMarkCircleIcon, XMarkIcon } from "@heroicons/react/24/outline";
import CampaignHeader from "./components/CampaignHeader";
import HomeMemberPanel from "./components/HomeMemberPanel";
import FilmStage from "./components/FilmStage";
import { bookingSteps } from "./data/movieCatalog";
import styles from "./components/FilmStage.module.css";

export default function Home() {
  const guide = useRef<HTMLDialogElement>(null);
  const [memberOpen, setMemberOpen] = useState(false);
  const member = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    function openGuide() {
      if (location.hash === "#experience") guide.current?.showModal();
    }
    openGuide();
    window.addEventListener("hashchange", openGuide);
    return () => window.removeEventListener("hashchange", openGuide);
  }, []);

  return <>
    <CampaignHeader />
    <dialog className={styles.sheet} ref={member} onClose={() => setMemberOpen(false)} aria-label="会員メニュー">
      <form method="dialog"><button aria-label="閉じる"><XMarkIcon /></button></form>
      {memberOpen && <HomeMemberPanel />}
      <div className={styles.sheetActions}>
        <Link href="/mypage" className="cinema-button">マイページ・予約の確認</Link>
        <Link href="/login" className="cinema-text-link">ログイン</Link>
        <Link href="/register" className="cinema-text-link">新規会員登録</Link>
      </div>
    </dialog>
    <main id="today">
      <FilmStage>
        <nav className={styles.shortcuts} aria-label="よく使うメニュー">
          <button onClick={() => { setMemberOpen(true); member.current?.showModal(); }}><IdentificationIcon />会員メニュー</button>
          <Link href="/food-menu"><CakeIcon />フードメニュー</Link>
          <button id="experience" onClick={() => guide.current?.showModal()}><QuestionMarkCircleIcon />予約の流れ</button>
        </nav>
      </FilmStage>
    </main>
    <dialog className={styles.sheet} ref={guide} aria-labelledby="booking-help" onClose={() => {
      if (location.hash === "#experience") history.replaceState(null, "", location.pathname + location.search);
    }}>
      <form method="dialog"><button aria-label="閉じる"><XMarkIcon /></button></form>
      <h2 id="booking-help">映画とフードを、まとめて予約。</h2>
      <ol>{bookingSteps.map(step => <li key={step.label}>{step.title}</li>)}</ol>
      <p>フードは座席を選んだあとに追加できます。受取時間・場所は予約内容とマイページで確認できます。</p>
      <div className={styles.sheetActions}>
        <Link href="/movie-now" className="cinema-button">映画を選ぶ</Link>
        <a href="#today" className="cinema-text-link" onClick={() => guide.current?.close()}>本日観られる映画を見る</a>
        <Link href="/guide" className="cinema-text-link">詳しいご利用ガイド</Link>
      </div>
    </dialog>
  </>;
}
