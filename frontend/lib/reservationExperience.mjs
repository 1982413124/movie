export const MEMBER_REWARD_RULE = Object.freeze({
  monthlyTarget: 3,
  rewardLabel: "Mサイズドリンク無料",
});

export const FOOD_PICKUP_RULE = Object.freeze({
  opensMinutesBefore: 20,
  closesMinutesBefore: 5,
  locationLabel: "フード受取カウンター",
});

function normalizeStatus(value) {
  return String(value ?? "").trim().toLowerCase();
}

function getJapanYearMonth(now = new Date()) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Tokyo",
    year: "numeric",
    month: "2-digit",
  }).formatToParts(now);
  const year = parts.find((part) => part.type === "year")?.value;
  const month = parts.find((part) => part.type === "month")?.value;

  return {
    year: Number(year),
    month: Number(month),
    monthText: month ?? "",
  };
}

function getJapanMonthPrefix(now = new Date()) {
  const { year, monthText } = getJapanYearMonth(now);
  return year && monthText ? `${year}-${monthText}` : "";
}

export function getMonthlyBenefitPeriod(now = new Date()) {
  const { year, month, monthText } = getJapanYearMonth(now);

  if (!year || !month || !monthText) {
    return {
      startDate: "",
      endDate: "",
      label: "対象期間を確認できません",
    };
  }

  const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const lastDayText = String(lastDay).padStart(2, "0");

  return {
    startDate: `${year}-${monthText}-01`,
    endDate: `${year}-${monthText}-${lastDayText}`,
    label: `対象期間：${year}年${month}月1日〜${month}月${lastDay}日`,
  };
}

export function getShowStartDate(history) {
  const source = history?.showStartAt;

  if (!source) {
    return null;
  }

  const date = new Date(source);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function isCanceledOrRefunded(history) {
  const orderStatus = normalizeStatus(history?.orderStatus ?? history?.status);
  const paymentStatus = normalizeStatus(history?.paymentStatus);

  return (
    orderStatus === "cancelled" ||
    orderStatus === "canceled" ||
    orderStatus === "キャンセル済み" ||
    paymentStatus === "refunded" ||
    orderStatus === "返金済み"
  );
}

export function isPaidReservation(history) {
  const order = normalizeStatus(history?.orderStatus);
  return !["pending", "expired"].includes(order) &&
    normalizeStatus(history?.paymentStatus) === "paid" && !isCanceledOrRefunded(history);
}

export function isUpcomingReservation(history, now = new Date()) {
  const showStart = getShowStartDate(history);

  return Boolean(showStart && showStart.getTime() > now.getTime() && isPaidReservation(history));
}

export function findNextReservation(histories, now = new Date()) {
  if (!Array.isArray(histories)) {
    return null;
  }

  return (
    histories
      .filter((history) => isUpcomingReservation(history, now))
      .sort((first, second) => {
        const firstTime = getShowStartDate(first)?.getTime() ?? Number.POSITIVE_INFINITY;
        const secondTime = getShowStartDate(second)?.getTime() ?? Number.POSITIVE_INFINITY;
        return firstTime - secondTime;
      })[0] ?? null
  );
}

export function calculateMonthlyMemberProgress(histories, now = new Date()) {
  const monthPrefix = getJapanMonthPrefix(now);
  const uniqueReservationIds = new Set();

  for (const history of Array.isArray(histories) ? histories : []) {
    const reservationId = String(history?.id ?? "").trim();

    if (
      reservationId &&
      history?.showDate?.startsWith(monthPrefix) &&
      isPaidReservation(history)
    ) {
      uniqueReservationIds.add(reservationId);
    }
  }

  const completed = uniqueReservationIds.size;
  const remaining = Math.max(0, MEMBER_REWARD_RULE.monthlyTarget - completed);

  return {
    completed,
    remaining,
    target: MEMBER_REWARD_RULE.monthlyTarget,
    rewardLabel: MEMBER_REWARD_RULE.rewardLabel,
    ratio: Math.min(1, completed / MEMBER_REWARD_RULE.monthlyTarget),
  };
}

export function getReservationDisplayStatus(history, now = new Date()) {
  if (normalizeStatus(history?.paymentStatus) === "refunded" && history?.refundMode !== "simulation") {
    return "返金済み";
  }

  if (isCanceledOrRefunded(history)) {
    return "キャンセル済み";
  }

  const showStart = getShowStartDate(history);
  if (showStart && showStart.getTime() <= now.getTime()) {
    return "上映終了";
  }

  if (normalizeStatus(history?.paymentStatus) === "paid") {
    return "支払い済み";
  }

  return "予約済み";
}

export { canCancelReservation } from "./reservationCancellation.mjs";

export function formatFoodSummary(foodItems) {
  if (!Array.isArray(foodItems) || foodItems.length === 0) {
    return "注文なし";
  }

  return foodItems.map((item) => `${item.name} × ${item.quantity}`).join("、");
}

function formatTime(date) {
  return new Intl.DateTimeFormat("ja-JP", {
    timeZone: "Asia/Tokyo",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

export function getFoodPickupWindow(showStartAt) {
  const showStart = getShowStartDate({ showStartAt });

  if (!showStart) {
    return {
      timeLabel: "上映前に予約詳細で確認",
      locationLabel: FOOD_PICKUP_RULE.locationLabel,
    };
  }

  const opensAt = new Date(showStart.getTime() - FOOD_PICKUP_RULE.opensMinutesBefore * 60 * 1000);
  const closesAt = new Date(showStart.getTime() - FOOD_PICKUP_RULE.closesMinutesBefore * 60 * 1000);

  return {
    timeLabel: `${formatTime(opensAt)}〜${formatTime(closesAt)}`,
    locationLabel: FOOD_PICKUP_RULE.locationLabel,
  };
}

export function getFoodPickupDetails(history) {
  if (!history?.foodItems?.length) {
    return null;
  }

  return getFoodPickupWindow(history.showStartAt);
}
