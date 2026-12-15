export type MovieStatus = "COMING_SOON" | "NOW_SHOWING" | "ENDED" | "UNSCHEDULED";
export type Movie = {
  id: string; title: string; genre: string | null; duration_minutes: number | null;
  age_rating: string | null; synopsis: string | null; poster_image: string | null; backdrop_image?: string | null;
  release_date: string | null; screening_start: string | null; screening_end: string | null;
  jp_position?: number | null; preview_keys?: string[];
  trailer_url: string | null; youtube_id: string | null; status: MovieStatus;
  director: string; cast_members: string; distributor: string; official_site_url: string;
  candidate?: boolean; position?: number; rank?: string; demand_score?: number | null;
  tmdb_popularity?: number | null; demand_calculated_at?: string; popularity_updated_at?: string;
  demand_basis?: {rate:number|null; sold:number; supply:number; recent:number; previous:number;
    metrics:Record<string,number|null>; weights:Record<string,number>};
  manual_fields?: string[]; missing_fields?: string[]; release_conflict?: boolean;
  tmdb_id?: number | null; is_published?: boolean; auto_sync_enabled?: boolean;
  last_synced_at?: string | null; sync_error?: string | null;
  created_at: string; updated_at: string; showing_count?: number; has_reservations?: boolean;
};
export type MovieInput = {
  title: string; genre: string; duration_minutes: number; age_rating: string;
  synopsis: string; poster_image: string; backdrop_image?: string; release_date: string; screening_start: string;
  screening_end: string; trailer_url: string; updated_at?: string;
  director: string; cast_members: string; distributor: string; official_site_url: string;
  is_published: boolean;
};
export type AdminSession = { user: { id: number; name: string; email: string; role: "ADMIN" }; csrf_token: string };
export type Showing = {
  presentation_type?: "standard" | "subtitled" | "dubbed";
  publication_status?: "draft" | "on_sale" | "stopped";
  id: string; movie_id: string; movie_title: string; screen_id: string; screen_name: string;
  capacity: number; theater_name: string; show_date: string; start_time: string; end_time: string;
  reserved_count: number; has_reservations: boolean; held_count: number;
  updated_at?: string; prices?: Record<string, number>;
};
export type Screen = { version: string; is_active: boolean; layout: Record<string,number> | null; id: string; name: string; seat_count: number; theater_name: string };
