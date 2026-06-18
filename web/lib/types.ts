export type LeagueKey = "great" | "ultra" | "master";

export interface LeagueEval {
  meta_score: number | null;
  meta_rank: number | null;
  iv_rank: number;
  iv_of: number;
  iv_pct: number;
  level: number;
  cp: number;
  grade: string;
}

export interface KeeperEval {
  leagues: Record<LeagueKey, LeagueEval>;
  best_league: LeagueKey;
  priority: number;
  verdict: string;
  raids: unknown | null;
  gyms: unknown | null;
  flags: string[];
}

export interface Keeper {
  pokemon_id: number;
  species_id: string;
  name: string;
  family_id: string | null;
  types: string[];
  cp: number;
  hp: number;
  level: number;
  iv_atk: number;
  iv_def: number;
  iv_hp: number;
  iv_pct: number;
  shadow: boolean;
  shiny: boolean;
  lucky: boolean;
  dynamax: boolean;
  gigantamax: boolean;
  gender: string | null;
  fast_move: string | null;
  charged_moves: string[];
  max_moves: { name: string; level: number }[];
  tags: string[];
  caught_date: string | null;
  caught_location: string | null;
  eval: KeeperEval;
}

export interface RosterEntry {
  species_id: string;
  name: string;
  cp: number;
  types: string[];
  favorite: boolean;
  shadow: boolean;
  captured: boolean;
  pokemon_id: number | null;
  legendary: boolean;
  mythical: boolean;
  dynamax: boolean;
  gigantamax: boolean;
  shiny: boolean;
  lucky: boolean;
  perfect: boolean;
  purified?: boolean;
  tags: string[];
}

export interface Worklist {
  needs_appraisal: RosterEntry[];
  needs_moveset: { name: string; pokemon_id: number }[];
}

export interface Dataset {
  generated_at: string;
  count: number;
  owned: number;
  keepers: Keeper[];
  roster: RosterEntry[];
  worklist: Worklist;
}
