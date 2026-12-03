import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { Run, RunDetail, TrialView } from "../api";
import { Kind, Notice, runLabel, Select, Status } from "../components/shared";
import { go, useApi } from "../hooks";

const Json = ({ value }: { value: unknown }) => (
  <pre tabIndex={0} className="max-h-72 overflow-auto rounded-md bg-muted p-3 text-xs whitespace-pre-wrap break-words">
    {typeof value === "string" ? value : JSON.stringify(value, null, 2)}
  </pre>
);

function Fields({ value }: { value: Record<string, unknown> }) {
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1 text-sm">
      {Object.entries(value).map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-muted-foreground">{k.replaceAll("_", " ")}</dt>
          <dd className="break-words">{v === null ? "none" : typeof v === "object" ? JSON.stringify(v) : String(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader><CardTitle><h3>{title}</h3></CardTitle></CardHeader>
      <CardContent className="grid gap-3">{children}</CardContent>
    </Card>
  );
}

function Trial({ run, id }: { run: string; id: string }) {
  const { data, error } = useApi<TrialView>(`/runs/${run}/trials/${id}`);
  if (error) return <Notice tone="error">{error}</Notice>;
  if (!data) return <Notice>Loading evidence…</Notice>;
  const { trial } = data;
  const calls = trial.result.tool_calls;
  const failed = trial.checks.filter((c) => c.status !== "passed");
  return (
    <div className="grid min-w-0 gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">{trial.case_id}, trial {trial.trial_index + 1}</h2>
        <Status value={trial.status} />
      </div>
      {trial.result.error && <Notice tone="error">Execution problem (observed): {trial.result.error}</Notice>}
      {failed.length > 0 && (
        <Section title="Why it did not pass">
          <ul className="list-disc pl-5 text-sm">{failed.map((c, i) => <li key={i}><strong>{c.type.replaceAll("_", " ")}</strong>: {c.reason}</li>)}</ul>
        </Section>
      )}
      <Section title="Task">
        <p className="text-sm">{data.case?.instruction ?? "This dataset is not installed here."}</p>
      </Section>
      <div className="grid gap-4 xl:grid-cols-2">
        <Section title="Expected">{data.case ? <Fields value={data.case.expected} /> : <p className="text-sm">Unknown.</p>}</Section>
        <Section title="Agent's answer">
          {trial.result.final_output ? <Fields value={trial.result.final_output} /> : (
            <>
              <p className="text-sm">No valid structured report.</p>
              {trial.result.metadata.final_text && <Json value={trial.result.metadata.final_text} />}
            </>
          )}
        </Section>
      </div>
      <Section title="Checks">
        {trial.checks.length === 0 && <p className="text-sm">No checks ran.</p>}
        <ul className="grid gap-3">
          {trial.checks.map((c, i) => (
            <li key={i} className="border-b pb-3 text-sm last:border-0 last:pb-0">
              <div className="flex flex-wrap items-center gap-2"><Status value={c.status} /><strong>{c.type.replaceAll("_", " ")}</strong></div>
              <p>{c.reason}</p>
              {c.status !== "passed" && c.expected && <p className="break-words text-muted-foreground">Expected: {c.expected}<br />Observed: {c.observed}</p>}
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Tool calls (observed)">
        {calls === null && <Notice>The tool trace is missing for this trial.</Notice>}
        {calls?.length === 0 && <p className="text-sm">The agent made no tool calls.</p>}
        <ol className="grid gap-2">
          {calls?.map((call) => (
            <li key={call.index} className="rounded-md border">
              <details>
                <summary className="flex cursor-pointer flex-wrap items-center gap-2 p-2 text-sm">
                  <span className="text-muted-foreground">{call.index + 1}.</span>
                  <code>{call.name}</code>
                  <span className={call.status === "executed" ? "text-muted-foreground" : "text-red-700 dark:text-red-400"}>{call.status}</span>
                  {call.error && <span className="text-red-700 dark:text-red-400">{call.error}</span>}
                </summary>
                <div className="grid gap-2 border-t p-2">
                  <p className="text-xs text-muted-foreground">Arguments</p>
                  <Json value={call.arguments ?? call.raw_arguments} />
                  <p className="text-xs text-muted-foreground">{call.error ? "Error" : "Result"}</p>
                  <Json value={call.error ?? call.result} />
                </div>
              </details>
            </li>
          ))}
        </ol>
      </Section>
    </div>
  );
}

export function Failures({ runId, trialId, caseId }: { runId: string; trialId: string; caseId: string }) {
  const runs = useApi<Run[]>("/runs");
  const run = useApi<RunDetail>(runId ? `/runs/${runId}` : null);
  const unsuccessful = run.data?.trials.filter((t) => t.status !== "passed") ?? [];
  const wanted = trialId
    || (caseId && (unsuccessful.find((t) => t.case_id === caseId) ?? run.data?.trials.find((t) => t.case_id === caseId))?.trial_id)
    || unsuccessful[0]?.trial_id || "";
  const extra = run.data?.trials.find((t) => t.trial_id === wanted && t.status === "passed");
  const list = extra ? [extra, ...unsuccessful] : unsuccessful;
  return (
    <div className="grid gap-4">
      <Select label="Run" value={runId} onChange={(v) => go("failures", { run: v })}
        options={(runs.data ?? []).map((r) => [r.run_id, runLabel(r)])} />
      {run.data && <div><Kind kind={run.data.kind} /></div>}
      {!runId && <Notice>Choose a run to see its unsuccessful cases.</Notice>}
      {(runs.error || run.error) && <Notice tone="error">{runs.error ?? run.error}</Notice>}
      {run.data && list.length === 0 && <Notice>Every finished trial in this run passed.</Notice>}
      {run.data && list.length > 0 && (
        <div className="grid items-start gap-4 md:grid-cols-[16rem_minmax(0,1fr)]">
          <nav aria-label="Unsuccessful cases" className="max-h-[70vh] overflow-auto rounded-md border">
            <ul>
              {list.map((t) => (
                <li key={t.trial_id}>
                  <button aria-current={t.trial_id === wanted ? "true" : undefined}
                    onClick={() => go("failures", { run: runId, trial: t.trial_id })}
                    className={`w-full border-b p-2 text-left text-sm ${t.trial_id === wanted ? "bg-muted" : "hover:bg-muted/50"}`}>
                    <span className="block break-words font-medium">{t.case_id}</span>
                    <span className="flex items-center gap-2"><Status value={t.status} /><span className="text-muted-foreground">trial {t.trial_index + 1}</span></span>
                  </button>
                </li>
              ))}
            </ul>
          </nav>
          {wanted && <Trial key={wanted} run={runId} id={wanted} />}
        </div>
      )}
    </div>
  );
}
