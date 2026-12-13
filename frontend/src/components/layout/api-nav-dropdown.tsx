/**
 * Desktop "API" nav dropdown — OpenAPI docs (new tab) + in-app API Status.
 */

import { Link, useLocation } from "react-router-dom";
import { BookOpen, ChevronDown, LineChart, ExternalLink } from "lucide-react";
import { cn } from "@/lib/utils";
import { joinApiUrl } from "@/lib/constants";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

export function ApiNavDropdown({ className }: { className?: string }) {
  const location = useLocation();
  const docsUrl = joinApiUrl("/docs");
  const onApiStatus = location.pathname === "/api-status";

  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className={cn(
            "group flex items-center gap-1.5 text-lg font-medium text-[#374151] hover:text-[#111827] hover:bg-gray-100 transition-colors outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] rounded-xl px-3.5 py-2 whitespace-nowrap",
            onApiStatus && "bg-blue-50 text-[#2563EB] font-semibold border border-blue-200",
            className,
          )}
        >
          API Details
          <ChevronDown className="h-5 w-5 shrink-0 transition-transform duration-200 ease-out group-data-[state=open]:rotate-180" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="start"
        className="w-56 max-h-none overflow-visible"
        onCloseAutoFocus={(e) => e.preventDefault()}
      >
        <DropdownMenuItem
          className="gap-2.5 cursor-pointer text-base"
          onSelect={(e) => {
            e.preventDefault();
            window.open(docsUrl, "_blank", "noopener,noreferrer");
          }}
        >
          <BookOpen className="h-5 w-5 text-[#2563EB]" />
          <span className="flex-1">API Docs</span>
          <ExternalLink className="h-4 w-4 text-[#4B5563]" />
        </DropdownMenuItem>
        <DropdownMenuItem asChild className="cursor-pointer gap-2.5 text-base">
          <Link to="/api-status" className="flex w-full items-center gap-2.5">
            <LineChart className="h-5 w-5 text-emerald-600" />
            API Status
          </Link>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
