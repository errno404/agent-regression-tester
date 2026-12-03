import { Download, Play, Square } from "lucide-react";
import { useState } from "react";
import { Bar, BarChart, LabelList, ResponsiveContainer, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, type Agents, type DatasetInfo, type Run, type RunDetail } from "../api";
import { Field, Kind, Notice, Select, Status } from "../components/shared";
import { count, seconds } from "../format";
import { go, useApi } from "../hooks";

function NewRun({ onStarted }: { onStarted: (id: string) => void }) {
  const agents = useApi<Agents>("/agents");
  const datasets = useApi<DatasetInfo[]>("/datasets");
  const [agent, setAgent] = useState("");
  const [dataset, setDataset] = useState("");
  const [trials, setTrials] = useState(1);
  const [token, setToken] = useState(sessionStorage.getItem("art-token") ?? "");
  const [error, setError] = useState("");
    const access = agents.data?.access;
  const visitor = access === "public";
  const maxTrials = agents.data?.max_trials ?? 10;
  // A visitor can press Run straight away.
  const agentId = agent || (visitor ? "scripted-basic" : "");
  const datasetId = dataset || (visitor ? "incident-dev" : "");
  const [busy, setBusy] = useState(false);
  const chosen = datasets.data?.find((d) => d.id === datasetId);
  const described = agents.data?.agents.find((a) => a.id === agentId)?.description;

  async function start() {
    setError("");
    setBusy(true);
    try {
      const run = await api<Run>("/runs", { method: "POST",
        body: JSON.stringify({ agent: agentId, dataset: datasetId, trials }) });
      onStarted(run.run_id);
    } catch (e) { setError((e as Error).message); }
    setBusy(false);
  }

  return (
    <Card>
      <CardHeader><CardTitle><h2>{visitor ? "Try an evaluation" : "New evaluation"}</h2></CardTitle></CardHeader>
      <CardContent className="grid gap-3">
        {(agents.error || datasets.error) && <Notice tone="error">{agents.error ?? datasets.error}</Notice>}
        {access === "read_only" ? (
          <Notice>This instance is read-only. Browse the stored runs, or run it locally to evaluate an agent.</Notice>
        ) : (
          <>
            {visitor && (
              <p className="text-sm">
                Runs here use two <strong>rule-based agents, not a language model</strong>, so you can try the
                workflow for free: run <code>scripted-basic</code>, then <code>scripted-careful</code>, then compare
                them. Your runs are visible to other visitors and removed within an hour. The real LLM
                experiment is listed separately below and is read-only.
              </p>
            )}
            {agents.data && agents.data.agents.length === 0 && (
              <Notice>No agent is configured. Set ART_MODEL with OPENAI_API_KEY or ART_MODEL_BASE_URL, then restart.</Notice>
            )}
            <div className="grid gap-3 sm:grid-cols-3">
              <Select label="Agent version" value={agentId} onChange={setAgent}
                options={(agents.data?.agents ?? []).map((a) => [a.id, a.id])} />
              <Select label="Dataset" value={datasetId} onChange={setDataset}
                options={(datasets.data ?? []).map((d) => [d.id, `${d.id} (${d.cases} cases)`])} />
              <Field label="Trials per case">
                <Input type="number" name="trials" inputMode="numeric" autoComplete="off" min={1} max={maxTrials} value={trials}
                  onChange={(e) => setTrials(Number(e.target.value))} />
              </Field>
            </div>
            {access === "token" && (
              <Field label="Operator token">
                <Input type="password" autoComplete="off" value={token}
                  onChange={(e) => { setToken(e.target.value); sessionStorage.setItem("art-token", e.target.value); }} />
              </Field>
            )}
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={start} disabled={busy || !agentId || !datasetId || trials < 1 || trials > maxTrials}>
                <Play /> {busy ? "Running…" : "Run evaluation"}
              </Button>
              {chosen && (
                <span className="text-sm text-muted-foreground">
                  {chosen.cases * trials} agent executions. {visitor ? "No model is called." : "Cost is not estimated."}
                </span>
              )}
            </div>
            {described && <p className="text-sm text-muted-foreground">{described}</p>}
            {error && <Notice tone="error">{error}</Notice>}
          </>
        )}
      </CardContent>
    </Card>
  );
}

