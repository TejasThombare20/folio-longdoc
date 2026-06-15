import { useState } from "react";
import { Loader2, Lock, Send } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { Markdown } from "@/components/ui/markdown";
import { queryDocument, type QueryResult } from "@/lib/api";

const PRESETS: { label: string; query: string }[] = [
  { label: "Summarize", query: "Give a concise summary of the document." },
  { label: "Compare", query: "Compare the key sections of the document and how they relate." },
  { label: "Extract", query: "Extract the key financial figures and risks." },
  { label: "Contradictions", query: "Identify any inconsistencies or contradictions in the figures." },
];

export function QueryPanel({ documentId, disabled = false }: { documentId: string; disabled?: boolean }) {
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<QueryResult | null>(null);

  async function ask(q?: string) {
    if (disabled) return;
    const text = (q ?? query).trim();
    if (!text) return;
    setQuery(text);
    setBusy(true);
    setError(null);
    try {
      setResult(await queryDocument(documentId, text));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Send className="h-5 w-5" /> Ask the document
        </CardTitle>
        <CardDescription>Summarization · comparison · extraction · contradiction detection.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {disabled && (
          <div className="flex items-center gap-2 rounded-md border border-dashed bg-muted/40 px-3 py-2 text-sm text-muted-foreground">
            <Lock className="h-4 w-4" /> Available once the document is fully ingested.
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          {PRESETS.map((p) => (
            <Button
              key={p.label}
              variant="outline"
              size="sm"
              disabled={busy || disabled}
              onClick={() => ask(p.query)}
            >
              {p.label}
            </Button>
          ))}
        </div>
        <Textarea
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={disabled ? "Questions unlock after ingestion…" : "Ask anything about the document…"}
          rows={3}
          disabled={disabled}
        />
        <Button onClick={() => ask()} disabled={busy || disabled || !query.trim()}>
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : "Ask"}
        </Button>

        {error && <p className="text-sm text-destructive">{error}</p>}

        {result && (
          <div className="space-y-3 rounded-md border p-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge>{result.route}</Badge>
              {result.citations.map((c) => (
                <Badge key={c} variant="secondary">
                  {c}
                </Badge>
              ))}
            </div>
            <Markdown>{result.answer}</Markdown>

            {result.contradiction_report && (
              <div className="space-y-2 border-t pt-3">
                <p className="text-sm font-semibold">
                  Contradiction report — {result.contradiction_report.summary.confirmed} confirmed,{" "}
                  {result.contradiction_report.summary.benign} benign
                </p>
                {result.contradiction_report.confirmed.map((j) => (
                  <div key={j.candidate_id} className="rounded border border-destructive/40 p-2 text-sm">
                    <div className="flex items-center gap-2">
                      <Badge variant="destructive">{j.verdict}</Badge>
                      {j.severity && <Badge variant="outline">{j.severity}</Badge>}
                    </div>
                    <p className="mt-1">{j.summary}</p>
                    <p className="mt-1 text-xs text-muted-foreground">{j.reasoning}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
