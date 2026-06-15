import { useCallback, useEffect, useState } from "react";
import { FileText } from "lucide-react";
import { UploadPanel } from "@/components/UploadPanel";
import { StatusPanel } from "@/components/StatusPanel";
import { StepResults } from "@/components/StepResults";
import { QueryPanel } from "@/components/QueryPanel";
import { DocumentsList } from "@/components/DocumentsList";
import { getStatus, listDocuments, type DocStatus, type DocumentSummary } from "@/lib/api";

export default function App() {
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [status, setStatus] = useState<DocStatus | null>(null);

  const refreshList = useCallback(async () => {
    try {
      setDocuments(await listDocuments());
    } catch {
      /* ignore transient errors */
    }
  }, []);

  // Refresh the documents list on mount and every 3s (statuses update live).
  useEffect(() => {
    refreshList();
    const id = setInterval(refreshList, 3000);
    return () => clearInterval(id);
  }, [refreshList]);

  // Poll the selected document's detailed status while it's not terminal.
  useEffect(() => {
    if (!selectedId) {
      setStatus(null);
      return;
    }
    let active = true;
    const tick = async () => {
      try {
        const s = await getStatus(selectedId);
        if (active) setStatus(s);
      } catch {
        /* keep last status */
      }
    };
    tick();
    const id = setInterval(() => {
      if (status && (status.status === "ingested" || status.status === "failed")) return;
      tick();
    }, 2000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [selectedId, status?.status]);

  const ingested = status?.status === "ingested";

  return (
    <div className="min-h-screen bg-muted/30">
      <header className="border-b bg-background">
        <div className="container flex items-center gap-2 py-4">
          <FileText className="h-6 w-6" />
          <div>
            <h1 className="text-lg font-semibold leading-tight">Folio — Document Intelligence</h1>
            <p className="text-xs text-muted-foreground">
              Upload · watch each step · inspect results · ask questions once ingested
            </p>
          </div>
        </div>
      </header>

      <main className="container grid gap-6 py-8 md:grid-cols-[18rem_1fr]">
        <aside>
          <DocumentsList
            documents={documents}
            selectedId={selectedId}
            onSelect={setSelectedId}
            onNew={() => setSelectedId(null)}
          />
        </aside>

        <section className="space-y-6">
          {!selectedId && (
            <UploadPanel
              onUploaded={(id) => {
                setSelectedId(id);
                refreshList();
              }}
            />
          )}

          {selectedId && status && (
            <>
              <StatusPanel status={status} />
              <StepResults documentId={selectedId} steps={status.steps} />
              {ingested ? (
                <QueryPanel documentId={selectedId} />
              ) : status.status === "failed" ? (
                <p className="text-center text-sm text-destructive">
                  Ingestion failed — see the failed step above. Fix the cause and re-upload.
                </p>
              ) : (
                <p className="text-center text-sm text-muted-foreground">
                  Ingesting… questions unlock once every step is done.
                </p>
              )}
            </>
          )}
        </section>
      </main>
    </div>
  );
}
