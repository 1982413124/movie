import Link from "next/link";

export default function EmptyConfirm() {
  return (
    <main className="cinema-container">
      <section className="booking-message">
          <p className="cinema-label">
            購入確認
          </p>
          <h1 className="cinema-page-title">
            確認する購入内容がありません
          </h1>
          <p className="mt-4 text-sm text-[var(--text-secondary)]">
            座席を選択してから購入内容の確認へ進んでください。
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
