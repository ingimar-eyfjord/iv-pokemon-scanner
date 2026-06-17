"use client";

import type { Worklist } from "@/lib/types";
import { TypeBadge } from "@/components/keeper-card";

export function WorklistView({
  worklist,
  onSelectId,
}: {
  worklist: Worklist;
  onSelectId: (id: number) => void;
}) {
  return (
    <div className="grid gap-8 lg:grid-cols-3">
      <section className="lg:col-span-2">
        <h2 className="font-display text-lg font-semibold">
          Needs appraisal{" "}
          <span className="font-mono text-sm text-muted-foreground">
            {worklist.needs_appraisal.length}
          </span>
        </h2>
        <p className="mb-3 text-sm text-muted-foreground">
          Capture an appraisal + detail screenshot for these to evaluate them. Highest CP first.
        </p>
        <div className="max-h-[32rem] divide-y overflow-y-auto rounded-xl border">
          {worklist.needs_appraisal.map((e, i) => (
            <div key={`${e.species_id}-${e.cp}-${i}`} className="flex items-center gap-3 px-4 py-2">
              <span className="w-16 shrink-0 font-mono text-sm tabular-nums text-muted-foreground">
                CP {e.cp}
              </span>
              <span className="font-medium">{e.name}</span>
              {e.favorite && <span className="text-amber-300">★</span>}
              {e.shadow && <span className="text-violet-400">◆</span>}
              <span className="ml-auto flex gap-1">
                {e.types.map((t) => (
                  <TypeBadge key={t} type={t} />
                ))}
              </span>
            </div>
          ))}
          {worklist.needs_appraisal.length === 0 && (
            <p className="px-4 py-8 text-center text-muted-foreground">All caught up. 🎉</p>
          )}
        </div>
      </section>

      <section>
        <h2 className="font-display text-lg font-semibold">
          Missing movesets{" "}
          <span className="font-mono text-sm text-muted-foreground">
            {worklist.needs_moveset.length}
          </span>
        </h2>
        <p className="mb-3 text-sm text-muted-foreground">
          Evaluated, but no fast/charged move captured. Add the detail (scrolled) screenshot.
        </p>
        <div className="divide-y rounded-xl border">
          {worklist.needs_moveset.map((m) => (
            <button
              key={m.pokemon_id}
              onClick={() => onSelectId(m.pokemon_id)}
              className="flex w-full items-center justify-between px-4 py-2 text-left hover:bg-muted/40"
            >
              <span className="font-medium">{m.name}</span>
              <span className="text-xs text-muted-foreground">view →</span>
            </button>
          ))}
          {worklist.needs_moveset.length === 0 && (
            <p className="px-4 py-8 text-center text-muted-foreground">All movesets captured.</p>
          )}
        </div>
      </section>
    </div>
  );
}
