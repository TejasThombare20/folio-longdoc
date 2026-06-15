import { FileText, Plus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import type { DocumentSummary } from "@/lib/api";

function statusBadge(status: string) {
  if (status === "ingested") return <Badge variant="success">ingested</Badge>;
  if (status === "failed") return <Badge variant="destructive">failed</Badge>;
  if (status === "processing") return <Badge variant="running">processing</Badge>;
  return <Badge variant="secondary">{status}</Badge>;
}

export function DocumentsList({
  documents,
  selectedId,
  onSelect,
  onNew,
}: {
  documents: DocumentSummary[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
}) {
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle className="text-base">Documents</CardTitle>
        <Button size="sm" variant="outline" onClick={onNew}>
          <Plus className="h-4 w-4" /> New
        </Button>
      </CardHeader>
      <CardContent className="space-y-1.5">
        {documents.length === 0 && (
          <p className="py-4 text-center text-sm text-muted-foreground">No documents yet.</p>
        )}
        {documents.map((d) => (
          <button
            key={d.id}
            onClick={() => onSelect(d.id)}
            className={cn(
              "flex w-full items-center justify-between gap-2 rounded-md border px-3 py-2 text-left text-sm hover:bg-accent",
              selectedId === d.id && "border-primary bg-accent"
            )}
          >
            <span className="flex min-w-0 items-center gap-2">
              <FileText className="h-4 w-4 shrink-0" />
              <span className="truncate" title={d.filename}>
                {d.filename}
              </span>
            </span>
            {statusBadge(d.status)}
          </button>
        ))}
      </CardContent>
    </Card>
  );
}
