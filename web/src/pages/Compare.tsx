import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Comparison, Run } from "../api";
import { Kind, Notice, runLabel, Select } from "../components/shared";
import { count, percent, points, seconds, VERDICTS } from "../format";
import { go, useApi } from "../hooks";

/** The difference, its interval and the regression margin on one axis. */
function Interval({ c }: { c: Comparison }) {
  const d = c.difference!, low = c.ci_low!, high = c.ci_high!;
  const reach = Math.max(Math.abs(low), Math.abs(high), c.margin) * 1.25;
  const x = (v: number) => 20 + ((v + reach) / (2 * reach)) * 560;
  return (
    <svg viewBox="0 0 600 92" className="w-full" role="img"
      aria-label={`Difference ${points(d)}, 95% interval ${points(low)} to ${points(high)}, regression margin ${points(-c.margin)}`}>
      <line x1={20} x2={580} y1={50} y2={50} stroke="currentColor" opacity={0.25} />
      <line x1={x(0)} x2={x(0)} y1={20} y2={64} stroke="currentColor" />
      <text x={x(0)} y={80} textAnchor="middle" fontSize={11} fill="currentColor">no change</text>
      <line x1={x(-c.margin)} x2={x(-c.margin)} y1={20} y2={64} stroke="#b91c1c" strokeDasharray="4 3" />
      <text x={x(-c.margin)} y={14} textAnchor="middle" fontSize={11} fill="currentColor">margin {points(-c.margin)}</text>
      <line x1={x(low)} x2={x(high)} y1={42} y2={42} stroke="currentColor" strokeWidth={4} />
      <circle cx={x(d)} cy={42} r={6} fill="currentColor" />
    </svg>
  );
}

function Result({ c, baseline, candidate }: { c: Comparison; baseline: string; candidate: string }) {
  const [title, meaning] = VERDICTS[c.verdict];
  const order: Record<string, number> = { regressed: 0, improved: 1, unchanged: 2 };
  const cases = [...c.cases].sort((a, b) => order[a.change] - order[b.change]);
  const tally = (k: string) => c.cases.filter((x) => x.change === k).length;
  const metrics: [string, string, string][] = [
    ["Pass rate", `${percent(c.baseline.success_rate)} (${c.baseline.passed}/${c.baseline.trials})`, `${percent(c.candidate.success_rate)} (${c.candidate.passed}/${c.candidate.trials})`],
    ["Execution errors", String(c.baseline.execution_error), String(c.candidate.execution_error)],
    ["Tool calls", count(c.baseline.tool_calls), count(c.candidate.tool_calls)],
    ["Median latency", seconds(c.baseline.latency_median_ms), seconds(c.candidate.latency_median_ms)],
    ["p95 latency", seconds(c.baseline.latency_p95_ms), seconds(c.candidate.latency_p95_ms)],
    ["Prompt tokens", count(c.baseline.prompt_tokens), count(c.candidate.prompt_tokens)],
    ["Completion tokens", count(c.baseline.completion_tokens), count(c.candidate.completion_tokens)],
  ];
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader>
          <CardTitle><h2 data-testid="verdict">{title}</h2></CardTitle>
          <p className="text-sm text-muted-foreground">{meaning}</p>
        </CardHeader>
        <CardContent className="grid gap-3">
          {c.difference !== null && (
            <>
              <p className="text-2xl font-semibold">{points(c.difference)}
                <span className="ml-2 text-sm font-normal text-muted-foreground">95% interval {points(c.ci_low!)} to {points(c.ci_high!)}</span>
              </p>
              <Interval c={c} />
            </>
          )}
          {c.reasons.map((r) => <p key={r} className="text-sm">{r}</p>)}
          {c.limitations.map((r) => <Notice key={r}>{r}</Notice>)}
          <Table>
            <TableHeader><TableRow><TableHead>Metric</TableHead><TableHead>Baseline</TableHead><TableHead>Candidate</TableHead></TableRow></TableHeader>
            <TableBody>
              {metrics.map(([name, a, b]) => (
                <TableRow key={name}><TableCell>{name}</TableCell><TableCell>{a}</TableCell><TableCell>{b}</TableCell></TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
      {c.cases.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle><h2>Case by case</h2></CardTitle>
            <p className="text-sm text-muted-foreground">{tally("regressed")} regressed · {tally("improved")} improved · {tally("unchanged")} unchanged</p>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader><TableRow><TableHead>Case</TableHead><TableHead>Change</TableHead><TableHead>Baseline</TableHead><TableHead>Candidate</TableHead></TableRow></TableHeader>
              <TableBody>
                {cases.map((x) => (
                  <TableRow key={x.case_id}>
                    <TableCell>{x.case_id}</TableCell>
                    <TableCell className={x.change === "regressed" ? "font-medium text-red-700 dark:text-red-400" : x.change === "improved" ? "font-medium text-green-700 dark:text-green-400" : "text-muted-foreground"}>
                      {x.change}
                    </TableCell>
                    {([[baseline, x.baseline_rate], [candidate, x.candidate_rate]] as const).map(([run, rate], i) => (
                      <TableCell key={i}>
                        <button className="underline underline-offset-4" aria-label={`Open ${x.case_id} in ${i ? "candidate" : "baseline"}`}
                          onClick={() => go("failures", { run, case: x.case_id })}>{percent(rate)}</button>
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export function Compare({ baseline, candidate }: { baseline: string; candidate: string }) {
  const runs = useApi<Run[]>("/runs");
  const ready = baseline && candidate;
  const result = useApi<Comparison>(ready ? `/compare?${new URLSearchParams({ baseline, candidate })}` : null);
  const options: [string, string][] = (runs.data ?? []).map((r) => [r.run_id, runLabel(r)]);
  const chosen = runs.data?.find((r) => r.run_id === candidate);
  return (
    <div className="grid gap-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <Select label="Baseline run" value={baseline} options={options} onChange={(v) => go("compare", { baseline: v, candidate })} />
        <Select label="Candidate run" value={candidate} options={options} onChange={(v) => go("compare", { baseline, candidate: v })} />
      </div>
      {chosen && <div><Kind kind={chosen.kind} /></div>}
      {runs.data && runs.data.length < 2 && <Notice>Comparing needs two runs of the same dataset.</Notice>}
      {!ready && <Notice>Choose a baseline and a candidate.</Notice>}
      {(runs.error || result.error) && <Notice tone="error">{runs.error ?? result.error}</Notice>}
      {result.loading && <Notice>Comparing…</Notice>}
      {result.data && <Result c={result.data} baseline={baseline} candidate={candidate} />}
    </div>
  );
}
