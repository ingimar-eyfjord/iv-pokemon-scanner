"use client";

import { useMemo, useState } from "react";
import type { RosterEntry } from "@/lib/types";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { TypeBadge, SpecialBadges } from "@/components/keeper-card";

type Filter = "all" | "captured" | "needs";
type SortKey = "cp" | "name";

const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "captured", label: "Evaluated" },
  { key: "needs", label: "Needs appraisal" },
];

export function IndexTable({
  roster,
  onSelectId,
}: {
  roster: RosterEntry[];
  onSelectId: (id: number) => void;
}) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [sort, setSort] = useState<SortKey>("cp");

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    let r = roster.filter(
      (e) => !q || e.name.toLowerCase().includes(q) || e.types.some((t) => t.includes(q)),
    );
    if (filter === "captured") r = r.filter((e) => e.captured);
    if (filter === "needs") r = r.filter((e) => !e.captured);
    return [...r].sort(sort === "cp" ? (a, b) => b.cp - a.cp : (a, b) => a.name.localeCompare(b.name));
  }, [roster, query, filter, sort]);

  const capturedCount = roster.filter((e) => e.captured).length;

  return (
    <div>
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3">
          <Input
            placeholder="Search name or type…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="sm:max-w-xs"
          />
          <span className="whitespace-nowrap font-mono text-xs text-muted-foreground">
            {capturedCount}/{roster.length} evaluated
          </span>
        </div>
        <div className="flex items-center gap-1 rounded-lg bg-muted/50 p-1">
          {FILTERS.map((f) => (
            <button
              key={f.key}
              onClick={() => setFilter(f.key)}
              className={`rounded-md px-3 py-1 text-xs font-medium transition-colors ${
                filter === f.key
                  ? "bg-background text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
      </div>

      <div className="overflow-hidden rounded-xl border">
        <Table>
          <TableHeader>
            <TableRow className="bg-muted/40 hover:bg-muted/40">
              <TableHead className="w-12 text-right">#</TableHead>
              <TableHead className="cursor-pointer" onClick={() => setSort("name")}>
                Pokémon {sort === "name" && "↓"}
              </TableHead>
              <TableHead>Types</TableHead>
              <TableHead>Special</TableHead>
              <TableHead>Tags</TableHead>
              <TableHead className="cursor-pointer text-right" onClick={() => setSort("cp")}>
                CP {sort === "cp" && "↓"}
              </TableHead>
              <TableHead className="text-right">Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((e, i) => (
              <TableRow
                key={`${e.species_id}-${e.cp}-${i}`}
                onClick={() => e.captured && e.pokemon_id != null && onSelectId(e.pokemon_id)}
                className={e.captured ? "cursor-pointer" : ""}
              >
                <TableCell className="text-right font-mono text-xs text-muted-foreground">{i + 1}</TableCell>
                <TableCell className="font-medium">
                  <span className="flex items-center gap-1.5">
                    {e.name}
                    {e.favorite && <span className="text-amber-300" title="favorite">★</span>}
                  </span>
                </TableCell>
                <TableCell>
                  <span className="flex gap-1">
                    {e.types.map((t) => (
                      <TypeBadge key={t} type={t} />
                    ))}
                  </span>
                </TableCell>
                <TableCell>
                  <SpecialBadges entry={e} />
                </TableCell>
                <TableCell>
                  {e.tags && e.tags.length > 0 ? (
                    <span className="flex flex-wrap gap-1">
                      {e.tags.map((t) => (
                        <span key={t} className="rounded-full bg-muted px-1.5 py-0.5 text-[10px]">
                          {t}
                        </span>
                      ))}
                    </span>
                  ) : (
                    <span className="text-muted-foreground/40">—</span>
                  )}
                </TableCell>
                <TableCell className="text-right font-mono tabular-nums">{e.cp}</TableCell>
                <TableCell className="text-right">
                  {e.captured ? (
                    <span className="font-medium text-primary">✓ Evaluated</span>
                  ) : (
                    <span className="text-xs text-muted-foreground">needs appraisal</span>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      {rows.length === 0 && <p className="py-12 text-center text-muted-foreground">No matches.</p>}
    </div>
  );
}
