"use client";

import MenuIllustration from "./MenuIllustration";
import "./lounge.css";
import panelStyles from "../components/BookingSidePanel.module.css";

import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  applyFoodSelectionToDraft,
  buildFoodOrder,
  foodCategories, foodItems,
  foodHeroSlides as defaultSlides,
  getFoodItemsByCategory,
  updateFoodQuantity,
} from "@/lib/foodSelection.mjs";
import { getFoodPickupWindow } from "@/lib/reservationExperience.mjs";
import { formatPrice } from "../seats/formatters";
import { useReducedMotion } from "../components/useReducedMotion";
import ReservationHoldTimer from "../components/ReservationHoldTimer";

const draftStorageKey = "movieReservationDraft";

export default function FoodSelectionClient({ menuOnly = false }) {
  const router = useRouter();
  const rawDraft = useSessionStorageValue(draftStorageKey);
  const draft = useMemo(() => parseJson(rawDraft), [rawDraft]);
  const [media, setMedia] = useState({ foods: {}, banners: [] });
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/cinema/catalog-images?menu=1", { signal: controller.signal, cache: "no-store" })
      .then(response => response.ok ? response.json() : null)
      .then(data => { if (data?.foods && Array.isArray(data.banners)) setMedia(data); })
      .catch(() => { /* Keep the bundled menu available offline. */ });
    return () => controller.abort();
  }, []);
  const catalog = useMemo(() => media.menu?.map(row => {
    const existing = foodItems.find(f=>f.id===row.id);
    const category = foodCategories.find(c=>c.id===row.category || c.label===row.category);
    return {...existing,id:row.id,name:row.name,price:row.price,
      categoryIds:category ? [category.id] : existing?.categoryIds ?? ["recommended"],
      sizeLabel:row.size || existing?.sizeLabel || "未登録",description:row.description ?? existing?.description,
      allergenNote:row.allergen_info || "商品ラベルで確認",isAvailable:true};
  }) ?? foodItems, [media.menu]);
  const popcorn = catalog.find(item => item.id === "popcorn-salt" && item.isAvailable);
  const foodHeroSlides = [
    ...media.banners.map(banner => ({
      id: "banner-" + banner.id, title: banner.title, promoLabel: "HAL CINEMA", imageSrc: banner.image_url, offer:banner.body, link:banner.link_url,
    })),
    ...(popcorn ? defaultSlides.map(slide => ({
      ...slide, productName: popcorn.name, priceLabel: popcorn.price.toLocaleString("ja-JP") + "円",
    })) : []),
  ];
  const restoredSelection = useMemo(() => {
    const items = Array.isArray(draft?.foodItems) ? draft.foodItems : [];
    return Object.fromEntries(items.filter((item) => item?.id).map((item) => [
      item.id, Math.max(0, Math.floor(Number(item.quantity) || 0)),
    ]));
  }, [draft]);
  const [selectionOverride, setSelection] = useState(null);
  const selection = selectionOverride ?? restoredSelection;
  const [activeCategoryId, setActiveCategoryId] = useState(foodCategories[0].id);
  const [activePromoIndex, setActivePromoIndex] = useState(0);
  const [isPromoPaused, setIsPromoPaused] = useState(true);
  const reducedMotion = useReducedMotion();
  const bumpTimer = useRef(null);
  const [bumpingFoodId, setBumpingFoodId] = useState("");
  const [summaryPulseKey, setSummaryPulseKey] = useState(0);
  const order = useMemo(() => buildFoodOrder(selection,catalog), [selection,catalog]);

  useEffect(() => {
    if (isPromoPaused || reducedMotion || foodHeroSlides.length < 2) {
      return undefined;
    }

    const timer = window.setInterval(() => {
      setActivePromoIndex((currentIndex) => (
        currentIndex + 1
      ) % foodHeroSlides.length);
    }, 7000);

    return () => window.clearInterval(timer);
  }, [isPromoPaused, reducedMotion, foodHeroSlides.length]);

  useEffect(() => () => window.clearTimeout(bumpTimer.current), []);

  function handleCategoryClick(categoryId) {
    setActiveCategoryId(categoryId);
    document.getElementById(`food-row-${categoryId}`)?.scrollIntoView({
      behavior: reducedMotion ? "instant" : "smooth",
      block: "start",
    });
  }

  function handleQuantityChange(foodId, delta) {
    setSelection((currentSelection) => (
      updateFoodQuantity(currentSelection ?? restoredSelection, foodId, delta,catalog)
    ));
    setSummaryPulseKey((currentKey) => currentKey + 1);

    if (delta > 0) {
      setBumpingFoodId(foodId);
      window.clearTimeout(bumpTimer.current);
      bumpTimer.current = window.setTimeout(() => setBumpingFoodId(""), 260);
    }
  }

  function handleProceed(nextSelection = selection) {
    if (!draft) {
      router.push("/seats");
      return;
    }

    const nextDraft = applyFoodSelectionToDraft(draft, nextSelection,catalog);
    window.sessionStorage.setItem(draftStorageKey, JSON.stringify(nextDraft));
    router.push("/confirm");
  }

  if (!draft && !menuOnly) {
    return <EmptyFoodSelection />;
  }

  return (
    <main className="food-lounge cinema-container cinema-page text-[var(--text-primary)]">
      <header className="cinema-page-heading">
        <p className="lounge-label">HAL CINEMA LOUNGE</p>
        <h1>{menuOnly ? "フードメニュー" : "フードを選ぶ"}</h1>
        <p>{menuOnly ? "ポップコーンやドリンクなどの商品と料金をご覧いただけます。ご注文は座席選択後に追加できます。" : "商品を選んで数量を指定してください。チケットのみの予約もできます。"}</p>
        {menuOnly && <Link href="/movie-now" className="cinema-text-link">映画を選んで予約する</Link>}
      </header>
      {!menuOnly && <ReservationHoldTimer draft={draft} />}
      {media.notices?.map(n=>{
        const food=catalog.find(f=>f.id===n.food_id);
        return <section key={n.id} className="border-b py-4"><h2 className="font-bold">{n.title}</h2>
          <p>{n.body}</p>{food && <button onClick={()=>handleCategoryClick(food.categoryIds[0])}>{food.name}　{formatPrice(food.price)}</button>}
          {n.link_url && <a href={n.link_url} target="_blank" rel="noopener noreferrer">詳しく見る</a>}</section>;
      })}
      {foodHeroSlides.length > 0 && <FoodPromoCarousel
        foodHeroSlides={foodHeroSlides}
        activePromoIndex={activePromoIndex % foodHeroSlides.length}
        onPromoSelect={setActivePromoIndex}
        setIsPromoPaused={setIsPromoPaused}
        isPromoPaused={isPromoPaused}
        reducedMotion={reducedMotion}
      />}
      <div className="w-full">
        <FoodContentGrid
          catalog={catalog} images={media.foods}
          menuOnly={menuOnly}
          activeCategoryId={activeCategoryId}
          bumpingFoodId={bumpingFoodId}
          draft={draft}
          onCategoryClick={handleCategoryClick}
          onProceed={() => handleProceed(selection)}
          onQuantityChange={handleQuantityChange}
          onSkip={() => handleProceed({})}
          order={order}
          selection={selection}
          summaryPulseKey={summaryPulseKey}
        />
      </div>
    </main>
  );
}

