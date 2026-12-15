import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { backendUrl } from "@/lib/cinema-server";
import { seatAuthLinks, type AuthPageProps } from "@/lib/seatAuth";
import CampaignHeader from "../components/CampaignHeader";
import SeatSelectionClient from "./SeatSelectionClient";

export const metadata = { title: "座席を選ぶ" };

export default async function SeatsPage({ searchParams }: AuthPageProps) {
  const links = seatAuthLinks({ from: "seats", showingId: (await searchParams).showingId });
  const cookie = (await cookies()).get("cinema_member_session");
  if (!cookie?.value) redirect(links.login);

  const session = await fetch(`${backendUrl()}/api/member/session`, {
    headers: { Cookie: `cinema_member_session=${encodeURIComponent(cookie.value)}` },
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
    redirect: "error",
  }).catch(() => null);
  if (session?.status === 401) redirect(links.login);
  if (!session?.ok) {
    return (
      <>
        <CampaignHeader />
        <main className="cinema-container py-10 text-center">
          <p role="alert">ログイン状態を確認できませんでした。</p>
          <a className="cinema-text-link" href={links.seats ?? "/seats"}>もう一度試す</a>
        </main>
      </>
    );
  }

  return (
    <div className="min-h-screen bg-[var(--page-bg)] text-[var(--text-primary)]">
      <CampaignHeader />
      <SeatSelectionClient />
    </div>
  );
}