/** The newest other finished run of the same kind and dataset, older runs preferred as baseline. */
function partnerOf(run: Run, runs: Run[]) {
  const same = runs.filter((r) => r.run_id !== run.run_id && r.state === "completed" && r.kind === run.kind
    && r.manifest.dataset_id === run.manifest.dataset_id && r.manifest.trials === run.manifest.trials
    && r.manifest.agent_version !== run.manifest.agent_version);
  return same[0];
}

function Detail({ id, runs }: { id: string; runs: Run[] }) {
  const [active, setActive] = useState(true);
  const { data: run, error } = useApi<RunDetail>(`/runs/${id}`, active ? 1500 : 0);
  const running = run?.state === "running" || run?.state === "pending";
  if (run && active !== running) setActive(running);
  if (error) return <Notice tone="error">{error}</Notice>;
  if (!run) return <Notice>Loading run…</Notice>;
  const s = run.summary;
  const partner = run.state === "completed" ? partnerOf(run, runs) : undefined;
  // By version name when both are versions of one agent, so v1 or basic is the baseline.
  const [baseline, candidate] = partner && partner.manifest.agent_version < run.manifest.agent_version
    ? [partner.run_id, run.run_id] : [run.run_id, partner?.run_id ?? ""];
  const outcomes = [
    { name: "passed", value: s.passed, fill: "#15803d" },
    { name: "failed", value: s.failed, fill: "#b91c1c" },
    { name: "execution error", value: s.execution_error, fill: "#b45309" },
    ...(s.invalid ? [{ name: "invalid", value: s.invalid, fill: "#737373" }] : []),
    ...(s.cancelled ? [{ name: "cancelled", value: s.cancelled, fill: "#a3a3a3" }] : []),
  ];
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-3">
          <h2>{run.manifest.agent_version} on {run.manifest.dataset_id}</h2>
          <Status value={run.state} /> <Kind kind={run.kind} />
        </CardTitle>
        <p className="text-sm text-muted-foreground">{run.manifest.model_id} · {run.run_id}</p>
      </CardHeader>
      <CardContent className="grid gap-4">
        <div>
          <p className="text-sm" data-testid="progress">
            {run.completed_trials} of {run.total_trials} trials finished · <strong>{s.passed}/{s.trials} passed</strong>
          </p>
          <progress className="h-2 w-full" max={run.total_trials} value={run.completed_trials} aria-label="Run progress" />
        </div>
        {run.error && <Notice tone="error">{run.error}</Notice>}
        <div className="flex flex-wrap gap-2">
          {running && (
            <Button variant="outline" onClick={() => api(`/runs/${id}/cancel`, { method: "POST", body: "{}" }).catch((e: Error) => alert(e.message))}>
              <Square /> Cancel
            </Button>
          )}
          {partner && (
            <Button onClick={() => go("compare", { baseline, candidate })}>
              Compare with {partner.manifest.agent_version}
            </Button>
          )}
          <Button variant="outline" onClick={() => go("failures", { run: id })}>Investigate failures</Button>
          <Button variant="outline" asChild>
            <a href={`/api/v1/runs/${id}/export`} download><Download /> Export JSON</a>
          </Button>
        </div>
        <figure aria-label={`Outcomes: ${outcomes.map((o) => `${o.value} ${o.name}`).join(", ")} of ${s.trials} trials`}>
          <figcaption className="mb-1 text-sm font-medium">Trial outcomes (of {s.trials})</figcaption>
          <ResponsiveContainer width="100%" height={outcomes.length * 34 + 8}>
            <BarChart data={outcomes} layout="vertical" margin={{ left: 8, right: 36 }}>
              <XAxis type="number" hide domain={[0, Math.max(s.trials, 1)]} />
              <YAxis type="category" dataKey="name" width={110} tickLine={false} axisLine={false} tick={{ fill: "currentColor", fontSize: 12 }} />
              <Bar dataKey="value" isAnimationActive={false} barSize={18}>
                <LabelList dataKey="value" position="right" fill="currentColor" fontSize={12} />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </figure>
        <p className="text-sm text-muted-foreground">
          {run.kind === "scripted"
            ? `${count(s.tool_calls)} tool calls. No model is called, so latency and tokens are not meaningful.`
            : `${count(s.tool_calls)} tool calls · median latency ${seconds(s.latency_median_ms)} · p95 ${seconds(s.latency_p95_ms)} · tokens in ${count(s.prompt_tokens)}, out ${count(s.completion_tokens)}`}
        </p>
        <Table>
          <TableHeader><TableRow><TableHead>Case</TableHead><TableHead>Trial</TableHead><TableHead>Result</TableHead><TableHead>Why</TableHead></TableRow></TableHeader>
          <TableBody>
            {run.trials.map((t) => (
              <TableRow key={t.trial_id}>
                <TableCell>
                  <button className="underline underline-offset-4" onClick={() => go("failures", { run: id, trial: t.trial_id })}>{t.case_id}</button>
                </TableCell>
                <TableCell>{t.trial_index + 1}</TableCell>
                <TableCell><Status value={t.status} /></TableCell>
                <TableCell className="max-w-md whitespace-normal text-muted-foreground">{t.reasons[0]}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function RunTable({ title, note, runs, selected }: { title: string; note?: string; runs: Run[]; selected: string | null }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle><h2>{title}</h2></CardTitle>
        {note && <p className="text-sm text-muted-foreground">{note}</p>}
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader><TableRow><TableHead>Run</TableHead><TableHead>Dataset</TableHead><TableHead>Passed</TableHead><TableHead>State</TableHead><TableHead>Source</TableHead></TableRow></TableHeader>
          <TableBody>
            {runs.map((r) => (
              <TableRow key={r.run_id} data-state={r.run_id === selected ? "selected" : undefined}>
                <TableCell>
                  <button className="underline underline-offset-4" onClick={() => go("evaluations", { run: r.run_id })}>
                    {r.manifest.agent_version} · {r.run_id.slice(4, 10)}
                  </button>
                </TableCell>
                <TableCell>{r.manifest.dataset_id}</TableCell>
                <TableCell>{r.summary.passed}/{r.summary.trials}</TableCell>
                <TableCell><Status value={r.state} /></TableCell>
                <TableCell><Kind kind={r.kind} /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

export function Evaluations({ selected }: { selected: string | null }) {
  const runs = useApi<Run[]>("/runs", 3000);
  const recorded = runs.data?.filter((r) => r.kind === "live_model") ?? [];
  const scripted = runs.data?.filter((r) => r.kind === "scripted") ?? [];
  const publicRuns = scripted.some((r) => r.temporary);
  return (
    <div className="grid gap-4">
      <NewRun onStarted={(id) => { runs.reload(); go("evaluations", { run: id }); }} />
      {selected && <Detail key={selected} id={selected} runs={runs.data ?? []} />}
      {runs.error && <Notice tone="error">{runs.error}</Notice>}
      {runs.loading && <Notice>Loading runs…</Notice>}
      {runs.data?.length === 0 && <Notice>No runs yet. Choose an agent and a dataset above.</Notice>}
      {scripted.length > 0 && (
        <RunTable title="Rule-based runs" runs={scripted} selected={selected}
          note={publicRuns ? "No language model. Temporary: removed within an hour." : "No language model."} />
      )}
      {recorded.length > 0 && (
        <RunTable title="Real LLM runs" runs={recorded} selected={selected}
          note="Recorded executions of an actual language model." />
      )}
    </div>
  );
}
