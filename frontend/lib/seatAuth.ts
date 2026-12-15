type Params = Record<string, string | string[] | undefined>;
export type AuthPageProps = { searchParams: Promise<Params> };

// Only carry the showing ID, never a user-supplied redirect URL.
export function seatAuthLinks(params: Params) {
  const id = Array.isArray(params.showingId) ? params.showingId[0] : params.showingId;
  const showing = id ? `showingId=${encodeURIComponent(id)}` : "";
  const query = params.from === "seats" ? `?from=seats${showing ? "&" + showing : ""}` : "";
  return {
    login: "/login" + query,
    register: "/register" + query,
    seats: query ? "/seats" + (showing ? "?" + showing : "") : null,
  };
}
