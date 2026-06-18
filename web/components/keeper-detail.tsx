"use client";

import type { Keeper } from "@/lib/types";
import { GRADE_COLOR, LEAGUES, titleCase } from "@/lib/pokemon";
import { TypeBadge, DynamaxBadge } from "@/components/keeper-card";

function dedupeMaxMoves(moves: { name: string; level: number }[]) {
  const byName = new Map<string, number>();
  for (const m of moves) {
    const prev = byName.get(m.name);
    if (prev === undefined || m.level > prev) byName.set(m.name, m.level);
  }
  return Array.from(byName, ([name, level]) => ({ name, level }));
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-lg bg-muted/40 px-3 py-2">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className="font-mono text-lg font-semibold tabular-nums">{value}</div>
    </div>
  );
}

export function KeeperDetail({ keeper }: { keeper: Keeper }) {
  const ev = keeper.eval;
  const maxMoves = dedupeMaxMoves(keeper.max_moves);
  return (
    <div className="space-y-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="font-display text-2xl font-bold">{keeper.name}</h2>
            {keeper.shiny && <span title="shiny">✨</span>}
            {keeper.shadow && <span className="text-violet-400" title="shadow">◆</span>}
            {keeper.lucky && <span className="text-amber-300" title="lucky">✦</span>}
            <DynamaxBadge keeper={keeper} />
          </div>
          <div className="mt-2 flex gap-1">
            {keeper.types.map((t) => (
              <TypeBadge key={t} type={t} />
            ))}
          </div>
        </div>
        <p className="max-w-[15rem] text-right text-sm text-primary">{ev.verdict}</p>
      </div>

      <div className="grid grid-cols-4 gap-2">
        <Stat label="IV" value={`${keeper.iv_atk}/${keeper.iv_def}/${keeper.iv_hp}`} />
        <Stat label="IV %" value={`${keeper.iv_pct}%`} />
        <Stat label="CP" value={keeper.cp} />
        <Stat label="Level" value={keeper.level} />
      </div>

      <div>
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          PvP by league
        </h3>
        <div className="overflow-hidden rounded-lg border">
          <table className="w-full text-sm">
            <thead className="bg-muted/40 text-[10px] uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="px-3 py-2 text-left font-medium">League</th>
                <th className="px-3 py-2 text-left font-medium">Grade</th>
                <th className="px-3 py-2 text-right font-medium">Species meta</th>
                <th className="px-3 py-2 text-right font-medium">Your IV rank</th>
                <th className="px-3 py-2 text-right font-medium">Build</th>
              </tr>
            </thead>
            <tbody className="font-mono tabular-nums">
              {LEAGUES.map((l) => {
                const le = ev.leagues[l.key];
                const best = l.key === ev.best_league;
                return (
                  <tr key={l.key} className={`border-t ${best ? "bg-primary/5" : ""}`}>
                    <td className="px-3 py-2 font-sans">
                      {l.label} {best && <span className="text-primary">★</span>}
                    </td>
                    <td className="px-3 py-2 font-bold" style={{ color: GRADE_COLOR[le.grade] }}>
                      {le.grade}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {le.meta_score != null ? `#${le.meta_rank} · ${le.meta_score}` : "—"}
                    </td>
                    <td className="px-3 py-2 text-right">
                      #{le.iv_rank}/{le.iv_of} ({le.iv_pct}%)
                    </td>
                    <td className="px-3 py-2 text-right text-muted-foreground">
                      L{le.level} · {le.cp}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4 text-sm">
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Moveset
          </h3>
          {keeper.fast_move || keeper.charged_moves.length ? (
            <p>
              {keeper.fast_move ?? "—"}
              {keeper.charged_moves.length > 0 && ` + ${keeper.charged_moves.join(", ")}`}
            </p>
          ) : (
            <p className="text-muted-foreground">not captured</p>
          )}
        </div>
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Caught
          </h3>
          <p className="text-muted-foreground">
            {keeper.caught_date ?? "?"}
            {keeper.caught_location ? ` · ${keeper.caught_location}` : ""}
          </p>
        </div>
      </div>

      {(keeper.dynamax || keeper.gigantamax || keeper.max_moves.length > 0) && (
        <div>
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Max Moves
          </h3>
          {maxMoves.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {maxMoves.map((m) => (
                <span
                  key={m.name}
                  className="inline-flex items-center gap-1.5 rounded-md bg-muted/50 px-2 py-1 text-sm"
                >
                  {m.name}
                  <span
                    className={`font-mono text-[10px] uppercase tracking-wide ${
                      m.level > 0 ? "text-muted-foreground" : "text-muted-foreground/60"
                    }`}
                  >
                    {m.level > 0 ? `Lv ${m.level}` : "Locked"}
                  </span>
                </span>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">Dynamax — max moves not captured</p>
          )}
        </div>
      )}

      {(ev.flags.length > 0 || keeper.tags.length > 0) && (
        <div className="space-y-2">
          {keeper.tags.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {keeper.tags.map((t) => (
                <span key={t} className="rounded-full bg-muted px-2 py-0.5 text-xs">
                  {t}
                </span>
              ))}
            </div>
          )}
          {ev.flags.map((f) => (
            <p key={f} className="text-sm text-primary/90">
              ▸ {f}
            </p>
          ))}
        </div>
      )}

      <p className="text-[11px] text-muted-foreground">
        Raids &amp; gyms scoring: {ev.raids === null ? "pending" : "ready"} · best role:{" "}
        {titleCase(ev.best_league)} League
      </p>
    </div>
  );
}
