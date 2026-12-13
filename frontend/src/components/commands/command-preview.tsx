/**
 * CommandPreview Component
 *
 * Previews how a slash command's reusable instructions, configuration flags,
 * and detected dynamic `{variables}` assemble into the pipeline system prompt.
 */

import * as React from "react";
import { Eye, Loader2, AlertTriangle, Sparkles, Tag } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import type {
  CommandCategory,
  CommandConfiguration,
  CommandPreviewRequest,
  CommandPreviewResponse,
} from "@/types";

export interface CommandPreviewProps {
  name: string;
  description: string;
  instructions: string;
  category: CommandCategory;
  configuration: CommandConfiguration;
  activeDocumentNames?: string[];
  onPreview: (req: CommandPreviewRequest) => Promise<CommandPreviewResponse>;
}

export function CommandPreview({
  name,
  description,
  instructions,
  category,
  configuration,
  activeDocumentNames = [],
  onPreview,
}: CommandPreviewProps) {
  const [sampleInput, setSampleInput] = React.useState(
    "Explain key concepts with practical examples.",
  );
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [preview, setPreview] = React.useState<CommandPreviewResponse | null>(
    null,
  );

  const runPreview = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await onPreview({
        name: name.trim().startsWith("/") ? name.trim() : `/${name.trim() || "preview"}`,
        description,
        instructions: instructions || "(No instructions provided yet)",
        category,
        configuration,
        sample_input: sampleInput,
        document_names: activeDocumentNames,
      });
      setPreview(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate preview.");
    } finally {
      setLoading(false);
    }
  }, [
    name,
    description,
    instructions,
    category,
    configuration,
    sampleInput,
    activeDocumentNames,
    onPreview,
  ]);

  React.useEffect(() => {
    if (!instructions.trim()) return;
    const timer = setTimeout(() => {
      void runPreview();
    }, 280);
    return () => clearTimeout(timer);
  }, [instructions, runPreview]);

  return (
    <div className="rounded-xl border border-[#D1D5DB] bg-[#F9FAFB] p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Eye className="h-5 w-5 text-[#2563EB]" />
          <h4 className="text-[17px] font-semibold text-[#111827]">
            Live Prompt Preview
          </h4>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={loading || !instructions.trim()}
          onClick={() => void runPreview()}
          className="text-[14px]"
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin mr-1.5" />
          ) : (
            <Sparkles className="h-4 w-4 mr-1.5 text-[#2563EB]" />
          )}
          Refresh Preview
        </Button>
      </div>

      <div className="space-y-1.5">
        <label className="block text-[14px] font-medium text-[#374151]">
          Sample User Question / Input
        </label>
        <Input
          value={sampleInput}
          onChange={(e) => setSampleInput(e.target.value)}
          placeholder="Enter sample question after the slash command..."
          className="bg-white text-[15px]"
        />
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[14px] text-red-700">
          {error}
        </div>
      )}

      {preview && (
        <div className="space-y-3">
          {preview.configuration_summary.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {preview.configuration_summary.map((tag) => (
                <Badge
                  key={tag}
                  variant="secondary"
                  className="bg-white border border-[#D1D5DB] text-[#374151] text-[13px]"
                >
                  {tag}
                </Badge>
              ))}
            </div>
          )}

          {preview.detected_variables.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[14px] text-[#374151]">
              <Tag className="h-4 w-4 text-[#2563EB]" />
              <span className="font-medium">Placeholders:</span>
              {preview.detected_variables.map((v) => (
                <code
                  key={v}
                  className="rounded bg-[#EFF6FF] px-2 py-0.5 text-[13px] font-mono text-[#1D4ED8] border border-blue-200"
                >
                  {`{${v}}`}
                </code>
              ))}
            </div>
          )}

          {preview.missing_required_variables.length > 0 && (
            <div className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-[14px] text-amber-900">
              <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0 text-amber-600" />
              <span>
                Required variables prompted at execution if omitted:{" "}
                <strong>{preview.missing_required_variables.join(", ")}</strong>
              </span>
            </div>
          )}

          <pre className="max-h-56 overflow-y-auto whitespace-pre-wrap rounded-lg border border-[#D1D5DB] bg-white p-3 font-mono text-[13px] leading-relaxed text-[#111827]">
            {preview.assembled_prompt}
          </pre>
        </div>
      )}
    </div>
  );
}
