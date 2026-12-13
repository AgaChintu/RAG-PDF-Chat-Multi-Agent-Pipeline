/**
 * ChatContainer Component
 *
 * Main chat interface container that orchestrates:
 * - PDF upload
 * - Message display (with streaming support)
 * - Chat input
 * - Model selection (persisted in localStorage)
 * - Sources toggle (persisted in localStorage)
 * - Streaming toggle (persisted in localStorage)
 * - Chat history persistence in IndexedDB (per PDF)
 * - Export chat history
 * - Previous sessions sidebar
 * - Device-local data banner
 * - Empty states
 *
 * Learning path inside this file:
 *   1. Hooks ``usePDFUpload`` / ``useChat`` encapsulate server I/O; this component wires UI state.
 *   2. Effects persist chat to IndexedDB whenever history or filename changes (device-local backup).
 *   3. Banner + copy reference ``SESSION_INDEX_RETENTION_DAYS`` — keep aligned with backend env.
 *   4. Streaming vs non-streaming is a user toggle; both hit the same pipeline on the server.
 */

import * as React from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  MessageSquare,
  FileText,
  Zap,
  Trash2,
  RotateCcw,
  Download,
  BookOpen,
  Radio,
  Sparkles,
  StopCircle,
  History,
  HardDrive,
  X,
  ArrowRight,
  CheckCircle2,
  AlertCircle,
  Loader2,
  Search,
  Layers,
  ShieldCheck,
  Terminal,
  Cloud,
} from "lucide-react";
import { toast } from "sonner";
import { GlassCard } from "@/components/ui/glass-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ScrollReveal } from "@/components/ui/scroll-reveal";
import { PDFUpload } from "./pdf-upload";
import { ChatMessage, TypingIndicator } from "./chat-message";
import { ChatInput } from "./chat-input";
import { ModelSelector, type ModelCatalogPayload } from "./model-selector";
import { ProviderSelector } from "./provider-selector";
import { ModelInfoToggle } from "./model-info-toggle";
import { PipelineSelector } from "./pipeline-selector";
import { ComparisonView } from "./comparison-view";
import { ExportChatModal } from "./export-chat-modal";
import {
  AuthCloudDialog,
  CommandFormDialog,
  CommandManager,
  VariablePromptDialog,
} from "@/components/commands";
import { usePDFUpload } from "@/hooks/use-pdf-upload";
import { useChat, type CommandRequestOptions } from "@/hooks/use-chat";
import { useCommands } from "@/hooks/use-commands";
import { api } from "@/lib/api";
import {
  findMissingRequiredVariables,
  parseSubmittedSlashCommand,
} from "@/lib/command-parser";
import {
  AI_MODELS,
  type AIModel,
  type ChatEntry,
  type ExportExchangeItem,
  type ExportFormat,
  type ExportVisualRef,
  type LlmProviderId,
  type ProviderSummaryInfo,
  type RagPipelineId,
  type SlashCommandItem,
  type VisualGenerationMode,
  type VisualResult,
} from "@/types";
import {
  loadPreference,
  savePreference,
  prefKeys,
  saveChatSession,
  loadChatSession,
  listChatSessions,
  deleteChatSession,
  clearAllSessions,
  type ChatSession,
} from "@/lib/storage";
import { getChatEntryReactKey } from "@/lib/chat-history";
import { appToast } from "@/lib/app-toast";
import { ConfirmAlertDialog } from "@/components/ui/confirm-alert-dialog";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { SESSION_INDEX_RETENTION_DAYS } from "@/lib/session-retention";
import { cn } from "@/lib/utils";

const DEFAULT_CHAT_MODEL_ID = "openrouter/free";

