import { useRef, useState } from "react";
import { Upload, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { uploadDocument } from "@/lib/api";

export function UploadPanel({ onUploaded }: { onUploaded: (id: string) => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const { id } = await uploadDocument(file);
      onUploaded(id);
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
          <Upload className="h-5 w-5" /> Upload a document
        </CardTitle>
        <CardDescription>
          Upload a PDF to ingest. Ingestion (OCR → markdown → extraction → entity graph →
          contradiction/digest/map) runs in the background; watch the progress below.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div
          onClick={() => inputRef.current?.click()}
          className="flex cursor-pointer flex-col items-center justify-center rounded-md border border-dashed border-input py-10 text-center text-sm text-muted-foreground hover:bg-accent"
        >
          <Upload className="mb-2 h-6 w-6" />
          {file ? <span className="font-medium text-foreground">{file.name}</span> : "Click to choose a PDF"}
          <input
            ref={inputRef}
            type="file"
            accept="application/pdf"
            className="hidden"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </div>
        {error && <p className="text-sm text-destructive">{error}</p>}
        <Button onClick={submit} disabled={!file || busy} className="w-full">
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : "Upload & ingest"}
        </Button>
      </CardContent>
    </Card>
  );
}
