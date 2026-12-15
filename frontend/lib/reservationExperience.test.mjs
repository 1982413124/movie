import assert from "node:assert/strict";
import { test } from "node:test";

import {
  calculateMonthlyMemberProgress,
  findNextReservation,
  getFoodPickupDetails,
  getMonthlyBenefitPeriod,
  getReservationDisplayStatus,
} from "./reservationExperience.mjs";

const now = new Date("2026-07-14T03:00:00.000Z");

test("next reservation ignores past, canceled, refunded, and unpaid entries", () => {
  const histories = [
    { id: "5", showStartAt: "2026-07-14T15:00:00+09:00", paymentStatus: "paid", orderStatus: "expired" },
    { id: "1", showStartAt: "2026-07-14T18:00:00+09:00", paymentStatus: "refunded", orderStatus: "cancelled" },
    { id: "2", showStartAt: "2026-07-14T17:00:00+09:00", paymentStatus: "unpaid", orderStatus: "pending" },
    { id: "3", showStartAt: "2026-07-14T19:00:00+09:00", paymentStatus: "paid", orderStatus: "paid" },
    { id: "4", showStartAt: "2026-07-14T16:00:00+09:00", paymentStatus: "paid", orderStatus: "paid" },
  ];

  assert.equal(findNextReservation(histories, now)?.id, "4");
});

test("member progress counts unique paid reservations in the Japan calendar month", () => {
  const histories = [
    { id: "1", showDate: "2026-07-01", paymentStatus: "paid", orderStatus: "paid" },
    { id: "1", showDate: "2026-07-01", paymentStatus: "paid", orderStatus: "paid" },
    { id: "2", showDate: "2026-07-20", paymentStatus: "paid", orderStatus: "paid" },
    { id: "3", showDate: "2026-07-21", paymentStatus: "refunded", orderStatus: "cancelled" },
    { id: "4", showDate: "2026-06-30", paymentStatus: "paid", orderStatus: "paid" },
  ];

  assert.deepEqual(calculateMonthlyMemberProgress(histories, now), {
    completed: 2,
    remaining: 1,
    target: 3,
    rewardLabel: "Mサイズドリンク無料",
    ratio: 2 / 3,
  });
});

test("member benefit period follows the Japan calendar month", () => {
  assert.deepEqual(getMonthlyBenefitPeriod(now), {
    startDate: "2026-07-01",
    endDate: "2026-07-31",
    label: "対象期間：2026年7月1日〜7月31日",
  });
});

test("food pickup window is derived from the screening start time", () => {
  assert.deepEqual(
    getFoodPickupDetails({
      showStartAt: "2026-07-14T18:20:00+09:00",
      foodItems: [{ name: "塩ポップコーン", quantity: 1 }],
    }),
    {
      timeLabel: "18:00〜18:15",
      locationLabel: "フード受取カウンター",
    },
  );
});

test("display status keeps refunded reservations distinct", () => {
  assert.equal(
    getReservationDisplayStatus({ paymentStatus: "refunded", orderStatus: "cancelled" }, now),
    "返金済み",
  );
});
