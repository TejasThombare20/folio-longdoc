import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { cn } from "@/lib/utils";

/** Render model output as Markdown (GFM tables, bold, lists) with readable styling. */
export function Markdown({ children, className }: { children: string; className?: string }) {
  return (
    <div
      className={cn(
        "prose prose-sm max-w-none dark:prose-invert",
        // make GFM tables readable + bordered
        "prose-table:my-2 prose-table:w-full prose-table:text-xs",
        "prose-th:border prose-th:border-border prose-th:bg-muted prose-th:p-2 prose-th:text-left",
        "prose-td:border prose-td:border-border prose-td:p-2 prose-td:align-top",
        "prose-headings:mt-3 prose-headings:mb-1 prose-p:my-1.5 prose-li:my-0.5",
        className
      )}
    >
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{children}</ReactMarkdown>
    </div>
  );
}
