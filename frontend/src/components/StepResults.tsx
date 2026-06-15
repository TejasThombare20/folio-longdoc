import { useState } from "react";
import { ChevronRight, Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getStepOutput, type StepOutput, type StepStatus } from "@/lib/api";

function badge(status: string) {
  if (status === "done") return <Badge variant="success">done</Badge>;
  if (status === "running") return <Badge variant="running">running</Badge>;
  if (status === "failed") return <Badge variant="destructive">failed</Badge>;
  return <Badge variant="secondary">pending</Badge>;
}

function Json({ value }: { value: unknown }) {
  return (
    <pre className="mt-2 max-h-72 overflow-auto rounded bg-muted p-2 text-xs">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

/** Friendly per-step rendering; falls back to raw JSON for anything unmapped. */
function renderOutput(step: string, out: Record<string, unknown> | null) {
  if (!out) return <p className="text-sm text-muted-foreground">No output.</p>;
  const o = out as any;

  if (step === "markdown" && typeof o.markdown === "string") {
    return (
      <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded bg-muted p-2 text-xs">
        {o.markdown.slice(0, 4000)}
        {o.markdown.length > 4000 ? "\n…(truncated)" : ""}
      </pre>
    );
  }

  if (step === "segment" && Array.isArray(o.sections)) {
    return (
      <ul className="space-y-1 text-sm">
        {o.sections.map((s: any) => (
          <li key={s.section_id} className="rounded border px-2 py-1">
            <span className="font-mono text-xs text-muted-foreground">{s.section_id}</span>{" "}
            <span className="font-medium">{s.heading}</span>
            <span className="text-xs text-muted-foreground">
              {" "}· {s.token_count} tok{s.pages ? ` · p${s.pages}` : ""}
            </span>
          </li>
        ))}
      </ul>
    );
  }

  if (step === "extract" && Array.isArray(o.sections)) {
    return (
      <div className="space-y-2 text-sm">
        {o.sections.map((s: any) => (
          <div key={s.section_id} className="rounded border p-2">
            <p className="font-medium">{s.heading}</p>
            <p className="text-xs text-muted-foreground">{s.summary}</p>
            <p className="mt-1 text-xs">
              {s.claims?.length ?? 0} claims · {s.relations?.length ?? 0} relations
            </p>
          </div>
        ))}
      </div>
    );
  }

  if (step === "entity_graph") {
    const entities = (o.entities?.entities ?? {}) as Record<string, any>;
    const preds = (o.predicates?.predicates ?? {}) as Record<string, any>;
    return (
      <div className="space-y-2 text-sm">
        <p>{Object.keys(entities).length} entities · {Object.keys(preds).length} predicates · {o.cards?.length ?? 0} cards</p>
        <div className="flex flex-wrap gap-1">
          {Object.values(entities).slice(0, 30).map((e: any) => (
            <Badge key={e.id} variant="secondary">{e.enum}</Badge>
          ))}
        </div>
      </div>
    );
  }

  if (step === "contradiction" && o.report) {
    const r = o.report;
    return (
      <div className="space-y-2 text-sm">
        <p className="font-medium">
          {r.summary.confirmed} confirmed · {r.summary.benign} benign
        </p>
        {(r.confirmed ?? []).map((j: any) => (
          <div key={j.candidate_id} className="rounded border border-destructive/40 p-2">
            <Badge variant="destructive">{j.verdict}</Badge> {j.summary}
            <p className="mt-1 text-xs text-muted-foreground">{j.reasoning}</p>
          </div>
        ))}
        {(r.confirmed ?? []).length === 0 && <p className="text-muted-foreground">No confirmed contradictions.</p>}
      </div>
    );
  }

  if (step === "digest") {
    const root = o.root_id ? o.nodes?.[o.root_id] : null;
    return <p className="text-sm">{root?.summary ?? "(no digest)"}</p>;
  }

  if (step === "document_map" && Array.isArray(o.entries)) {
    return (
      <ul className="space-y-1 text-sm">
        {o.entries.map((e: any) => (
          <li key={e.section_id} className="rounded border px-2 py-1">
            <span className="font-medium">{e.heading}</span>
            <span className="text-xs text-muted-foreground"> · {e.entities?.length ?? 0} entities · {e.predicates?.length ?? 0} predicates</span>
          </li>
        ))}
      </ul>
    );
  }

  return <Json value={out} />;
}

function StepRow({ documentId, step }: { documentId: string; step: StepStatus }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<StepOutput | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const expandable = step.status === "done" || step.status === "failed";

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next && !data && step.status === "done") {
      setLoading(true);
      setError(null);
      try {
        setData(await getStepOutput(documentId, step.step_name));
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        setLoading(false);
      }
    }
  }

  return (
    <div className="rounded-md border">
      <button
        onClick={toggle}
        disabled={!expandable}
        className="flex w-full items-center justify-between px-3 py-2 text-sm disabled:opacity-60"
      >
        <span className="flex items-center gap-2">
          <ChevronRight className={`h-4 w-4 transition-transform ${open ? "rotate-90" : ""}`} />
          <span className="font-mono">{step.step_name}</span>
        </span>
        {badge(step.status)}
      </button>
      {open && (
        <div className="border-t px-3 py-2">
          {step.status === "failed" && <p className="text-sm text-destructive">{step.error}</p>}
          {loading && <Loader2 className="h-4 w-4 animate-spin" />}
          {error && <p className="text-sm text-destructive">{error}</p>}
          {data && renderOutput(step.step_name, data.output)}
        </div>
      )}
    </div>
  );
}

export function StepResults({ documentId, steps }: { documentId: string; steps: StepStatus[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Step results</CardTitle>
      </CardHeader>
      <CardContent className="space-y-1.5">
        {steps.map((s) => (
          <StepRow key={s.step_name} documentId={documentId} step={s} />
        ))}
      </CardContent>
    </Card>
  );
}
