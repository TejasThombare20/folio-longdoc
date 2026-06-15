import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { DocStatus, StepStatus } from "@/lib/api";

function stepBadge(status: string) {
  switch (status) {
    case "done":
      return <Badge variant="success">done</Badge>;
    case "running":
      return <Badge variant="running">running</Badge>;
    case "failed":
      return <Badge variant="destructive">failed</Badge>;
    default:
      return <Badge variant="secondary">pending</Badge>;
  }
}

function docBadge(status: string) {
  if (status === "ingested") return <Badge variant="success">ingested</Badge>;
  if (status === "failed") return <Badge variant="destructive">failed</Badge>;
  if (status === "processing") return <Badge variant="running">processing</Badge>;
  return <Badge variant="secondary">{status}</Badge>;
}

function metricLine(s: StepStatus): string {
  if (!s.metrics) return "";
  const m = s.metrics as Record<string, unknown>;
  const keys = ["pages", "total", "sections", "cards", "candidates", "entries", "nodes", "confirmed"];
  return keys
    .filter((k) => k in m)
    .map((k) => `${k}=${typeof m[k] === "object" ? JSON.stringify(m[k]) : m[k]}`)
    .join("  ");
}

export function StatusPanel({ status }: { status: DocStatus }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center justify-between">
          <span>Ingestion progress</span>
          {docBadge(status.status)}
        </CardTitle>
        <CardDescription>
          {status.filename}
          {status.page_count ? ` · ${status.page_count} pages` : ""} · {status.document_id}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-1.5">
        {status.steps.map((s) => (
          <div key={s.step_name} className="flex items-center justify-between rounded-md border px-3 py-2 text-sm">
            <div className="flex items-center gap-3">
              <span className="font-mono">{s.step_name}</span>
              {s.attempt > 1 && <span className="text-xs text-muted-foreground">attempt {s.attempt}</span>}
            </div>
            <div className="flex items-center gap-3">
              <span className="hidden font-mono text-xs text-muted-foreground sm:block">{metricLine(s)}</span>
              {stepBadge(s.status)}
            </div>
          </div>
        ))}
        {status.error && <p className="pt-2 text-sm text-destructive">Error: {status.error}</p>}
      </CardContent>
    </Card>
  );
}
