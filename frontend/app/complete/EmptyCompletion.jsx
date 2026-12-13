import Link from "next/link";

export default function EmptyCompletion() {
  return (
    <main className="cinema-container">
      <section className="booking-message">
          <p className="cinema-label">
            購入完了
          </p>
          <h1 className="cinema-page-title">
            購入情報を確認できません
          </h1>
          <p className="mt-4 text-sm text-[var(--text-secondary)]">
            座席選択から購入へ進んだ場合に、この画面で注文内容を表示します。
          </p>
          <Link
            href="/seats"
            className="cinema-button mt-6 bg-[var(--button-bg)] text-[var(--button-text)]"
          >
            座席選択へ戻る
          </Link>
      </section>
    </main>
  );
}
