import { CircleAlert, CircleCheck, CircleSlash, CircleX, HelpCircle, Loader } from "lucide-react";
import type { ReactNode } from "react";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import type { Run } from "../api";

const STATUS = {
  passed: [CircleCheck, "text-green-700 dark:text-green-400"],
  completed: [CircleCheck, "text-green-700 dark:text-green-400"],
  failed: [CircleX, "text-red-700 dark:text-red-400"],
  execution_error: [CircleAlert, "text-amber-700 dark:text-amber-400"],
  invalid: [HelpCircle, "text-amber-700 dark:text-amber-400"],
  cancelled: [CircleSlash, "text-muted-foreground"],
  interrupted: [CircleSlash, "text-amber-700 dark:text-amber-400"],
  running: [Loader, "text-muted-foreground"],
  pending: [Loader, "text-muted-foreground"],
} as const;

/** Status is always an icon plus a word, never colour alone. */
export function Status({ value }: { value: string }) {
  const [Icon, tone] = STATUS[value as keyof typeof STATUS] ?? STATUS.invalid;
  return (
    <span className={`inline-flex items-center gap-1.5 text-sm ${tone}`}>
      <Icon className="size-4" aria-hidden />
      {value.replaceAll("_", " ")}
    </span>
  );
}

export function Kind({ kind }: { kind: Run["kind"] }) {
  return (
    <span className="rounded border px-1.5 py-0.5 text-xs text-muted-foreground">
      {kind === "live_model" ? "real LLM, recorded" : "rule-based, not an LLM"}
    </span>
  );
}

export const runLabel = (r: Run) =>
  `${r.kind === "scripted" ? "rule-based" : "real LLM"} · ${r.manifest.agent_version} · ${r.manifest.dataset_id} · ${r.summary.passed}/${r.summary.trials} passed · ${r.run_id.slice(4, 10)}`;

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="grid gap-1 text-sm">
      <span className="text-muted-foreground">{label}</span>
      {children}
    </label>
  );
}

export function Select({ label, value, onChange, options }: {
  label: string; value: string; onChange: (v: string) => void; options: [string, string][];
}) {
  return (
    <Field label={label}>
      <NativeSelect value={value} onChange={(e) => onChange(e.target.value)} className="w-full">
        <NativeSelectOption value="">Choose…</NativeSelectOption>
        {options.map(([v, text]) => (
          <NativeSelectOption key={v} value={v}>{text}</NativeSelectOption>
        ))}
      </NativeSelect>
    </Field>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "error"; children: ReactNode }) {
  return (
    <div role={tone === "error" ? "alert" : "status"}
      className={`rounded-md border p-3 text-sm ${tone === "error" ? "border-red-600/50 text-red-700 dark:text-red-400" : "text-muted-foreground"}`}>
      {children}
    </div>
  );
}