function FoodPromoCarousel({ foodHeroSlides, activePromoIndex, onPromoSelect, isPromoPaused, setIsPromoPaused, reducedMotion }) {
  return (
    <section className="promo-banner-shell relative mb-8 overflow-hidden text-white"
      aria-label="おすすめのフード">
      {foodHeroSlides.map((slide, index) => {
        const isActive = index === activePromoIndex;
        return (
          <article key={slide.id} aria-hidden={!isActive}
            className={`promo-frame relative transition-opacity duration-300 ${isActive ? "opacity-100" : "pointer-events-none opacity-0"}`}>
            <div className="promo-banner-fill">
              <Image loading="eager" src={slide.imageSrc} unoptimized={slide.imageSrc.startsWith("/api/")} alt="" aria-hidden="true" fill sizes="(min-width: 1024px) 800px, 100vw" className="object-cover object-center" />
            </div>
            <div className="promo-banner-inner">
              <p className="text-xs font-bold text-white/80">{slide.promoLabel}</p>
              <h2 className="mt-2 text-2xl font-bold leading-snug">{slide.title}</h2>
              {slide.productName && <p className="mt-3 text-sm">{slide.productName}<span className="ml-4 font-mono font-bold">{slide.priceLabel}</span></p>}
              {slide.link && isActive && <a href={slide.link} target="_blank" rel="noopener noreferrer">詳しく見る</a>}
              {slide.offer && <p className="mt-2 text-sm text-white/80">{slide.offer}</p>}
            </div>
          </article>
        );
      })}
      {foodHeroSlides.length > 1 ? <div className="promo-actions">
        <div className="flex items-center gap-1">
          <button type="button" aria-label="前のフード広告" className="grid h-11 w-11 place-items-center rounded border border-white/40 bg-black/25 text-xl hover:bg-black/50"
            onClick={() => onPromoSelect((activePromoIndex - 1 + foodHeroSlides.length) % foodHeroSlides.length)}>‹</button>
          {foodHeroSlides.map((slide, index) => (
            <button key={slide.id} type="button" aria-label={(slide.productName || slide.title) + "の広告を表示"} aria-pressed={index === activePromoIndex}
              onClick={() => onPromoSelect(index)} className="grid h-11 w-11 place-items-center rounded hover:bg-white/15">
              <span aria-hidden="true" className={`h-2.5 w-2.5 rounded-full transition-colors ${index === activePromoIndex ? "bg-white" : "bg-white/40"}`} />
            </button>
          ))}
          <button type="button" aria-label="次のフード広告" className="grid h-11 w-11 place-items-center rounded border border-white/40 bg-black/25 text-xl hover:bg-black/50"
            onClick={() => onPromoSelect((activePromoIndex + 1) % foodHeroSlides.length)}>›</button>
        </div>
        {!reducedMotion && <button type="button" aria-pressed={!isPromoPaused} onClick={() => setIsPromoPaused((paused) => !paused)}
          className="min-h-11 rounded border border-white/40 bg-black/25 px-4 text-xs font-bold hover:bg-black/50">{isPromoPaused ? "自動切替を開始" : "自動切替を停止"}</button>}
      </div> : null}
    </section>
  );
}
function FoodContentGrid({
  catalog, images,
  menuOnly,
  activeCategoryId,
  bumpingFoodId,
  draft,
  onCategoryClick,
  onProceed,
  onQuantityChange,
  onSkip,
  order,
  selection,
  summaryPulseKey,
}) {
  return (
    <div className={`grid w-full gap-8 ${menuOnly ? "" : "lg:grid-cols-[minmax(0,1fr)_340px]"}`}>
      <div className="min-w-0 space-y-8">
        <CategoryTabs
          activeCategoryId={activeCategoryId}
          onCategoryClick={onCategoryClick}
        />
        <FoodRows
          catalog={catalog} images={images}
          menuOnly={menuOnly}
          bumpingFoodId={bumpingFoodId}
          onQuantityChange={onQuantityChange}
          selection={selection}
        />
      </div>

      {!menuOnly && <a className="order-shortcut" href="#concession-order">注文内容を確認 <span>フード {formatPrice(order.totalPrice)} ↓</span></a>}
      {!menuOnly && <OrderSummary
          draft={draft}
          onProceed={onProceed}
          onSkip={onSkip}
          order={order}
          summaryPulseKey={summaryPulseKey}
      />}
    </div>
  );
}

