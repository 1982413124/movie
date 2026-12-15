import Image from "next/image";

const rankImages = {
  bronze: "/images/UI/Membership/499b6076-2826-43cc-8854-bdc9c5547e20_r1_c1.png",
  silver: "/images/UI/Membership/499b6076-2826-43cc-8854-bdc9c5547e20_r1_c2.png",
  gold: "/images/UI/Membership/499b6076-2826-43cc-8854-bdc9c5547e20_r1_c3.png",
  platinum: "/images/UI/Membership/499b6076-2826-43cc-8854-bdc9c5547e20_r1_c4.png",
};

type Rank = { id: keyof typeof rankImages; label: string; minimum: number; benefit: string };

export type MemberRankSummary = {
  rank: Rank["id"];
  visits: number;
  ranks: Rank[];
  available: { id: number; label: string }[];
};

function Badge({ rank, size }: { rank: Rank; size: number }) {
  return <Image src={rankImages[rank.id]} alt="" width={size} height={size}
    className="shrink-0 object-contain" style={{ width: size, height: size }} />;
}

export default function MemberRankPanel({ summary }: { summary: MemberRankSummary }) {
  const { ranks, visits, available } = summary;
  const index = ranks.findIndex(rank => rank.id === summary.rank);
  const current = ranks[index];
  const next = ranks[index + 1];

  return <div className="member-rank-panel" data-rank={current.id}>
    <section aria-label="現在の会員ランク">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Badge rank={current} size={76} />
        <div>
          <p className="text-xs text-[var(--text-secondary)]">現在の会員ランク</p>
          <h3 className="mt-1 text-2xl font-bold">{current.label}</h3>
        </div>
        <p className="member-visit-count">直近12か月の利用回数
          <strong>{visits}<span className="ml-1 text-base">回</span></strong>
        </p>
      </div>
      {next && <div className="mt-4">
        <div role="progressbar" aria-label={next.label + "までの利用回数"}
          aria-valuemin={0} aria-valuenow={visits} aria-valuemax={next.minimum}
          aria-valuetext={`${next.minimum}回のうち${visits}回`} className="member-rank-track">
          <span style={{ width: `${100 * visits / next.minimum}%` }} />
        </div>
        <div className="mt-3 flex flex-wrap items-baseline justify-between gap-1">
          <p className="font-bold">あと{next.minimum - visits}回の利用で{next.label}会員</p>
          <p className="text-sm">{next.label}特典　{next.benefit}</p>
        </div>
      </div>}
    </section>
    {(available.length > 0 || !next) && <section className="member-available">
      <h4 className="font-bold">今月使える特典</h4>
      {available.length ? <ul>{available.map(item => <li key={item.id}>{item.label}</li>)}</ul>
        : <p>今月の未使用特典はありません。</p>}
    </section>}
    <section className="member-rank-benefits-summary">
      <h4 className="mb-3 font-bold">ランク特典一覧</h4>
      <ol>
        {ranks.map((rank, i) => {
          const upper = ranks[i + 1]?.minimum;
          return <li key={rank.id} aria-current={rank === current ? "step" : undefined}>
            <Badge rank={rank} size={36} />
            <span className="font-bold">{rank.label}</span>
            <span>{rank.minimum}{upper ? `〜${upper - 1}回` : "回以上"}</span>
            <span className="member-reward">{rank.benefit}</span>
            {rank === current && <span className="member-current">現在</span>}
          </li>;
        })}
      </ol>
    </section>
    <p className="text-[13px] leading-5 text-[var(--text-secondary)]">
      入場記録がないため、支払い済みで上映が終了した有効な予約を数えます。同じ上映回は席数や注文数にかかわらず1回です。
    </p>
  </div>;
}
