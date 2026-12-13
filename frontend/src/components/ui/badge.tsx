/**
 * Badge Component
 *
 * A small label component for displaying status, tags, or categories.
 *
 * Features:
 * - Multiple color variants
 * - Optional icon support
 * - Animated entrance option
 *
 * Usage:
 * <Badge variant="success">Active</Badge>
 * <Badge variant="warning" icon={<AlertIcon />}>Warning</Badge>
 */

import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

// Badge variant styles
const badgeVariants = cva(
  // Base styles
  "inline-flex items-center gap-1.5 rounded-full px-3.5 py-1 text-base font-semibold transition-colors",
  {
    variants: {
      variant: {
        default: "bg-blue-50 text-[#1D4ED8] border border-blue-200",
        secondary: "bg-gray-100 text-[#374151] border border-[#D1D5DB]",
        success:
          "bg-emerald-50 text-emerald-800 border border-emerald-200",
        warning: "bg-amber-50 text-amber-800 border border-amber-200",
        destructive: "bg-red-50 text-red-800 border border-red-200",
        outline: "bg-white text-[#111827] border border-[#D1D5DB]",
        info: "bg-sky-50 text-sky-800 border border-sky-200",
      },
      size: {
        default: "px-3.5 py-1 text-base",
        sm: "px-3 py-0.5 text-sm",
        lg: "px-4 py-1.5 text-lg",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
);

export interface BadgeProps
  extends
    React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof badgeVariants> {
  /** Optional icon to display before text */
  icon?: React.ReactNode;
  /** Whether to show with pulse animation */
  pulse?: boolean;
}

const Badge = React.forwardRef<HTMLDivElement, BadgeProps>(
  ({ className, variant, size, icon, pulse, children, ...props }, ref) => {
    return (
      <div
        ref={ref}
        className={cn(
          badgeVariants({ variant, size }),
          pulse && "animate-pulse",
          className,
        )}
        {...props}
      >
        {icon && <span className="shrink-0">{icon}</span>}
        {children}
      </div>
    );
  },
);

Badge.displayName = "Badge";

export { Badge, badgeVariants };
