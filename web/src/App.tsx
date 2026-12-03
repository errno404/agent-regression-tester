import { Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { useRoute } from "./hooks";
import { Compare } from "./pages/Compare";
import { Evaluations } from "./pages/Evaluations";
import { Failures } from "./pages/Failures";

const PAGES = [["evaluations", "Evaluations"], ["compare", "Compare"], ["failures", "Failures"]];

export function App() {
  const { page, params } = useRoute();
  const [dark, setDark] = useState(() =>
    (localStorage.getItem("art-theme") ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark");
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("art-theme", dark ? "dark" : "light");
  }, [dark]);
  const get = (k: string) => params.get(k) ?? "";
  return (
    <div className="mx-auto max-w-6xl px-4 pb-12">
      <a href="#main" className="sr-only focus:not-sr-only" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>Skip to content</a>
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b py-3">
        <div className="max-w-xl">
          <h1 className="font-semibold">Agent Regression Tester</h1>
          <p className="text-sm text-muted-foreground">Did a change to your tool-calling agent break something that worked? Run evaluations, compare versions, investigate failures.</p>
        </div>
        <nav aria-label="Main" className="flex gap-1 sm:ml-auto">
          {PAGES.map(([id, label]) => (
            <a key={id} href={`#/${id}`} aria-current={page === id ? "page" : undefined}
              className={`rounded-md px-3 py-1.5 text-sm ${page === id ? "bg-muted font-medium" : "text-muted-foreground hover:text-foreground"}`}>
              {label}
            </a>
          ))}
        </nav>
        <Button variant="ghost" size="icon" onClick={() => setDark(!dark)} aria-label={dark ? "Use light theme" : "Use dark theme"}>
          {dark ? <Sun /> : <Moon />}
        </Button>
      </header>
      <main id="main" tabIndex={-1} className="pt-4">
        {page === "compare" ? <Compare baseline={get("baseline")} candidate={get("candidate")} />
          : page === "failures" ? <Failures runId={get("run")} trialId={get("trial")} caseId={get("case")} />
          : <Evaluations selected={params.get("run")} />}
      </main>
    </div>
  );
}
