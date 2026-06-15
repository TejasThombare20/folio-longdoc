import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { DocStatus, StepStatus } from "@/lib/api";

const STEP_LABELS: Record<string, string> = {
  ocr: "OCR",
  cleanup: "Cleanup",
  markdown: "Markdown (Marker)",
  segment: "Segment",
  extract: "Extract",
  entity_graph: "Entity graph",
  contradiction: "Contradiction",
  digest: "Digest",
  document_map: "Document map",
};

/** A running step's row reads 'pending' in the DB until it commits, so the live
 * "what's running now" signal is the document's current_step. */
function effectiveStatus(step: StepStatus, status: DocStatus): string {
  if (step.status === "done" || step.status === "failed") return step.status;
  if (status.status === "processing" && status.current_step === step.step_name) return "running";
  return step.status; // pending
}

function badge(status: string) {
  if (status === "done") return <Badge variant="success">done</Badge>;
  if (status === "running") return <Badge variant="running">in progress</Badge>;
  if (status === "failed") return <Badge variant="destructive">failed</Badge>;
  return <Badge variant="secondary">pending</Badge>;
}

const num = (v: unknown): number | undefined => (typeof v === "number" ? v : undefined);

/** Per-step progress / result detail, using whatever metrics are available. */
function detail(step: StepStatus, eff: string, ocrTotal?: number): string {
  const m = (step.metrics ?? {}) as Record<string, unknown>;
  const running = eff === "running";

  switch (step.step_name) {
    case "ocr":
      return eff === "done" ? `${num(m.total) ?? "?"} pages (${num(m.ocr_pages) ?? 0} OCR'd)` : "reading pages…";
    case "cleanup":
      return eff === "done" ? `${num(m.batches) ?? "?"} batches · ${num(m.changes) ?? 0} fixes` : "cleaning OCR noise…";
    case "markdown":
      return eff === "done"
        ? `${ocrTotal ?? "?"} pages → ${num(m.chars)?.toLocaleString() ?? "?"} chars`
        : `converting ${ocrTotal ?? ""} pages with Marker (slow)…`;
    case "segment":
      return eff === "done" ? `${num(m.sections) ?? "?"} chunks` : "splitting into chunks…";
    case "extract": {
      const done = Array.isArray(m.done) ? (m.done as unknown[]).length : undefined;
      const total = num(m.total);
      if (done !== undefined && total !== undefined) return `${done}/${total} chunks extracted`;
      return running ? "extracting claims per chunk…" : "—";
    }
    case "entity_graph": {
      const done = num(m.cards_done);
      const total = num(m.cards_total);
      if (done !== undefined && total !== undefined) return `${done}/${total} cards resolved`;
      if (eff === "done") return `${num(m.entities) ?? "?"} entities · ${num(m.predicates) ?? "?"} predicates`;
      return "resolving entities + predicates…";
    }
    case "contradiction":
      return eff === "done"
        ? `${num(m.candidates) ?? 0} candidates · ${num(m.confirmed) ?? 0} confirmed`
        : "checking for contradictions…";
    case "digest":
      return eff === "done" ? `${num(m.nodes) ?? "?"} summary nodes` : "building summary tree…";
    case "document_map":
      return eff === "done" ? `${num(m.entries) ?? "?"} sections indexed` : "indexing sections…";
    default:
      return "";
  }
}

export function StatusPanel({ status }: { status: DocStatus }) {
  const ocrTotal = num((status.steps.find((s) => s.step_name === "ocr")?.metrics as any)?.total);
  const doneCount = status.steps.filter((s) => s.status === "done").length;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center justify-between">
          <span>Ingestion progress</span>
          <span className="text-sm font-normal text-muted-foreground">
            {doneCount}/{status.steps.length} steps
          </span>
        </CardTitle>
        <CardDescription>
          {status.filename}
          {status.page_count ? ` · ${status.page_count} pages` : ""} ·{" "}
          {status.status === "processing" && status.current_step
            ? `currently: ${STEP_LABELS[status.current_step] ?? status.current_step}`
            : status.status}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-1.5">
        {status.steps.map((s) => {
          const eff = effectiveStatus(s, status);
          return (
            <div key={s.step_name} className="flex items-center justify-between rounded-md border px-3 py-2 text-sm">
              <div className="min-w-0">
                <span className="font-medium">{STEP_LABELS[s.step_name] ?? s.step_name}</span>
                <span className="ml-2 text-xs text-muted-foreground">{detail(s, eff, ocrTotal)}</span>
              </div>
              {badge(eff)}
            </div>
          );
        })}
        {status.error && <p className="pt-2 text-sm text-destructive">Error: {status.error}</p>}
      </CardContent>
    </Card>
  );
}
