import { promises as fs } from "node:fs";
import path from "node:path";
import type { Dataset } from "@/lib/types";
import { Dashboard } from "@/components/dashboard";

async function loadDataset(): Promise<Dataset | null> {
  try {
    const file = path.join(process.cwd(), "public", "data", "keepers.json");
    return JSON.parse(await fs.readFile(file, "utf8")) as Dataset;
  } catch {
    return null;
  }
}

export default async function Home() {
  const data = await loadDataset();

  if (!data || data.keepers.length === 0) {
    return (
      <main className="mx-auto flex max-w-2xl flex-1 flex-col items-center justify-center gap-3 px-6 text-center">
        <h1 className="font-display text-3xl font-semibold">No collection data yet</h1>
        <p className="text-muted-foreground">
          Run{" "}
          <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-sm">uv run pokedex export</code>{" "}
          to generate <code className="font-mono text-sm">web/public/data/keepers.json</code>, then reload.
        </p>
      </main>
    );
  }

  return <Dashboard keepers={data.keepers} generatedAt={data.generated_at} />;
}