function CategoryTabs({ activeCategoryId, onCategoryClick }) {
  return (
    <nav
      className="category-tabs"
      aria-label="フードカテゴリ"
    >
      {foodCategories.map((category) => {
        const isActive = category.id === activeCategoryId;

        return (
          <button
            key={category.id}
            type="button"
            aria-pressed={isActive}
            onClick={() => onCategoryClick(category.id)}
          >
            {category.label}
          </button>
        );
      })}
    </nav>
  );
}

function FoodRows({ catalog, images, bumpingFoodId, onQuantityChange, selection, menuOnly }) {
  return (
    <div className="space-y-8">
      {foodCategories.map((category) => (
        <section
          key={category.id}
          id={`food-row-${category.id}`}
          className="menu-section"
        >
          <div className="mb-4 flex items-center justify-between gap-4">
            <div>
              <h2 className="mt-1 text-2xl font-black text-[var(--text-primary)]">
                {category.label}
              </h2>
            </div>

          </div>

          <div
            id={`food-rail-${category.id}`}
            className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3"
          >
            {getFoodItemsByCategory(category.id,catalog).map((item) => (
              <FoodCard
                menuOnly={menuOnly}
                key={`${category.id}-${item.id}`}
                isBumping={bumpingFoodId === item.id}
                item={images[item.id] ? { ...item, imageSrc: images[item.id] } : item}
                onQuantityChange={onQuantityChange}
                quantity={menuOnly ? 0 : selection[item.id] ?? 0}
              />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

function FoodCard({ isBumping, item, onQuantityChange, quantity, menuOnly }) {
  const isAvailable = item.isAvailable !== false;

  return (
    <article
      className={[
        "food-item",
        quantity > 0 ? "picked" : "",
        isBumping ? "is-bumping" : "",
      ].join(" ")}
    >
      {quantity > 0 ? (
        <span className="selected-badge absolute right-3 top-3 z-20 grid h-8 min-w-8 place-items-center rounded-full bg-[var(--button-bg)] px-2 font-mono text-sm font-black text-white shadow-sm">
          {quantity}
        </span>
      ) : null}

      <div className="menu-photo" data-product={item.id}>
        {item.imageSrc ?
          <Image
            src={item.imageSrc}
            unoptimized={item.imageSrc.startsWith("/api/")}
            alt={item.name + "の商品イメージ"}
            fill
            sizes="(max-width: 640px) 96vw, 420px"
            className="object-cover"
          /> : <MenuIllustration id={item.id} />}
        {item.badge && <span className="food-tag">{item.badge}</span>}
      </div>
      <div className="flex flex-col p-4">
        <h3 className="text-lg font-semibold leading-tight text-[var(--text-primary)]">
          {item.name}
        </h3>
        <p className="mt-2 min-h-10 text-xs leading-5 text-[var(--text-secondary)]">
          {item.description}
        </p>
        <dl className="mt-3 space-y-1 border-t border-[var(--border-subtle)] pt-3 text-xs text-[var(--text-secondary)]">
          <div className="flex justify-between gap-3">
            <dt>サイズ</dt>
            <dd className="font-semibold text-[var(--text-primary)]">{item.sizeLabel}</dd>
          </div>
          <div className="flex justify-between gap-3">
            <dt>アレルギー</dt>
            <dd className="text-right font-semibold text-[var(--text-primary)]">{item.allergenNote}</dd>
          </div>
          <div className="flex justify-between gap-3">
            <dt>販売状況</dt>
            <dd className={isAvailable ? "font-semibold text-[var(--success)]" : "font-semibold text-[var(--danger)]"}>
              {isAvailable ? "注文受付中" : "売り切れ"}
            </dd>
          </div>
        </dl>
        <div className="mt-auto flex items-end justify-between gap-3 pt-4">
          <p className="font-mono text-xl font-semibold text-[var(--text-primary)]">
            {formatPrice(item.price)}
          </p>
          {!menuOnly && <div className="quantity-stepper">
            <button
              type="button"
              aria-label={item.name + "を減らす"}
              onClick={() => onQuantityChange(item.id, -1)}
              disabled={quantity === 0}
              className="grid h-11 place-items-center bg-[var(--surface-bg)] text-lg font-semibold text-[var(--text-secondary)] transition-colors hover:bg-[var(--surface-muted)] disabled:cursor-not-allowed disabled:opacity-35"
            >
              -
            </button>
            <span className="grid h-11 place-items-center bg-[var(--surface-muted)] font-mono text-sm font-semibold text-[var(--text-primary)]">
              {quantity}
            </span>
            <button
              type="button"
              aria-label={item.name + "を増やす"}
              onClick={() => onQuantityChange(item.id, 1)}
              disabled={!isAvailable}
              className={[
                "grid h-11 place-items-center bg-[var(--button-bg)] text-lg font-semibold text-white transition-[transform,background-color] hover:bg-[var(--button-hover)] disabled:cursor-not-allowed disabled:bg-[var(--disabled-bg)]",
                isBumping ? "is-bumping" : "",
              ].join(" ")}
            >
              +
            </button>
          </div>}
        </div>
      </div>
    </article>
  );
}
function OrderSummary({ draft, onProceed, onSkip, order, summaryPulseKey }) {
  const ticketTotalPrice = draft.ticketTotalPrice ?? draft.totalPrice ?? 0;
  const totalPrice = ticketTotalPrice + order.totalPrice;
  const showStartAt = draft.screeningDate && draft.screeningTime
    ? `${draft.screeningDate}T${draft.screeningTime}:00+09:00`
    : "";
  const pickup = getFoodPickupWindow(showStartAt);

  return (
    <aside id="concession-order" tabIndex={-1} className={"lg:sticky lg:top-28 lg:h-fit" + " " + panelStyles.panel}>
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--surface-bg)] p-6 shadow-sm">
        <p className="text-[10px] font-black uppercase tracking-wide text-[var(--text-muted)]">
          注文内容
        </p>
        <h2 className="mt-2 text-2xl font-semibold text-[var(--text-primary)]">
          ご注文の合計
        </h2>
        <p className="mt-3 text-sm leading-6 text-[var(--text-muted)]">
          選ばなくても支払いへ進めます。選んだ商品は購入内容に追加されます。
        </p>

        <dl className="mt-5 space-y-3 border border-[var(--border-subtle)] bg-[var(--surface-muted)] p-4 text-sm">
          <ReservationRow label="作品" value={draft.movieTitle ?? "作品名未設定"} />
          <ReservationRow label="日時" value={`${draft.screeningDate ?? "--"} ${draft.screeningTime ?? "--"}`} />
          <ReservationRow label="スクリーン" value={draft.screenName ?? "--"} />
          <ReservationRow label="座席" value={(draft.seatLabels ?? draft.seatIds)?.join(", ") || "--"} />
        </dl>

        <div className="mt-4 border-l-4 border-[var(--danger)] bg-[var(--selection-soft)] p-4 text-sm leading-6 text-[var(--text-secondary)]">
          <p className="font-bold text-[var(--text-primary)]">受取時間 {pickup.timeLabel}</p>
          <p>受取場所 {pickup.locationLabel}</p>
        </div>

        <div className="mt-6 divide-y divide-[var(--border-subtle)] border-y border-[var(--border-subtle)]">
          <SummaryRow label="チケット" value={formatPrice(ticketTotalPrice)} />
          <SummaryRow label={`フード ${order.totalQuantity}点`} value={formatPrice(order.totalPrice)} />
          <SummaryRow
            key={`total-${summaryPulseKey}`}
            label="合計"
            value={formatPrice(totalPrice)}
            large
            pulse
          />
        </div>

        <div aria-live="polite" aria-atomic="true" className="mt-5 min-h-20 space-y-2">
          {order.items.length > 0 ? (
            order.items.map((item) => (
              <div key={item.id} className="flex justify-between gap-3 text-sm">
                <span className="min-w-0 text-[var(--text-secondary)]">
                  {item.name} x {item.quantity}
                </span>
                <span className="font-mono font-semibold text-[var(--text-primary)]">
                  {formatPrice(item.lineTotal)}
                </span>
              </div>
            ))
          ) : (
            <p className="text-sm text-[var(--text-muted)]">
              フードはまだ選択されていません。
            </p>
          )}
        </div>

        <button
          type="button"
          onClick={onProceed}
          className="mt-6 w-full bg-[var(--button-bg)] px-5 py-4 text-sm font-semibold tracking-[0.12em] text-white transition-colors hover:bg-[var(--button-hover)]"
        >
          支払いへ進む
        </button>

        <button
          type="button"
          onClick={onSkip}
          className="mt-3 w-full border border-[var(--border-subtle)] px-5 py-4 text-sm font-semibold text-[var(--text-secondary)] transition-colors hover:bg-[var(--surface-muted)]"
        >
          今回は注文しない
        </button>
      </div>
    </aside>
  );
}

function ReservationRow({ label, value }) {
  return (
    <div className="grid grid-cols-[72px_1fr] gap-3">
      <dt className="text-[var(--text-muted)]">{label}</dt>
      <dd className="text-right font-semibold text-[var(--text-primary)]">{value}</dd>
    </div>
  );
}

function SummaryRow({ label, value, large = false, pulse = false }) {
  return (
    <div className="flex items-center justify-between gap-4 py-4">
      <span className="text-sm text-[var(--text-muted)]">{label}</span>
      <span
        className={[
          "text-right font-mono font-semibold text-[var(--text-primary)]",
          large ? "text-xl font-black" : "text-lg",
          pulse ? "food-summary-pulse" : "",
        ].join(" ")}
      >
        {value}
      </span>
    </div>
  );
}

function EmptyFoodSelection() {
  return (
    <main className="cinema-container">
      <section className="booking-message">
        <p className="text-[10px] font-black uppercase tracking-wide text-[var(--text-muted)]">
          Food Selection
        </p>
        <h1 className="cinema-page-title mt-3">座席選択から始めてください</h1>
        <p className="mt-3 text-sm leading-6 text-[var(--text-muted)]">
          フードは予約内容に追加するため、先に座席を選択する必要があります。
        </p>
        <Link
          href="/seats"
          className="cinema-button mt-6"
        >
          座席選択へ
        </Link>
      </section>
    </main>
  );
}

function useSessionStorageValue(key) {
  return useSyncExternalStore(
    () => () => {},
    () => window.sessionStorage.getItem(key),
    () => null,
  );
}

function parseJson(value) {
  if (!value) {
    return null;
  }

  try {
    return JSON.parse(value);
  } catch {
    return null;
  }
}






