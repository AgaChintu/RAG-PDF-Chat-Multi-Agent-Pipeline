/**
 * App Component
 *
 * Root application component that sets up:
 * - Sentry ErrorBoundary for crash reporting
 * - React Router for navigation
 * - Global providers (ChatProvider)
 * - Route definitions
 *
 * Route map: ``/`` marketing shell, ``/chat`` interactive RAG UI, ``/about`` deeper copy.
 * Unknown paths fall back to Home (SPA-friendly).
 */

import { BrowserRouter, Routes, Route } from "react-router-dom";
import { AnimatePresence } from "framer-motion";
import { Sentry } from "@/lib/sentry";
import { ChatProvider } from "@/context/chat-context";
import { ScrollToTop } from "@/components/layout/scroll-to-top";
import { HomePage } from "@/pages/home";
import { ChatPage } from "@/pages/chat";
import { AboutPage } from "@/pages/about";
import { ApiStatusPage } from "@/pages/api-status";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";

function AppFallback() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-white text-[#111827]">
      <div className="text-center max-w-lg px-8 py-10 bg-white border border-[#D1D5DB] rounded-2xl shadow-sm">
        <h1 className="text-3xl font-bold mb-4 text-[#111827]">Something went wrong</h1>
        <p className="text-xl text-[#374151] mb-8 leading-relaxed">
          An unexpected error occurred. The issue has been reported
          automatically.
        </p>
        <button
          onClick={() => window.location.reload()}
          className="px-8 py-3.5 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-lg font-semibold transition-colors"
        >
          Reload page
        </button>
      </div>
    </div>
  );
}

function App() {
  return (
    <Sentry.ErrorBoundary fallback={<AppFallback />} showDialog>
      <BrowserRouter>
        <TooltipProvider delayDuration={350}>
          <Toaster />
          <ScrollToTop />
          <ChatProvider>
            <AnimatePresence mode="wait">
              <Routes>
                <Route path="/" element={<HomePage />} />
                <Route path="/chat" element={<ChatPage />} />
                <Route path="/about" element={<AboutPage />} />
                <Route path="/api-status" element={<ApiStatusPage />} />
                <Route path="*" element={<HomePage />} />
              </Routes>
            </AnimatePresence>
          </ChatProvider>
        </TooltipProvider>
      </BrowserRouter>
    </Sentry.ErrorBoundary>
  );
}

export default App;
