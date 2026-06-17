"use client";

import { Card } from "@/components/ui/card";
import type { Keeper } from "@/lib/types";
import { GRADE_COLOR, LEAGUES, priorityTier, typeColor } from "@/lib/pokemon";

export function TypeBadge({ type }: { type: string }) {
  const c = typeColor(type);
  return (
    <span
      className="rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide"
      style={{
        backgroundColor: `color-mix(in oklab, ${c} 20%, transparent)`,
        color: c,
        boxShadow: `inset 0 0 0 1px color-mix(in oklab, ${c} 45%, transparent)`,
      }}
    >
      {type}
    </span>
  );
}

export function GradeChip({ label, grade }: { label: string; grade: string }) {
  const c = GRADE_COLOR[grade] ?? "var(--muted-foreground)";
  return (
    <div className="flex items-center gap-1.5 rounded-md bg-muted/50 px-2 py-1">
      <span className="text-[10px] font-medium text-muted-foreground">{label}</span>
      <span className="font-mono text-sm font-bold leading-none" style={{ color: c }}>
        {grade}
      </span>
    </div>
  );
}

export function KeeperCard({ keeper, onSelect }: { keeper: Keeper; onSelect: () => void }) {
  const ev = keeper.eval;
  const tier = priorityTier(ev.priority);
  return (
    <Card
      onClick={onSelect}
      className="group relative cursor-pointer gap-0 overflow-hidden p-0 transition-all duration-200 hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-xl hover:shadow-black/30"
    >
      <span className="absolute left-0 top-0 h-full w-1" style={{ backgroundColor: tier.color }} />
      <div className="flex items-start justify-between gap-3 px-5 pt-4">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <h3 className="truncate font-display text-lg font-semibold leading-none">{keeper.name}</h3>
            {keeper.shiny && <span title="shiny">✨</span>}
            {keeper.shadow && <span title="shadow" className="text-violet-400">◆</span>}
            {keeper.lucky && <span title="lucky" className="text-amber-300">✦</span>}
          </div>
          <div className="mt-2 flex flex-wrap gap-1">
            {keeper.types.map((t) => (
              <TypeBadge key={t} type={t} />
            ))}
          </div>
        </div>
        <div className="shrink-0 text-right">
          <div className="font-mono text-2xl font-bold leading-none tabular-nums">
            {keeper.iv_pct}
            <span className="text-sm text-muted-foreground">%</span>
          </div>
          <div className="mt-1 font-mono text-[10px] text-muted-foreground">
            CP {keeper.cp} · L{keeper.level}
          </div>
        </div>
      </div>

      <p className="mt-3 px-5 text-sm text-muted-foreground">{ev.verdict.split(" · ")[0]}</p>

      <div className="mt-3 flex gap-1.5 px-5">
        {LEAGUES.map((l) => (
          <GradeChip key={l.key} label={l.short} grade={ev.leagues[l.key].grade} />
        ))}
      </div>

      {ev.flags.length > 0 && (
        <div className="mt-3 border-t px-5 py-2 text-[11px] text-primary/90">▸ {ev.flags[0]}</div>
      )}

      <div className="mt-auto flex items-center gap-2 px-5 pb-4 pt-3">
        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
          <span
            className="block h-full rounded-full"
            style={{ width: `${ev.priority}%`, backgroundColor: tier.color }}
          />
        </div>
        <span className="font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
          {tier.label} · {ev.priority}
        </span>
      </div>
    </Card>
  );
}
