"use client";

import { useState } from "react";
import type { Dataset, Keeper } from "@/lib/types";
import { PvpView } from "@/components/pvp-view";
import { IndexTable } from "@/components/index-table";
import { WorklistView } from "@/components/worklist-view";
import { KeeperDetail } from "@/components/keeper-detail";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

function Pending({ concern }: { concern: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed py-24 text-center">
      <p className="font-display text-xl font-semibold">{concern} scoring is coming</p>
      <p className="max-w-md text-sm text-muted-foreground">
        The eval pipeline is wired for it — once the {concern.toLowerCase()} analytics (DPS/TDO, bulk)
        land, each Pokémon&apos;s {concern.toLowerCase()} grade fills in here and on the cards.
      </p>
    </div>
  );
}

export function Dashboard({ data }: { data: Dataset }) {
  const [selected, setSelected] = useState<Keeper | null>(null);
  const byId = new Map(data.keepers.map((k) => [k.pokemon_id, k]));
  const selectId = (id: number) => {
    const k = byId.get(id);
    if (k) setSelected(k);
  };

  return (
    <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-10">
      <header className="mb-7">
        <p className="font-mono text-xs uppercase tracking-[0.3em] text-primary">Trainer&apos;s Dossier</p>
        <h1 className="mt-1 font-display text-4xl font-bold tracking-tight sm:text-5xl">
          My Pokémon, ranked.
        </h1>
        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 font-mono text-xs text-muted-foreground">
          <span>{data.owned} owned</span>
          <span className="text-primary">{data.count} evaluated</span>
          <span>{data.worklist.needs_appraisal.length} need appraisal</span>
          <span>exported {data.generated_at.replace("T", " ")}</span>
        </div>
      </header>

      <Tabs defaultValue="index">
        <TabsList className="mb-6">
          <TabsTrigger value="index">Index</TabsTrigger>
          <TabsTrigger value="pvp">PvP</TabsTrigger>
          <TabsTrigger value="raids">Raids</TabsTrigger>
          <TabsTrigger value="gyms">Gyms</TabsTrigger>
          <TabsTrigger value="worklist">Worklist</TabsTrigger>
        </TabsList>

        <TabsContent value="index">
          <IndexTable roster={data.roster} onSelectId={selectId} />
        </TabsContent>
        <TabsContent value="pvp">
          <PvpView keepers={data.keepers} onSelect={setSelected} />
        </TabsContent>
        <TabsContent value="raids">
          <Pending concern="Raids" />
        </TabsContent>
        <TabsContent value="gyms">
          <Pending concern="Gyms" />
        </TabsContent>
        <TabsContent value="worklist">
          <WorklistView worklist={data.worklist} onSelectId={selectId} />
        </TabsContent>
      </Tabs>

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
