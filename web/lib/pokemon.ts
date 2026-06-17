import type { LeagueKey } from "./types";

export const POKEMON_TYPES = [
  "normal", "fire", "water", "electric", "grass", "ice", "fighting", "poison",
  "ground", "flying", "psychic", "bug", "rock", "ghost", "dragon", "dark", "steel", "fairy",
] as const;

export function typeColor(type: string): string {
  const t = type.toLowerCase();
  return (POKEMON_TYPES as readonly string[]).includes(t) ? `var(--type-${t})` : "var(--type-normal)";
}

export const GRADE_COLOR: Record<string, string> = {
  A: "#46d369",
  B: "#9ae66e",
  C: "#e3b341",
  D: "#f0883e",
  F: "#f85149",
  "—": "var(--muted-foreground)",
};

export const LEAGUES: { key: LeagueKey; label: string; short: string }[] = [
  { key: "great", label: "Great League", short: "GL" },
  { key: "ultra", label: "Ultra League", short: "UL" },
  { key: "master", label: "Master League", short: "ML" },
];

export function titleCase(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** A 0–100 priority mapped to a tier label for triage. */
export function priorityTier(p: number): { label: string; color: string } {
  if (p >= 92) return { label: "Standout", color: "var(--primary)" };
  if (p >= 82) return { label: "Strong", color: "#9ae66e" };
  if (p >= 70) return { label: "Useful", color: "#e3b341" };
  return { label: "Bench", color: "var(--muted-foreground)" };
}
