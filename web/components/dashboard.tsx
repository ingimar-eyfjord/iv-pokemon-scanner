"use client";

import { useMemo, useState } from "react";
import type { Keeper } from "@/lib/types";
import { KeeperCard } from "@/components/keeper-card";
import { KeeperDetail } from "@/components/keeper-detail";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

type SortKey = "priority" | "iv" | "cp" | "name";

const SORTS: { key: SortKey; label: string }[] = [
  { key: "priority", label: "Importance" },
  { key: "iv", label: "IV %" },
  { key: "cp", label: "CP" },
  { key: "name", label: "Name" },
];

const COMPARATORS: Record<SortKey, (a: Keeper, b: Keeper) => number> = {
  priority: (a, b) => b.eval.priority - a.eval.priority,
  iv: (a, b) => b.iv_pct - a.iv_pct,
  cp: (a, b) => b.cp - a.cp,
  name: (a, b) => a.name.localeCompare(b.name),
};

export function Dashboard({ keepers, generatedAt }: { keepers: Keeper[]; generatedAt: string }) {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<SortKey>("priority");
  const [selected, setSelected] = useState<Keeper | null>(null);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = keepers.filter(
      (k) =>
        !q ||
        k.name.toLowerCase().includes(q) ||
        k.types.some((t) => t.includes(q)) ||
        k.tags.some((t) => t.toLowerCase().includes(q)),
    );
    return [...list].sort(COMPARATORS[sort]);
  }, [keepers, query, sort]);

  const standouts = keepers.filter((k) => k.eval.priority >= 92).length;
  const top = [...keepers].sort(COMPARATORS.priority)[0];

  return (
    <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-10">
      <header className="mb-8">
        <p className="font-mono text-xs uppercase tracking-[0.3em] text-primary">Trainer&apos;s Dossier</p>
        <h1 className="mt-1 font-display text-4xl font-bold tracking-tight sm:text-5xl">
          My Pokémon, ranked.
        </h1>
        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 font-mono text-xs text-muted-foreground">
          <span>{keepers.length} keepers</span>
          <span className="text-primary">{standouts} standouts</span>
          <span>exported {generatedAt.replace("T", " ")}</span>
          <span className="rounded bg-muted px-1.5 py-0.5">PvP scored · raids/gyms pending</span>
        </div>
      </header>

      {top && (
        <button
          onClick={() => setSelected(top)}
          className="mb-6 flex w-full items-center gap-3 rounded-xl border border-primary/30 bg-primary/5 px-5 py-3 text-left transition-colors hover:bg-primary/10"
        >
          <span className="font-mono text-[10px] uppercase tracking-wider text-primary">Top priority</span>
          <span className="font-display text-lg font-semibold">{top.name}</span>
          <span className="truncate text-sm text-muted-foreground">{top.eval.verdict.split(" · ")[0]}</span>
          <span className="ml-auto font-mono text-sm text-primary">{top.eval.priority}</span>
        </button>
      )}

      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <Input
          placeholder="Search name, type, tag…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="sm:max-w-xs"
        />
        <div className="flex items-center gap-1 rounded-lg bg-muted/50 p-1">
          {SORTS.map((s) => (
            <button
              key={s.key}
              onClick={() => setSort(s.key)}
              className={`rounded-md px-3 py-1 text-xs font-medium transition-colors ${
                sort === s.key ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((k) => (
          <KeeperCard key={k.pokemon_id} keeper={k} onSelect={() => setSelected(k)} />
        ))}
      </div>
      {shown.length === 0 && (
        <p className="py-16 text-center text-muted-foreground">No keepers match “{query}”.</p>
      )}

      <Dialog open={!!selected} onOpenChange={(o) => !o && setSelected(null)}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle className="sr-only">{selected?.name ?? "Pokémon"} detail</DialogTitle>
          </DialogHeader>
          {selected && <KeeperDetail keeper={selected} />}
        </DialogContent>
      </Dialog>
    </main>
  );
}
