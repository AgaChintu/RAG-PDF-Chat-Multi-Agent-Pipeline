/**
 * Header Component
 *
 * Main navigation header with logo, navigation links, mobile menu,
 * and live backend health indicator.
 *
 * ``useHealth`` drives the colored dot — purely UX, not security gating.
 */

import * as React from "react";
import { Link, useLocation } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import {
  Menu,
  X,
  FileText,
  MessageSquare,
  Info,
  BookOpen,
  LineChart,
  ExternalLink,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { NAV_LINKS, joinApiUrl } from "@/lib/constants";
import { useHealth } from "@/hooks/use-health";
import { ApiNavDropdown } from "@/components/layout/api-nav-dropdown";

export function Header() {
  const [isMenuOpen, setIsMenuOpen] = React.useState(false);
  const location = useLocation();
  const { status } = useHealth();

  React.useEffect(() => {
    // Close mobile drawer on route change so navigation always lands cleanly.
    setIsMenuOpen(false);
  }, [location.pathname]);

  const healthColor =
    status === "connected"
      ? "bg-emerald-600"
      : status === "disconnected"
        ? "bg-red-600"
        : "bg-amber-500 animate-pulse";

  return (
    <motion.header
      initial={{ y: -24, opacity: 0 }}
      animate={{ y: 0, opacity: 1 }}
      transition={{ duration: 0.35, ease: "easeOut" }}
      className="sticky top-0 z-50 bg-white/95 backdrop-blur-md border-b border-[#D1D5DB] shadow-xs"
    >
      <div className="max-w-10xl mx-auto px-4 sm:px-6 lg:px-10">
        <nav className="flex items-center justify-between h-20">
          {/* Logo */}
          <Link to="/" className="flex items-center gap-3.5 group shrink-0">
            <img
              src="/logo.svg"
              alt="RAG PDF Chat"
              className="h-10 w-10 sm:h-11 sm:w-11"
            />
            <span className="text-xl sm:text-2xl font-bold text-[#111827] group-hover:text-[#2563EB] transition-colors">
              RAG PDF Chat
            </span>
          </Link>

          {/* Desktop Navigation */}
          <div className="hidden md:flex items-center gap-5 lg:gap-7">
            {NAV_LINKS.map((link) => {
              const isActive = location.pathname === link.href;
              const iconMap: Record<string, typeof FileText> = {
                "/": FileText,
                "/chat": MessageSquare,
                "/about": Info,
              };
              const Icon = iconMap[link.href] ?? FileText;

              return (
                <Link
                  key={link.href}
                  to={link.href}
                  className={cn(
                    "flex items-center gap-2 px-3.5 py-2 rounded-xl text-lg font-medium transition-colors whitespace-nowrap",
                    isActive
                      ? "bg-blue-50 text-[#2563EB] font-semibold border border-blue-200"
                      : "text-[#374151] hover:text-[#111827] hover:bg-gray-100",
                  )}
                >
                  <Icon className="w-5 h-5" />
                  {link.label}
                </Link>
              );
            })}

            <ApiNavDropdown />

            {/* Health badge */}
            <div
              className="flex items-center gap-2 px-3 py-1.5 rounded-full border border-[#D1D5DB] bg-[#F8FAFC]"
              title={`Backend: ${status}`}
            >
              <span className={cn("w-2.5 h-2.5 rounded-full shrink-0", healthColor)} />
              <span className="hidden lg:inline text-base font-medium text-[#374151] whitespace-nowrap">
                {status === "connected"
                  ? "API Online"
                  : status === "disconnected"
                    ? "API Offline"
                    : "Checking"}
              </span>
            </div>

            <Button variant="default" size="default" asChild>
              <Link to="/chat">Start Chatting</Link>
            </Button>
          </div>

          {/* Mobile Menu Button */}
          <button
            className="md:hidden p-2.5 text-[#111827] hover:bg-gray-100 rounded-xl border border-[#D1D5DB] transition-colors"
            onClick={() => setIsMenuOpen(!isMenuOpen)}
            aria-label={isMenuOpen ? "Close menu" : "Open menu"}
          >
            {isMenuOpen ? (
              <X className="w-7 h-7" />
            ) : (
              <Menu className="w-7 h-7" />
            )}
          </button>
        </nav>
      </div>

      {/* Mobile Menu */}
      <AnimatePresence>
        {isMenuOpen && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.25 }}
            className="md:hidden bg-white border-b border-[#D1D5DB] shadow-md"
          >
            <div className="px-4 py-4 space-y-2.5">
              {NAV_LINKS.map((link) => {
                const isActive = location.pathname === link.href;
                const mobileIconMap: Record<string, typeof FileText> = {
                  "/": FileText,
                  "/chat": MessageSquare,
                  "/about": Info,
                };
                const Icon = mobileIconMap[link.href] ?? FileText;

                return (
                  <Link
                    key={link.href}
                    to={link.href}
                    className={cn(
                      "flex items-center gap-3 px-4 py-3 rounded-xl text-lg font-medium transition-colors",
                      isActive
                        ? "bg-blue-50 text-[#2563EB] font-semibold border border-blue-200"
                        : "text-[#374151] hover:bg-gray-100 hover:text-[#111827]",
                    )}
                  >
                    <Icon className="w-5 h-5" />
                    {link.label}
                  </Link>
                );
              })}

              <div className="px-4 pt-2 pb-1 text-sm font-semibold uppercase tracking-wide text-[#4B5563]">
                API
              </div>
              <a
                href={joinApiUrl("/docs")}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center gap-3 px-4 py-3 rounded-xl text-lg font-medium text-[#374151] hover:bg-gray-100 hover:text-[#111827]"
              >
                <BookOpen className="w-5 h-5 text-[#2563EB]" />
                API Docs
                <ExternalLink className="w-4 h-4 ml-auto text-[#4B5563]" />
              </a>
              <Link
                to="/api-status"
                className={cn(
                  "flex items-center gap-3 px-4 py-3 rounded-xl text-lg font-medium transition-colors",
                  location.pathname === "/api-status"
                    ? "bg-blue-50 text-[#2563EB] font-semibold border border-blue-200"
                    : "text-[#374151] hover:bg-gray-100 hover:text-[#111827]",
                )}
              >
                <LineChart className="w-5 h-5 text-emerald-600" />
                API Status
              </Link>

              {/* Health status in mobile menu */}
              <div className="flex items-center gap-2.5 px-4 py-2">
                <span className={cn("w-2.5 h-2.5 rounded-full", healthColor)} />
                <span className="text-base font-medium text-[#374151]">
                  Backend{" "}
                  {status === "connected"
                    ? "online"
                    : status === "disconnected"
                      ? "offline"
                      : "checking..."}
                </span>
              </div>

              <div className="pt-3 border-t border-[#D1D5DB]">
                <Button variant="default" className="w-full" asChild>
                  <Link to="/chat">Start Chatting</Link>
                </Button>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.header>
  );
}
