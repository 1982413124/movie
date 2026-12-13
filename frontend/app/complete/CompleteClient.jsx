"use client";

import { useMemo, useSyncExternalStore } from "react";
import CompletionActions from "./CompletionActions";
import CompletionHeader from "./CompletionHeader";
import EmptyCompletion from "./EmptyCompletion";
import PurchaseSummary from "./PurchaseSummary";

const completedStorageKey = "movieCompletedPurchase";

export default function CompleteClient() {
  const rawDetails = useSessionStorageValue(completedStorageKey);
  const details = useMemo(() => parseJson(rawDetails), [rawDetails]);

  if (!details) {
    return <EmptyCompletion />;
  }

  return (
    <main className="receipt cinema-container grid gap-6 py-8 text-[var(--text-primary)] md:grid-cols-[minmax(0,0.85fr)_minmax(420px,1.15fr)]">
      <div className="space-y-6">
        <CompletionHeader details={details} />
        <CompletionActions />
      </div>
      <PurchaseSummary details={details} />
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
