import CampaignHeader from "../components/CampaignHeader";
import MovieDiscovery from "../components/MovieDiscovery";

export const metadata = { title: "上映作品" };

export default async function NowShowingPage({ searchParams }: PageProps<"/movie-now">) {
  const { view } = await searchParams;
  const initial = view === "showing" || view === "upcoming" || view === "video" || view === "jp" ? view : "all";
  return (
    <div className="min-h-screen bg-[var(--page-bg)] text-[var(--text-primary)]">
      <CampaignHeader />
      <main className="cinema-container cinema-page">
        <header className="cinema-page-heading">
          <h1 className="mt-2 text-[32px] font-bold leading-snug">作品を探す</h1>
          <p className="mt-5 max-w-2xl text-sm leading-7 text-[var(--text-secondary)]">
            日本で公開中の作品も検索できます。空席のある上映回から予約できます。
          </p>
        </header>
        <MovieDiscovery key={initial} initialRelease={initial} />
      </main>
    </div>
  );
}