export function ChatContainer() {
  const messagesEndRef = React.useRef<HTMLDivElement>(null);
  const messagesScrollRef = React.useRef<HTMLDivElement>(null);
  const uploadSectionRef = React.useRef<HTMLDivElement>(null);
  const shouldAutoScrollRef = React.useRef(true);

  const [selectedProvider, setSelectedProvider] = React.useState<LlmProviderId>(
    () => {
      const saved = loadPreference<string>(
        prefKeys.SELECTED_PROVIDER,
        "openrouter",
      );
      return saved === "groq" ? "groq" : "openrouter";
    },
  );
  const [providersMeta, setProvidersMeta] = React.useState<
    ProviderSummaryInfo[] | undefined
  >(undefined);
  const [catalogModels, setCatalogModels] = React.useState<AIModel[]>(AI_MODELS);

  // Persisted preferences (localStorage). Stale IDs or cross-provider IDs fall back
  // to the selected provider's default model so /ask never sends a mismatched slug.
  const [selectedModel, setSelectedModel] = React.useState(() => {
    const prov =
      loadPreference<string>(prefKeys.SELECTED_PROVIDER, "openrouter") ===
      "groq"
        ? "groq"
        : "openrouter";
    const id = loadPreference<string>(
      prefKeys.SELECTED_MODEL,
      DEFAULT_CHAT_MODEL_ID,
    );
    const matching = AI_MODELS.find((m) => m.id === id && m.provider === prov);
    if (matching) return matching.id;
    const provDefault =
      AI_MODELS.find((m) => m.provider === prov && m.isDefault) ??
      AI_MODELS.find((m) => m.provider === prov);
    return provDefault?.id ?? DEFAULT_CHAT_MODEL_ID;
  });
  const [modelMeta, setModelMeta] = React.useState(() => {
    const prov =
      loadPreference<string>(prefKeys.SELECTED_PROVIDER, "openrouter") ===
      "groq"
        ? "groq"
        : "openrouter";
    const id = loadPreference<string>(
      prefKeys.SELECTED_MODEL,
      DEFAULT_CHAT_MODEL_ID,
    );
    const m =
      AI_MODELS.find((x) => x.id === id && x.provider === prov) ??
      AI_MODELS.find((x) => x.provider === prov && x.isDefault) ??
      AI_MODELS.find((x) => x.provider === prov) ??
      AI_MODELS[0];
    return { name: m.name, provider: m.provider };
  });
  const [includeSources, setIncludeSources] = React.useState(() =>
    loadPreference<boolean>(prefKeys.INCLUDE_SOURCES, false),
  );
  const [selectedPipeline, setSelectedPipeline] = React.useState<RagPipelineId>(
    () => {
      const saved = loadPreference<string>(
        prefKeys.SELECTED_PIPELINE,
        "existing",
      );
      return saved === "intelligent" ? "intelligent" : "existing";
    },
  );
  const [compareMode, setCompareMode] = React.useState(false);
  const [useStreaming, setUseStreaming] = React.useState(() =>
    loadPreference<boolean>(prefKeys.STREAMING_ENABLED, true),
  );
  const [visualMode, setVisualMode] = React.useState<VisualGenerationMode>(() => {
    const saved = loadPreference<string>(prefKeys.VISUAL_MODE, "auto");
    return saved === "always" || saved === "off" ? saved : "auto";
  });
  const [showBanner, setShowBanner] = React.useState(
    () => !loadPreference<boolean>(prefKeys.DISMISSED_LOCAL_BANNER, false),
  );

  // Upload area expand/collapse (default: collapsed on mobile, expanded on desktop).
  const [isUploadExpanded, setIsUploadExpanded] = React.useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 640 : true,
  );

  // Previous sessions list
  const [sessions, setSessions] = React.useState<ChatSession[]>([]);
  const [showSessions, setShowSessions] = React.useState(false);
  const [exportModalOpen, setExportModalOpen] = React.useState(false);
  const [exportEntries, setExportEntries] = React.useState<ChatEntry[]>([]);
  const [commandManagerOpen, setCommandManagerOpen] = React.useState(false);
  const [commandFormOpen, setCommandFormOpen] = React.useState(false);
  const [editingCommand, setEditingCommand] =
    React.useState<SlashCommandItem | null>(null);
  const [suggestedCommandName, setSuggestedCommandName] = React.useState("");
  const [authDialogOpen, setAuthDialogOpen] = React.useState(false);
  const [injectedDraft, setInjectedDraft] = React.useState<{
    text: string;
    seq: number;
  } | null>(null);
  const [pendingVarPrompt, setPendingVarPrompt] = React.useState<{
    mode: "send" | "compare";
    rawMessage: string;
    command: SlashCommandItem;
    argsText: string;
    missingVariables: string[];
  } | null>(null);
  const [clearAllOpen, setClearAllOpen] = React.useState(false);
  const [sessionToDelete, setSessionToDelete] = React.useState<string | null>(
    null,
  );
  // Tracks which session's messages are currently displayed (may differ from uploaded fileName
  // when user restores a session from a different PDF via the sessions list).
  const [activeSessionName, setActiveSessionName] = React.useState<
    string | null
  >(null);

  const prevUploading = React.useRef(false);
  const prevChatLoading = React.useRef(false);
  const chatLenWhenRequestStarted = React.useRef(0);
  const hadHistoryBeforeUpload = React.useRef(false);
  const hadLoadedDocsBeforeUpload = React.useRef(false);
  const skipNextAutoRestore = React.useRef(false);

  const {
    isUploading,
    isLoaded,
    fileName,
    chunksCreated,
    documents,
    lastUploadResults,
    isRemovingId,
    error: uploadError,
    uploadPDF,
    uploadDocuments,
    loadDocuments,
    removeDocument,
    clearAllDocuments,
    reset: resetUpload,
  } = usePDFUpload();

  // Keep active session's uploaded documents visible on page load/navigation
  React.useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  const {
    commands,
    summary: commandSummary,
    recentCommands,
    storageMode: commandStorageMode,
    supabaseConfigured,
    supabaseConfigReason,
    user: authUser,
    isAuthenticated,
    guestImportCandidates,
    dismissGuestImport,
    importGuestCommandsToCloud,
    login,
    signup,
    logout,
    createCommand,
    updateCommand,
    deleteCommand,
    duplicateCommand,
    toggleFavorite,
    previewCommand,
    exportCommands,
    importCommands,
    markCommandExecutedLocal,
  } = useCommands();

  const {
    chatHistory,
    isLoading,
    error: chatError,
    streamingAnswer,
    pipelineStatus,
    pipelineStage,
    lastFailedRequest,
    sendMessage,
    sendMessageStreaming,
    sendComparison,
    retryVisualGeneration,
    retryingVisualIds,
    retryLastRequest,
    clearHistory,
    cancelStream,
    setChatHistory,
  } = useChat();

  // -- Persist preferences on change --
  React.useEffect(() => {
    savePreference(prefKeys.VISUAL_MODE, visualMode);
  }, [visualMode]);
  React.useEffect(() => {
    savePreference(prefKeys.SELECTED_PROVIDER, selectedProvider);
  }, [selectedProvider]);
  React.useEffect(() => {
    // Keep user model preference sticky between refreshes.
    savePreference(prefKeys.SELECTED_MODEL, selectedModel);
  }, [selectedModel]);
  React.useEffect(() => {
    savePreference(prefKeys.SELECTED_PIPELINE, selectedPipeline);
  }, [selectedPipeline]);
  React.useEffect(() => {
    // Source toggle is treated as UX preference, not part of server account state.
    savePreference(prefKeys.INCLUDE_SOURCES, includeSources);
  }, [includeSources]);
  React.useEffect(() => {
    // Streaming mode persists per-device to preserve expected typing behavior.
    savePreference(prefKeys.STREAMING_ENABLED, useStreaming);
  }, [useStreaming]);

  // -- Sync activeSessionName to uploaded file whenever it changes --
  React.useEffect(() => {
    if (fileName) setActiveSessionName(fileName);
  }, [fileName]);

  // -- Persist chat history to IndexedDB on every change --
  React.useEffect(() => {
    // Use activeSessionName so restored sessions save back to their own PDF key,
    // not to the currently uploaded PDF's key.
    const key = activeSessionName ?? fileName;
    if (key && chatHistory.length > 0) {
      // Debounce is intentionally skipped; IndexedDB writes are cheap at this scale.
      saveChatSession(key, chatHistory);
    }
  }, [chatHistory, activeSessionName, fileName]);

  // -- Restore chat history when a PDF is loaded and has a saved session --
  React.useEffect(() => {
    if (skipNextAutoRestore.current) {
      skipNextAutoRestore.current = false;
      return;
    }
    if (fileName && isLoaded && chatHistory.length === 0) {
      loadChatSession(fileName).then((saved) => {
        if (saved.length > 0) setChatHistory(saved);
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fileName, isLoaded]);

  // -- Keep saved-session list in sync (toolbar badge + panel) --
  React.useEffect(() => {
    listChatSessions().then(setSessions);
  }, [chatHistory, fileName, showSessions]);

  React.useEffect(() => {
    const was = prevUploading.current;
    if (isUploading && !was) {
      hadHistoryBeforeUpload.current = chatHistory.length > 0;
      hadLoadedDocsBeforeUpload.current = documents.length > 0;
      setIsUploadExpanded(true);
      appToast.pdfUploading();
    }
    if (!isUploading && was) {
      if (uploadError) {
        appToast.pdfError(uploadError);
      } else if (isLoaded && fileName) {
        const replacingEmptySession =
          hadHistoryBeforeUpload.current && !hadLoadedDocsBeforeUpload.current;
        if (replacingEmptySession) {
          clearHistory();
          skipNextAutoRestore.current = true;
        }
        appToast.pdfReady(
          fileName,
          chunksCreated ?? undefined,
          replacingEmptySession,
        );
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    }
    prevUploading.current = isUploading;
  }, [
    isUploading,
    uploadError,
    isLoaded,
    fileName,
    chunksCreated,
    documents.length,
    chatHistory.length,
    clearHistory,
  ]);

  React.useEffect(() => {
    const was = prevChatLoading.current;
    if (isLoading && !was) {
      chatLenWhenRequestStarted.current = chatHistory.length;
    }
    if (!isLoading && was) {
      if (chatError) {
        appToast.chatError(chatError);
      } else if (chatHistory.length > chatLenWhenRequestStarted.current) {
        const last = chatHistory[chatHistory.length - 1];
        if (last.status !== "interrupted" && last.answer.trim().length > 0) {
          const preview =
            last.question.length > 72
              ? `${last.question.slice(0, 72)}…`
              : last.question;
          appToast.replyReady(preview, last.modelUsed);
        }
      } else {
        appToast.generationStopped();
      }
    }
    prevChatLoading.current = isLoading;
  }, [isLoading, chatError, chatHistory]);

  // -- Auto-scroll inside the chat panel only --
  React.useEffect(() => {
    const scroller = messagesScrollRef.current;
    if (!scroller) return;
    if (!shouldAutoScrollRef.current) return;
    scroller.scrollTo({ top: scroller.scrollHeight, behavior: "auto" });
  }, [chatHistory, isLoading, streamingAnswer]);

  const handleMessagesScroll = React.useCallback(() => {
    const scroller = messagesScrollRef.current;
    if (!scroller) return;
    const distanceFromBottom =
      scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight;
    shouldAutoScrollRef.current = distanceFromBottom < 80;
  }, []);

  const pickDefaultModelForProvider = React.useCallback(
    (prov: LlmProviderId, modelsList: AIModel[], providersList?: ProviderSummaryInfo[]) => {
      const provModels = modelsList.filter((m) => m.provider === prov);
      const provDefaultId = providersList?.find((p) => p.id === prov)?.default_model;
      return (
        (provDefaultId ? provModels.find((m) => m.id === provDefaultId) : undefined) ??
        provModels.find((m) => m.isDefault) ??
        provModels[0] ??
        AI_MODELS.find((m) => m.provider === prov) ??
        AI_MODELS[0]
      );
    },
    [],
  );

  const handleProviderChange = React.useCallback(
    (nextProvider: LlmProviderId) => {
      setSelectedProvider(nextProvider);
      const nextModel = pickDefaultModelForProvider(
        nextProvider,
        catalogModels,
        providersMeta,
      );
      setSelectedModel(nextModel.id);
      setModelMeta({ name: nextModel.name, provider: nextModel.provider });
    },
    [catalogModels, providersMeta, pickDefaultModelForProvider],
  );

  const handleCatalogLoaded = React.useCallback(
    (catalog: ModelCatalogPayload) => {
      setCatalogModels(catalog.models);
      if (catalog.providers) {
        setProvidersMeta(catalog.providers);
      }
      let activeProv: LlmProviderId = selectedProvider;
      try {
        if (
          typeof window !== "undefined" &&
          window.localStorage.getItem(prefKeys.SELECTED_PROVIDER) === null &&
          (catalog.defaultProvider === "groq" || catalog.defaultProvider === "openrouter")
        ) {
          activeProv = catalog.defaultProvider;
          setSelectedProvider(activeProv);
        }
      } catch {
        /* ignore storage errors */
      }
      const hasValidSelected = catalog.models.some(
        (m) => m.id === selectedModel && m.provider === activeProv,
      );
      if (!hasValidSelected) {
        const fallbackModel = pickDefaultModelForProvider(
          activeProv,
          catalog.models,
          catalog.providers,
        );
        setSelectedModel(fallbackModel.id);
        setModelMeta({ name: fallbackModel.name, provider: fallbackModel.provider });
      }
    },
    [selectedProvider, selectedModel, pickDefaultModelForProvider],
  );

  const handleOpenCreateCommand = React.useCallback((suggestedName = "") => {
    setEditingCommand(null);
    setSuggestedCommandName(suggestedName);
    setCommandFormOpen(true);
  }, []);

  const handleOpenEditCommand = React.useCallback((cmd: SlashCommandItem) => {
    setEditingCommand(cmd);
    setSuggestedCommandName("");
    setCommandFormOpen(true);
  }, []);

  const handleOpenExportModal = React.useCallback(async () => {
    if (chatHistory.length === 0) return;
    const key = activeSessionName ?? fileName;
    let completeEntries = chatHistory;
    if (key) {
      try {
        const stored = await loadChatSession(key);
        if (stored.length > chatHistory.length) {
          completeEntries = stored;
        }
      } catch {
        /* Fallback cleanly to in-memory chatHistory */
      }
    }
    setExportEntries(completeEntries);
    setExportModalOpen(true);
  }, [chatHistory, activeSessionName, fileName]);

  const executePreparedMessage = React.useCallback(
    (
      mode: "send" | "compare",
      rawMessage: string,
      matchedCommand?: SlashCommandItem,
      argsText?: string,
      variables?: Record<string, string>,
    ) => {
      if (isLoading) return;
      const needsDocs =
        !matchedCommand || matchedCommand.configuration.include_uploaded_docs !== false;
      if (needsDocs && !isLoaded) {
        toast.error("No documents loaded", {
          description:
            "Upload a PDF or Word (.docx) document first, or use a prompt-only slash command such as /explain or /code-review.",
        });
        return;
      }

      let commandOpts: CommandRequestOptions | undefined;
      if (matchedCommand) {
        markCommandExecutedLocal(matchedCommand);
        const includeHist =
          matchedCommand.configuration.use_conversation_history !== false;
        commandOpts = {
          command_id: matchedCommand.id,
          command_name: matchedCommand.name,
          command_variables: variables,
          conversation_history: includeHist
            ? chatHistory.slice(-4).map((e) => ({
                question: e.question,
                answer: e.answer,
              }))
            : undefined,
          ...(commandStorageMode === "guest"
            ? {
                command_payload: {
                  id: matchedCommand.id,
                  name: matchedCommand.name,
                  description: matchedCommand.description,
                  instructions: matchedCommand.instructions,
                  category: matchedCommand.category,
                  configuration: matchedCommand.configuration,
                },
              }
            : {}),
        };
      }

      const effectiveQuestion = matchedCommand
        ? argsText || matchedCommand.description || rawMessage
        : rawMessage;

      shouldAutoScrollRef.current = true;
      const scroller = messagesScrollRef.current;
      if (scroller) {
        scroller.scrollTo({ top: scroller.scrollHeight, behavior: "auto" });
      }

      if (mode === "compare" || (mode === "send" && compareMode)) {
        sendComparison(
          effectiveQuestion,
          selectedModel,
          includeSources,
          selectedProvider,
          visualMode,
          commandOpts,
        );
        return;
      }

      if (useStreaming) {
        sendMessageStreaming(
          effectiveQuestion,
          selectedModel,
          includeSources,
          selectedPipeline,
          selectedProvider,
          visualMode,
          commandOpts,
        );
      } else {
        void sendMessage(
          effectiveQuestion,
          selectedModel,
          includeSources,
          selectedPipeline,
          selectedProvider,
          visualMode,
          commandOpts,
        );
      }
    },
    [
      isLoading,
      isLoaded,
      markCommandExecutedLocal,
      chatHistory,
      commandStorageMode,
      compareMode,
      sendComparison,
      selectedModel,
      includeSources,
      selectedProvider,
      visualMode,
      useStreaming,
      sendMessageStreaming,
      selectedPipeline,
      sendMessage,
    ],
  );

  const dispatchSlashOrPlainMessage = React.useCallback(
    (mode: "send" | "compare", rawMessage: string) => {
      if (isLoading) return;
      const parsed = parseSubmittedSlashCommand(rawMessage);
      if (!parsed) {
        executePreparedMessage(mode, rawMessage);
        return;
      }

      if (parsed.commandName === "/new") {
        handleOpenCreateCommand(parsed.argsText);
        return;
      }
      if (parsed.commandName === "/manage") {
        setCommandManagerOpen(true);
        return;
      }

      const matched = commands.find(
        (c) => c.name.toLowerCase() === parsed.commandName,
      );
      if (!matched) {
        toast.error(`Unknown command ${parsed.commandName}`, {
          description:
            "Type / to browse saved commands, or use /new to create one.",
        });
        return;
      }

      if (matched.action_type === "export_chat") {
        if (chatHistory.length === 0) {
          toast.message("Nothing to export yet", {
            description: "Ask a question first before running /export-chat.",
          });
          return;
        }
        void handleOpenExportModal();
        return;
      }

      const missing = findMissingRequiredVariables(matched, parsed.argsText);
      if (missing.length > 0) {
        setPendingVarPrompt({
          mode,
          rawMessage,
          command: matched,
          argsText: parsed.argsText,
          missingVariables: missing,
        });
        return;
      }

      executePreparedMessage(mode, rawMessage, matched, parsed.argsText);
    },
    [
      isLoading,
      executePreparedMessage,
      handleOpenCreateCommand,
      commands,
      chatHistory.length,
      handleOpenExportModal,
    ],
  );

  const handleCompare = React.useCallback(
    (message: string) => {
      dispatchSlashOrPlainMessage("compare", message);
    },
    [dispatchSlashOrPlainMessage],
  );

  const handleSend = React.useCallback(
    (message: string) => {
      dispatchSlashOrPlainMessage("send", message);
    },
    [dispatchSlashOrPlainMessage],
  );

  const toExportVisualRef = React.useCallback(
    (v?: VisualResult | null): ExportVisualRef | null => {
      if (!v) return null;
      return {
        visual_id: v.visual_id ?? null,
        visual_status: v.visual_status,
        visual_type: v.visual_type,
        image_url: v.image_url ?? null,
        chart_url: v.chart_url ?? null,
        chart_spec: v.chart_spec ?? null,
        overlay: v.overlay ?? null,
        mime_type: v.mime_type ?? null,
      };
    },
    [],
  );

  const handleConfirmExport = React.useCallback(
    async ({
      format,
      selectedIds,
      conversationTitle,
    }: {
      format: ExportFormat;
      selectedIds: string[];
      conversationTitle: string;
    }) => {
      const sourceEntries =
        exportEntries.length > 0 ? exportEntries : chatHistory;
      const exchanges: ExportExchangeItem[] = sourceEntries.map(
        (entry, idx) => ({
          exchange_id: entry.id || entry.requestId || `qa-${idx + 1}`,
          index: idx + 1,
          question: entry.question,
          answer: entry.answer || "",
          timestamp: entry.timestamp
            ? new Date(entry.timestamp).toISOString()
            : null,
          pipeline_used: entry.pipelineUsed ?? null,
          provider_used: entry.providerUsed ?? null,
          model_used: entry.modelUsed ?? null,
          sources: entry.sources ?? [],
          status: entry.status ?? null,
          visual: toExportVisualRef(entry.visual),
          comparison: entry.comparison
            ? {
                existing: {
                  pipeline: "existing",
                  answer: entry.comparison.existing.answer,
                  model_used: entry.comparison.existing.model_used ?? null,
                  provider_used: entry.comparison.existing.provider_used ?? null,
                  processing_time: entry.comparison.existing.processing_time,
                  sources: entry.comparison.existing.sources ?? [],
                  visual: toExportVisualRef(entry.comparison.existing.visual),
                },
                intelligent: {
                  pipeline: "intelligent",
                  answer: entry.comparison.intelligent.answer,
                  model_used: entry.comparison.intelligent.model_used ?? null,
                  provider_used:
                    entry.comparison.intelligent.provider_used ?? null,
                  processing_time: entry.comparison.intelligent.processing_time,
                  sources: entry.comparison.intelligent.sources ?? [],
                  visual: toExportVisualRef(
                    entry.comparison.intelligent.visual,
                  ),
                },
                summary_notes: entry.comparison.summary?.notes ?? [],
              }
            : null,
        }),
      );

      try {
        const { blob, filename } = await api.exportChatDocument(format, {
          format,
          conversation_title:
            conversationTitle || activeSessionName || fileName || null,
          session_name: activeSessionName ?? fileName ?? null,
          selected_ids: selectedIds,
          exchanges,
        });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        appToast.chatExported(format, filename);
      } catch (err) {
        const msg =
          err instanceof Error
            ? err.message
            : "Export failed. Please try again.";
        appToast.exportError(msg);
        throw err instanceof Error ? err : new Error(msg);
      }
    },
    [exportEntries, chatHistory, activeSessionName, fileName, toExportVisualRef],
  );

  React.useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key === "E") {
        e.preventDefault();
        void handleOpenExportModal();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [handleOpenExportModal]);

  const dismissBanner = React.useCallback(() => {
    setShowBanner(false);
    savePreference(prefKeys.DISMISSED_LOCAL_BANNER, true);
  }, []);

  const handleRestoreSession = React.useCallback(
    (session: ChatSession) => {
      // Restore affects client transcript only; no backend reindex happens here.
      setChatHistory(session.entries);
      // Track which session's messages are now displayed so the toolbar and
      // persist effect use the correct PDF name, not the currently uploaded file.
      setActiveSessionName(session.pdfName);
      // If the restored session belongs to a different PDF than what is currently
      // uploaded, clear the upload section so the UI does not imply answers will
      // come from the wrong document. The user must re-upload to query it again.
      if (session.pdfName !== fileName) {
        resetUpload();
        setIsUploadExpanded(false);
      }
      setShowSessions(false);
      appToast.sessionRestored(session.pdfName, session.entries.length);
    },
    [setChatHistory, fileName, resetUpload],
  );

  const handleDeleteSession = React.useCallback(async (pdfName: string) => {
    await deleteChatSession(pdfName);
    setSessions((prev) => prev.filter((s) => s.pdfName !== pdfName));
    appToast.sessionDeleted(pdfName);
  }, []);

  const handleClearAllConfirmed = React.useCallback(async () => {
    const n = sessions.length;
    if (n === 0) return;
    await clearAllSessions();
    setSessions([]);
    appToast.allSessionsCleared(n);
  }, [sessions.length]);

  const handleClearToolbarChat = React.useCallback(() => {
    clearHistory();
    setActiveSessionName(fileName);
    appToast.chatCleared();
  }, [clearHistory, fileName]);

  const handleResetUpload = React.useCallback(async () => {
    await clearAllDocuments();
    clearHistory();
    setActiveSessionName(null);
    appToast.uploadReset();
  }, [clearAllDocuments, clearHistory]);

  const latestEntry = chatHistory[chatHistory.length - 1];
  const latestMetaLabel = latestEntry
    ? `${
        latestEntry.timestamp
          ? new Date(latestEntry.timestamp).toLocaleString(undefined, {
              dateStyle: "medium",
              timeStyle: "short",
            })
          : "just now"
      }${latestEntry.modelUsed ? ` (${latestEntry.modelUsed})` : ""}`
    : "";

  type AgentStageState = "pending" | "processing" | "completed" | "error";

  const agentStages = React.useMemo(() => {
    const statusLower = (pipelineStatus ?? "").toLowerCase();
    const stageLower = (pipelineStage ?? "").toLowerCase();
    const hasPartialStream = Boolean(streamingAnswer && streamingAnswer.length > 0);
    const states: AgentStageState[] = ["pending", "pending", "pending", "pending"];

    if (chatError) {
      if (hasPartialStream || statusLower.includes("valid") || stageLower === "validating") {
        states[0] = "completed";
        states[1] = "completed";
        states[2] = "completed";
        states[3] = "error";
      } else if (
        stageLower === "generating" ||
        stageLower === "retrieving" ||
        statusLower.includes("generat") ||
        statusLower.includes("answer") ||
        statusLower.includes("stream")
      ) {
        states[0] = "completed";
        states[1] = "completed";
        states[2] = "error";
      } else if (statusLower.includes("rank") || statusLower.includes("optim") || statusLower.includes("context")) {
        states[0] = "completed";
        states[1] = "error";
      } else {
        states[0] = "error";
      }
    } else if (isLoading) {
      if (
        hasPartialStream ||
        stageLower === "generating" ||
        statusLower.includes("generat") ||
        statusLower.includes("answer") ||
        statusLower.includes("stream") ||
        statusLower.includes("synth")
      ) {
        states[0] = "completed";
        states[1] = "completed";
        states[2] = "processing";
      } else if (stageLower === "retrieving") {
        states[0] = "completed";
        states[1] = "processing";
      } else if (statusLower.includes("rank") || statusLower.includes("optim") || statusLower.includes("context") || statusLower.includes("fus")) {
        states[0] = "completed";
        states[1] = "processing";
      } else {
        states[0] = "processing";
      }
    } else if (latestEntry) {
      if (latestEntry.status === "interrupted") {
        states[0] = "completed";
        states[1] = "completed";
        states[2] = "error";
      } else {
        states[0] = "completed";
        states[1] = "completed";
        states[2] = "completed";
        states[3] = "completed";
      }
    }

    return [
      {
        id: "retriever",
        title: "Retriever Agent",
        description: "Searches FAISS vectors and extracts relevant PDF passages.",
        state: states[0],
        Icon: Search,
      },
      {
        id: "optimizer",
        title: "Context Optimizer Agent",
        description: "Ranks, deduplicates, and filters retrieved context chunks.",
        state: states[1],
        Icon: Layers,
      },
      {
        id: "generator",
        title: "Answer Generator Agent",
        description: "Synthesizes a grounded answer via your chosen LLM.",
        state: states[2],
        Icon: Sparkles,
      },
      {
        id: "validator",
        title: "Validator Agent",
        description: "Checks factual grounding, citations, and completion.",
        state: states[3],
        Icon: ShieldCheck,
      },
    ];
  }, [pipelineStatus, pipelineStage, streamingAnswer, chatError, isLoading, latestEntry]);

  return (
    <div className="flex w-full min-w-0 min-h-0 flex-col overflow-x-visible">
      <ScrollReveal direction="down" once={false} className="mb-5">
        <ModelInfoToggle
          selectedModel={selectedModel}
          activeModelName={modelMeta.name}
          activeProvider={modelMeta.provider}
        />
      </ScrollReveal>

      {/* Device-local data banner */}
      <ScrollReveal direction="down" once={false} className="mb-5">
        <AnimatePresence initial={false}>
          {showBanner && (
            <motion.div
              key="local-data-banner"
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: "auto" }}
              exit={{ opacity: 0, height: 0 }}
              transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
              className="overflow-hidden"
            >
              <div className="relative overflow-hidden rounded-2xl border border-amber-300 bg-amber-50 px-5 py-4 shadow-xs">
                <div className="pointer-events-none absolute inset-y-0 left-0 w-1.5 bg-amber-500" />
                <div className="flex items-start gap-3.5 pl-2">
                  <div className="mt-0.5 flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-amber-300 bg-white">
                    <HardDrive className="h-5 w-5 text-amber-700" />
                  </div>
                  <div className="min-w-0 flex-1 space-y-1">
                    <h2 className="text-lg font-bold tracking-tight text-[#111827]">
                      Stored only on this device
                    </h2>
                    <p className="text-base leading-relaxed text-[#374151]">
                      Chat history and UI preferences live only on this device
                      (IndexedDB and localStorage). The app sends an anonymous
                      session ID so the API keeps your PDF index isolated per
                      browser (server indexes may expire after ~{SESSION_INDEX_RETENTION_DAYS} days
                      of inactivity).
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={dismissBanner}
                    className="rounded-lg p-1.5 text-[#4B5563] transition-colors hover:bg-amber-100 hover:text-[#111827] shrink-0"
                    aria-label="Dismiss notice"
                  >
                    <X className="h-5 w-5" />
                  </button>
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </ScrollReveal>

      {/* Header with status */}
      <ScrollReveal direction="down" once={false} className="mb-6">
        <div className="flex items-center justify-between flex-wrap gap-4">
          <div className="flex items-center gap-4">
            <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl border border-blue-200 bg-blue-50">
              <MessageSquare className="w-7 h-7 text-[#2563EB]" />
            </div>
            <div>
              <h1 className="text-4xl font-bold text-[#111827] tracking-tight">
                Chat with PDF
              </h1>
              <p className="text-xl text-[#374151]">
                Upload a document and explore answers with our Multi-Agent RAG pipeline
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5 flex-wrap">
            {isLoaded && (
              <Badge variant="success" icon={<FileText className="w-4 h-4" />}>
                PDF Ready
              </Badge>
            )}
            <Tooltip>
              <TooltipTrigger asChild>
                <Badge
                  variant="info"
                  icon={<Zap className="w-4 h-4" aria-hidden />}
                  className="cursor-default"
                  aria-label="About the Multi-Agent RAG pipeline"
                >
                  Multi-Agent Pipeline
                </Badge>
              </TooltipTrigger>
              <TooltipContent side="bottom" align="start">
                <p className="font-bold text-[#111827] text-base">Multi-Agent Pipeline</p>
                <p className="mt-1 text-sm text-[#374151] leading-snug">
                  PDF text is chunked and embedded in FAISS, then specialized
                  agents retrieve evidence, optimize context, generate answers,
                  and validate citations.
                </p>
              </TooltipContent>
            </Tooltip>

            {chatHistory.length > 0 && (
              <button
                type="button"
                onClick={() => void handleOpenExportModal()}
                className="flex items-center gap-2 px-3.5 py-2 rounded-xl text-base font-semibold border bg-white border-[#D1D5DB] text-[#111827] hover:bg-blue-50 hover:border-[#2563EB] hover:text-[#1D4ED8] transition-colors"
                aria-label="Export Chat as PDF or DOCX"
              >
                <Download className="w-4 h-4 text-[#2563EB]" aria-hidden />
                <span className="hidden sm:inline">Export Chat</span>
              </button>
            )}

            <button
              type="button"
              onClick={() => setCommandManagerOpen(true)}
              className="flex items-center gap-2 px-3.5 py-2 rounded-xl text-base font-semibold border bg-white border-[#D1D5DB] text-[#111827] hover:bg-blue-50 hover:border-[#2563EB] hover:text-[#1D4ED8] transition-colors"
              aria-label="Open Custom Slash Commands Manager"
            >
              <Terminal className="w-4 h-4 text-[#2563EB]" aria-hidden />
              <span className="hidden sm:inline">Commands</span>
              <span className="min-w-[1.5rem] rounded-md px-1.5 py-0.5 text-center text-sm font-bold tabular-nums bg-gray-100 text-[#111827] border border-[#D1D5DB]">
                {commands.length}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setAuthDialogOpen(true)}
              className={cn(
                "flex items-center gap-1.5 px-3 py-2 rounded-xl text-base font-semibold border transition-colors",
                isAuthenticated
                  ? "bg-emerald-50 border-emerald-300 text-emerald-800 hover:bg-emerald-100"
                  : "bg-white border-[#D1D5DB] text-[#374151] hover:bg-gray-100",
              )}
              title={
                isAuthenticated
                  ? `Supabase Cloud Sync active (${authUser?.email ?? ""})`
                  : "Guest Mode (Local) — click to sign in with Supabase"
              }
              aria-label="Supabase Cloud Sync account status"
            >
              {isAuthenticated ? (
                <Cloud className="w-4 h-4 text-emerald-600" aria-hidden />
              ) : (
                <HardDrive className="w-4 h-4 text-[#6B7280]" aria-hidden />
              )}
              <span className="hidden md:inline">
                {isAuthenticated ? "Synced" : "Guest"}
              </span>
            </button>

            {/* Previous sessions */}
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={() => setShowSessions((p) => !p)}
                  className={cn(
                    "flex items-center gap-2 px-3.5 py-2 rounded-xl text-base font-semibold border transition-colors",
                    showSessions
                      ? "bg-[#2563EB] border-[#2563EB] text-white"
                      : "bg-white border-[#D1D5DB] text-[#111827] hover:bg-gray-100",
                  )}
                  aria-label={`Open saved chat sessions, ${sessions.length} saved`}
                >
                  <History className="w-4 h-4" aria-hidden />
                  <span className="hidden sm:inline">Sessions</span>
                  <span
                    className={cn(
                      "min-w-[1.5rem] rounded-md px-1.5 py-0.5 text-center text-sm font-bold tabular-nums",
                      showSessions
                        ? "bg-white/20 text-white"
                        : "bg-gray-100 text-[#111827] border border-[#D1D5DB]",
                    )}
                  >
                    {sessions.length}
                  </span>
                </button>
              </TooltipTrigger>
              <TooltipContent side="bottom" align="center">
                <p className="font-bold text-[#111827] text-base">Saved Sessions</p>
                <p className="mt-1 text-sm text-[#374151] leading-snug">
                  Open chat histories stored in IndexedDB on this device.
                </p>
              </TooltipContent>
            </Tooltip>

            {/* Sources toggle */}
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={() => {
                    const next = !includeSources;
                    setIncludeSources(next);
                    if (next) appToast.sourcesEnabled();
                    else appToast.sourcesDisabled();
                  }}
                  className={cn(
                    "flex items-center gap-2 px-3.5 py-2 rounded-xl text-base font-semibold border transition-colors",
                    includeSources
                      ? "bg-blue-50 border-[#2563EB] text-[#1D4ED8]"
                      : "bg-white border-[#D1D5DB] text-[#374151] hover:bg-gray-100 hover:text-[#111827]",
                  )}
                  aria-label="Toggle source citations in answers"
                >
                  <BookOpen className="w-4 h-4" aria-hidden />
                  <span className="hidden sm:inline">Sources</span>
                </button>
              </TooltipTrigger>
              <TooltipContent side="bottom" align="center">
                <p className="font-bold text-[#111827] text-base">Source Citations</p>
                <p className="mt-1 text-sm text-[#374151] leading-snug">
                  Attach PDF page references to each reply when available.
                </p>
              </TooltipContent>
            </Tooltip>

            {/* Streaming toggle */}
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={() => {
                    const next = !useStreaming;
                    setUseStreaming(next);
                    if (next) appToast.streamingEnabled();
                    else appToast.streamingDisabled();
                  }}
                  className={cn(
                    "flex items-center gap-2 px-3.5 py-2 rounded-xl text-base font-semibold border transition-colors",
                    useStreaming
                      ? "bg-emerald-50 border-emerald-500 text-emerald-800"
                      : "bg-white border-[#D1D5DB] text-[#374151] hover:bg-gray-100 hover:text-[#111827]",
                  )}
                  aria-label="Toggle answer streaming"
                >
                  <Radio className="w-4 h-4" aria-hidden />
                  <span className="hidden sm:inline">Stream</span>
                </button>
              </TooltipTrigger>
              <TooltipContent side="bottom" align="center">
                <p className="font-bold text-[#111827] text-base">SSE Streaming</p>
                <p className="mt-1 text-sm text-[#374151] leading-snug">
                  Stream answers token-by-token (SSE) or wait for one JSON response.
                </p>
              </TooltipContent>
            </Tooltip>

            {/* AI Visual Generation toggle (auto / always / off) */}
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  disabled={isLoading}
                  onClick={() => {
                    setVisualMode((prev) =>
                      prev === "auto" ? "always" : prev === "always" ? "off" : "auto",
                    );
                  }}
                  className={cn(
                    "flex items-center gap-2 px-3.5 py-2 rounded-xl text-base font-semibold border transition-colors",
                    visualMode === "off"
                      ? "bg-white border-[#D1D5DB] text-[#4B5563] hover:bg-gray-100"
                      : visualMode === "always"
                        ? "bg-blue-50 border-[#2563EB] text-[#1D4ED8]"
                        : "bg-sky-50 border-sky-400 text-sky-800",
                    isLoading && "opacity-50 cursor-not-allowed",
                  )}
                  aria-label={`AI visual generation mode: ${visualMode}`}
                >
                  <Sparkles className="w-4 h-4" aria-hidden />
                  <span className="hidden sm:inline">
                    Visuals: {visualMode.charAt(0).toUpperCase() + visualMode.slice(1)}
                  </span>
                </button>
              </TooltipTrigger>
              <TooltipContent side="bottom" align="center" className="max-w-[21rem]">
                <p className="font-bold text-[#111827] text-base">AI Visual Generation ({visualMode})</p>
                <p className="mt-1 text-sm text-[#374151] leading-snug">
                  Generates an infographic, diagram, or accurate data chart derived
                  directly from the final RAG answer via Cloudflare FLUX.1 Schnell.
                  Click to cycle: Auto → Always → Off.
                </p>
              </TooltipContent>
            </Tooltip>

            <ProviderSelector
              value={selectedProvider}
              providers={providersMeta}
              onChange={handleProviderChange}
              disabled={isLoading}
            />

            <ModelSelector
              value={selectedModel}
              selectedProvider={selectedProvider}
              onCatalogLoaded={handleCatalogLoaded}
              onChange={(model: AIModel) => {
                setSelectedModel(model.id);
                setModelMeta({ name: model.name, provider: model.provider });
                appToast.modelSelected(model);
              }}
              disabled={isLoading}
            />
          </div>
        </div>
      </ScrollReveal>

      {/* Previous sessions panel */}
      <AnimatePresence>
        {showSessions && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            className="mb-5"
          >
            <GlassCard variant="default" padding="default">
              <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 flex-1 space-y-1">
                  <h3 className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xl font-bold text-[#111827]">
                    <span className="inline-flex items-center gap-2">
                      <History className="h-5 w-5 shrink-0 text-[#2563EB]" />
                      Saved Chat Sessions
                    </span>
                    <span className="rounded-md bg-gray-100 border border-[#D1D5DB] px-2 py-0.5 text-base font-bold tabular-nums text-[#111827]">
                      ({sessions.length})
                    </span>
                  </h3>
                  <p className="text-base leading-relaxed text-[#374151]">
                    Saved threads are stored in IndexedDB on this device. Server PDF
                    indexes expire after ~{SESSION_INDEX_RETENTION_DAYS} days of inactivity.
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-4 sm:pt-0.5">
                  {sessions.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setClearAllOpen(true)}
                      className="text-base font-semibold text-red-700 hover:text-red-800 hover:underline"
                    >
                      Clear all
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setShowSessions(false)}
                    className="text-base font-semibold text-[#2563EB] hover:text-[#1D4ED8] hover:underline"
                  >
                    Close
                  </button>
                </div>
              </div>
              {sessions.length === 0 ? (
                <p className="text-lg text-[#4B5563]">
                  No saved sessions yet. Chat with a PDF and your history will
                  be saved here.
                </p>
              ) : (
                <div className="max-h-[min(24rem,50vh)] space-y-2.5 overflow-y-auto">
                  {sessions.map((s) => {
                    const lastWithModel = [...s.entries]
                      .reverse()
                      .find((e) => e.modelUsed);
                    const lastSources =
                      [...s.entries].reverse().find((e) => e.sources?.length)
                        ?.sources?.length ?? 0;
                    const updated = new Date(s.updatedAt);
                    return (
                      <div
                        key={s.pdfName}
                        className="flex items-center justify-between gap-3 px-4 py-3 rounded-xl border border-[#D1D5DB] bg-[#F8FAFC] hover:bg-blue-50/40 hover:border-blue-300 transition-colors"
                      >
                        <button
                          onClick={() => handleRestoreSession(s)}
                          className="flex-1 text-left min-w-0"
                        >
                          <p className="text-lg font-bold text-[#111827] truncate">
                            {s.pdfName}
                          </p>
                          <p className="text-base text-[#374151]">
                            {s.entries.length} message
                            {s.entries.length !== 1 ? "s" : ""}
                            {" · "}
                            {updated.toLocaleString(undefined, {
                              dateStyle: "medium",
                              timeStyle: "short",
                            })}
                          </p>
                          {(lastWithModel?.modelUsed || lastSources > 0) && (
                            <p className="mt-0.5 truncate text-sm text-[#4B5563]">
                              {lastWithModel?.modelUsed && (
                                <span>Model: {lastWithModel.modelUsed}</span>
                              )}
                              {lastWithModel?.modelUsed && lastSources > 0
                                ? " · "
                                : ""}
                              {lastSources > 0 && (
                                <span>
                                  {lastSources} cited source
                                  {lastSources !== 1 ? "s" : ""}
                                </span>
                              )}
                            </p>
                          )}
                        </button>
                        <button
                          onClick={() => setSessionToDelete(s.pdfName)}
                          className="text-[#4B5563] hover:text-red-600 transition-colors shrink-0 p-2 rounded-lg hover:bg-red-50"
                          title="Delete session"
                        >
                          <Trash2 className="w-5 h-5" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </GlassCard>
          </motion.div>
        )}
      </AnimatePresence>

      {/* PDF Upload Section */}
      <div ref={uploadSectionRef} className="w-full min-w-0">
        <ScrollReveal
          direction="down"
          once={false}
          delay={0.06}
          className="mb-5 w-full min-w-0"
        >
          <PDFUpload
            onUpload={uploadPDF}
            onUploadMultiple={uploadDocuments}
            isUploading={isUploading}
            isLoaded={isLoaded}
            fileName={fileName ?? undefined}
            chunksCreated={chunksCreated ?? undefined}
            documents={documents}
            lastUploadResults={lastUploadResults}
            isRemovingId={isRemovingId}
            onRemoveDocument={removeDocument}
            onClearAllDocuments={handleResetUpload}
            error={uploadError}
            onReset={resetUpload}
            isExpanded={isUploadExpanded}
            onToggleExpand={() => setIsUploadExpanded((v) => !v)}
          />
        </ScrollReveal>
      </div>

      {/* Pipeline Selector (Existing RAG vs Intelligent RAG vs Compare) */}
      <PipelineSelector
        value={selectedPipeline}
        onChange={setSelectedPipeline}
        compareMode={compareMode}
        onToggleCompareMode={() => setCompareMode((p) => !p)}
        disabled={isLoading}
      />

      {/* Multi-Agent Pipeline Execution Visualization */}
      <div
        className="mb-5 rounded-2xl border border-[#D1D5DB] bg-white p-4 sm:p-5 shadow-xs"
        aria-label="Multi-Agent Pipeline Stages"
      >
        <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-base font-bold uppercase tracking-wider text-[#111827]">
              Multi-Agent Pipeline Workflow
            </p>
            <p className="text-lg text-[#374151]">
              Live execution progress across the 4 core RAG agent stages
            </p>
          </div>
          {pipelineStatus && isLoading && (
            <span className="inline-flex items-center gap-2 rounded-full border border-blue-300 bg-blue-50 px-3.5 py-1 text-base font-semibold text-[#1D4ED8]">
              <Loader2 className="h-4 w-4 animate-spin" />
              {pipelineStatus}
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 gap-3 lg:grid-cols-4">
          {agentStages.map((stage, idx) => {
            const StageIcon = stage.Icon;
            const isCompleted = stage.state === "completed";
            const isProcessing = stage.state === "processing";
            const isError = stage.state === "error";

            const cardBorder = isCompleted
              ? "border-emerald-300 bg-emerald-50/35"
              : isProcessing
                ? "border-[#2563EB] bg-blue-50/55 ring-2 ring-[#2563EB]/20"
                : isError
                  ? "border-red-400 bg-red-50/50"
                  : "border-[#D1D5DB] bg-white";

            const badgeStyle = isCompleted
              ? "bg-emerald-100 text-emerald-800 border-emerald-300"
              : isProcessing
                ? "bg-blue-100 text-[#1D4ED8] border-blue-300"
                : isError
                  ? "bg-red-100 text-red-800 border-red-300"
                  : "bg-gray-100 text-[#4B5563] border-[#D1D5DB]";

            const stateLabel = isCompleted
              ? "Completed"
              : isProcessing
                ? "Processing"
                : isError
                  ? "Error"
                  : "Pending";

            return (
              <div key={stage.id} className="relative flex items-stretch gap-2">
                <div
                  className={cn(
                    "flex-1 rounded-xl border p-4 transition-colors",
                    cardBorder,
                  )}
                >
                  <div className="flex items-center justify-between gap-2 mb-2">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div
                        className={cn(
                          "flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border",
                          isCompleted
                            ? "border-emerald-300 bg-white text-emerald-700"
                            : isProcessing
                              ? "border-blue-300 bg-white text-[#2563EB]"
                              : isError
                                ? "border-red-300 bg-white text-red-700"
                                : "border-purple-200 bg-purple-50 text-purple-700",
                        )}
                      >
                        {isProcessing ? (
                          <Loader2 className="h-5 w-5 animate-spin" />
                        ) : isCompleted ? (
                          <CheckCircle2 className="h-5 w-5" />
                        ) : isError ? (
                          <AlertCircle className="h-5 w-5" />
                        ) : (
                          <StageIcon className="h-5 w-5" />
                        )}
                      </div>
                      <span className="text-sm font-bold uppercase tracking-wide text-[#4B5563]">
                        Stage {idx + 1}
                      </span>
                    </div>
                    <span
                      className={cn(
                        "rounded-full border px-2.5 py-0.5 text-sm font-semibold shrink-0",
                        badgeStyle,
                      )}
                    >
                      {stateLabel}
                    </span>
                  </div>
                  <h3 className="text-lg font-bold text-[#111827] leading-snug">
                    {stage.title}
                  </h3>
                  <p className="mt-1 text-base text-[#374151] leading-snug">
                    {stage.description}
                  </p>
                </div>

                {idx < agentStages.length - 1 && (
                  <div
                    className="hidden lg:flex items-center justify-center shrink-0"
                    aria-hidden
                  >
                    <ArrowRight
                      className={cn(
                        "h-6 w-6",
                        isCompleted ? "text-emerald-600" : "text-[#9CA3AF]",
                      )}
                    />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {(() => {
        const activeProv = providersMeta?.find((p) => p.id === selectedProvider);
        if (!activeProv || activeProv.configured) return null;
        return (
          <div className="mb-4 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-base text-amber-900">
            <span className="font-bold">{activeProv.label}</span> is currently selected,
            but its API key is not configured in <code className="rounded bg-white px-1.5 py-0.5 border border-amber-300 text-[#111827]">backend/.env</code>.
            Requests using {activeProv.label} will return a configuration error until its API key is set,
            or switch providers above.
          </div>
        );
      })()}

      {/* Chat Messages Area */}
      <div className="w-full min-w-0 min-h-0">
        <GlassCard
          variant="default"
          padding="none"
          className="flex min-w-0 flex-col border-[#D1D5DB]"
        >
          {/* Toolbar */}
          {chatHistory.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-3 px-6 py-3.5 border-b border-[#D1D5DB] bg-[#F8FAFC]">
              <div className="min-w-0">
                <p className="text-lg font-bold text-[#111827] truncate">
                  {activeSessionName ?? fileName ?? "Current PDF"}
                </p>
                <p className="text-base text-[#374151] truncate">
                  {chatHistory.length} message
                  {chatHistory.length !== 1 ? "s" : ""}
                  {latestMetaLabel ? ` · ${latestMetaLabel}` : ""}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void handleOpenExportModal()}
                  icon={<Download className="w-4 h-4" />}
                >
                  Export Chat
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleClearToolbarChat}
                  icon={<Trash2 className="w-4 h-4" />}
                >
                  Clear
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleResetUpload}
                  icon={<RotateCcw className="w-4 h-4" />}
                >
                  New PDF
                </Button>
              </div>
            </div>
          )}

          {/* Messages scrollable area */}
          <div
            ref={messagesScrollRef}
            onScroll={handleMessagesScroll}
            className={cn(
              "p-6 sm:p-8 space-y-6 bg-white",
              chatHistory.length === 0 && !streamingAnswer
                ? "overflow-y-hidden"
                : "max-h-[min(42rem,66dvh)] overflow-y-auto",
            )}
          >
            {chatHistory.length === 0 && !streamingAnswer ? (
              <div className="flex flex-col items-center justify-center py-8 text-center">
                <div className="p-4 rounded-2xl bg-blue-50 border border-blue-200 mb-4">
                  <MessageSquare className="w-12 h-12 text-[#2563EB]" />
                </div>
                <h3 className="text-2xl font-bold text-[#111827] mb-2 tracking-tight">
                  {isLoaded
                    ? `Ready to chat with ${documents.length > 1 ? `your ${documents.length} documents` : "your document"}!`
                    : "No documents uploaded yet"}
                </h3>
                <p className="text-xl text-[#374151] max-w-3xl leading-relaxed">
                  {isLoaded
                    ? "Ask anything across your uploaded PDF and Word (.docx) files. The multi-agent pipeline retrieves context and cites each source document."
                    : "Upload one or more PDF or Word (.docx) documents above to start asking questions."}
                </p>
                {isLoaded && (
                  <div className="mt-6 flex flex-wrap justify-center gap-3 max-w-4xl">
                    {[
                      documents.length > 1
                        ? "Compare the main topics across all uploaded documents"
                        : "Summarize this document",
                      "What are the key points?",
                      "Explain the main findings and conclusions",
                      "List all important sections and topics covered",
                    ].map((suggestion) => (
                      <button
                        type="button"
                        key={suggestion}
                        onClick={() => handleSend(suggestion)}
                        className="px-5 py-2.5 rounded-xl bg-[#F8FAFC] border border-[#D1D5DB] text-lg font-medium text-[#111827] hover:bg-blue-50 hover:border-[#2563EB] hover:text-[#2563EB] transition-colors text-left"
                      >
                        {suggestion}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              chatHistory.map((entry: ChatEntry, index: number) => (
                <React.Fragment key={getChatEntryReactKey(entry, index)}>
                  {/* Render as user/assistant pair (or side-by-side comparison) */}
                  <ChatMessage
                    role="user"
                    content={entry.question}
                    timestamp={entry.timestamp}
                    index={index * 2}
                  />
                  {entry.comparison ? (
                    <ComparisonView
                      comparison={entry.comparison}
                      onRetryVisual={(p) =>
                        void retryVisualGeneration({ ...p, mode: visualMode })
                      }
                      retryingVisualIds={retryingVisualIds}
                    />
                  ) : (
                    <ChatMessage
                      role="assistant"
                      content={entry.answer}
                      timestamp={entry.timestamp}
                      index={index * 2 + 1}
                      isLatest={index === chatHistory.length - 1 && !isLoading}
                      sources={entry.sources}
                      modelUsed={entry.modelUsed}
                      providerUsed={entry.providerUsed}
                      fallbackUsed={entry.fallbackUsed}
                      fallbackReason={entry.fallbackReason}
                      pipelineUsed={entry.pipelineUsed}
                      commandUsed={entry.commandUsed}
                      intelligentTrace={entry.intelligentTrace}
                      visual={entry.visual}
                      retryingVisual={Boolean(
                        entry.requestId && retryingVisualIds[entry.requestId],
                      )}
                      onRetryVisual={
                        entry.requestId
                          ? () =>
                              void retryVisualGeneration({
                                requestId: entry.requestId!,
                                pipeline: entry.pipelineUsed ?? "existing",
                                finalAnswer: entry.answer,
                                citations: entry.sources,
                                mode: visualMode,
                              })
                          : undefined
                      }
                      status={entry.status}
                    />
                  )}
                </React.Fragment>
              ))
            )}

            {isLoading && (
              <TypingIndicator
                key="streaming-indicator"
                streamingText={streamingAnswer}
                statusText={pipelineStatus}
              />
            )}

            <div ref={messagesEndRef} />
          </div>

          {/* Chat error display with one-click retry */}
          {chatError && (
            <div className="px-6 pb-4">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-red-50 border border-red-300 px-4 py-3.5 text-red-900 text-lg leading-relaxed">
                <span className="min-w-0 flex-1 max-h-40 overflow-y-auto font-medium">
                  {chatError}
                </span>
                {lastFailedRequest && !isLoading && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={retryLastRequest}
                    className="shrink-0 border-red-400 bg-white text-red-800 hover:bg-red-100"
                    icon={<RotateCcw className="h-4 w-4" />}
                  >
                    Retry
                  </Button>
                )}
              </div>
            </div>
          )}

          {/* Input area — always available so slash commands (/explain, /new, /manage) work anytime */}
          <div className="w-full min-w-0 p-5 sm:p-6 border-t border-[#D1D5DB] bg-[#F8FAFC]">
            {isLoading && useStreaming && !compareMode ? (
              <div className="flex w-full justify-center">
                <Button
                  variant="destructive"
                  size="default"
                  onClick={cancelStream}
                  icon={<StopCircle className="w-5 h-5" />}
                >
                  Stop generating
                </Button>
              </div>
            ) : (
              <ChatInput
                onSend={handleSend}
                onCompare={handleCompare}
                disabled={false}
                isLoading={isLoading}
                commands={commands}
                recentCommands={recentCommands}
                injectedDraft={injectedDraft}
                onOpenCreateCommand={handleOpenCreateCommand}
                onOpenManageCommands={() => setCommandManagerOpen(true)}
                placeholder={
                  !isLoaded
                    ? "Upload a document above for Q&A, or type / for custom slash commands..."
                    : compareMode
                      ? "Type /command or a question to compare Existing vs Intelligent RAG..."
                      : selectedPipeline === "intelligent"
                        ? "Ask with Intelligent RAG, or type / for custom slash commands..."
                        : "Ask across your uploaded documents, or type / for slash commands..."
                }
              />
            )}
          </div>
        </GlassCard>
      </div>

      <ConfirmAlertDialog
        open={clearAllOpen}
        onOpenChange={setClearAllOpen}
        title="Clear all saved sessions?"
        description={
          <>
            This permanently deletes{" "}
            <strong className="text-[#111827]">{sessions.length}</strong> saved chat
            session{sessions.length === 1 ? "" : "s"} from IndexedDB in this
            browser. Exports on disk are not changed.
          </>
        }
        confirmLabel="Clear all"
        destructive
        onConfirm={handleClearAllConfirmed}
      />
      <ConfirmAlertDialog
        open={!!sessionToDelete}
        onOpenChange={(open) => {
          if (!open) setSessionToDelete(null);
        }}
        title="Delete this saved session?"
        description={
          sessionToDelete ? (
            <>
              Remove saved messages for{" "}
              <span className="font-semibold text-[#111827]">{sessionToDelete}</span>.
              It disappears from the saved list; the current chat view only
              changes if this PDF is the one you have open.
            </>
          ) : (
            ""
          )
        }
        confirmLabel="Delete"
        destructive
        onConfirm={async () => {
          const key = sessionToDelete;
          if (key) await handleDeleteSession(key);
        }}
      />

      <ExportChatModal
        open={exportModalOpen}
        onOpenChange={setExportModalOpen}
        entries={exportEntries.length > 0 ? exportEntries : chatHistory}
        conversationTitle={activeSessionName ?? fileName ?? ""}
        onConfirmExport={handleConfirmExport}
      />

      <CommandManager
        open={commandManagerOpen}
        onOpenChange={setCommandManagerOpen}
        commands={commands}
        summary={commandSummary}
        storageMode={commandStorageMode}
        isAuthenticated={isAuthenticated}
        user={authUser}
        activeDocumentNames={documents.map((d) => d.file_name)}
        onOpenCreate={() => handleOpenCreateCommand("")}
        onOpenEdit={handleOpenEditCommand}
        onOpenAuthDialog={() => setAuthDialogOpen(true)}
        onRunCommand={(cmd) => {
          if (cmd.action_type === "export_chat") {
            if (chatHistory.length > 0) {
              void handleOpenExportModal();
            } else {
              toast.message("Nothing to export yet", {
                description: "Ask a question first before exporting.",
              });
            }
            return;
          }
          setInjectedDraft((prev) => ({
            text: `${cmd.name} `,
            seq: (prev?.seq ?? 0) + 1,
          }));
        }}
        onToggleFavorite={toggleFavorite}
        onDuplicate={duplicateCommand}
        onDelete={deleteCommand}
        onPreview={previewCommand}
        onExportJson={exportCommands}
        onImportEntries={importCommands}
      />

      <CommandFormDialog
        open={commandFormOpen}
        onOpenChange={setCommandFormOpen}
        editingCommand={editingCommand}
        initialSuggestedName={suggestedCommandName}
        activeDocumentNames={documents.map((d) => d.file_name)}
        onCreate={async (req) => {
          const created = await createCommand(req);
          toast.success(`Saved ${created.name}`);
          return created;
        }}
        onUpdate={async (id, req) => {
          const updated = await updateCommand(id, req);
          toast.success(`Updated ${updated.name}`);
          return updated;
        }}
        onPreview={previewCommand}
      />

      <AuthCloudDialog
        open={authDialogOpen}
        onOpenChange={setAuthDialogOpen}
        supabaseConfigured={supabaseConfigured}
        supabaseConfigReason={supabaseConfigReason}
        isAuthenticated={isAuthenticated}
        user={authUser}
        guestImportCandidates={guestImportCandidates}
        onDismissGuestImport={dismissGuestImport}
        onImportGuestToCloud={importGuestCommandsToCloud}
        onLogin={login}
        onSignup={signup}
        onLogout={logout}
      />

      <VariablePromptDialog
        open={Boolean(pendingVarPrompt)}
        onOpenChange={(open) => {
          if (!open) setPendingVarPrompt(null);
        }}
        command={pendingVarPrompt?.command ?? null}
        missingVariables={pendingVarPrompt?.missingVariables ?? []}
        initialQuestionText={pendingVarPrompt?.argsText ?? ""}
        onSubmitVariables={(variables) => {
          if (!pendingVarPrompt) return;
          const target = pendingVarPrompt;
          setPendingVarPrompt(null);
          executePreparedMessage(
            target.mode,
            target.rawMessage,
            target.command,
            target.argsText,
            variables,
          );
        }}
      />
    </div>
  );
}
