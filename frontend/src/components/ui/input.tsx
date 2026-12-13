/**
 * Input Component
 *
 * A styled input field with glassmorphism design.
 *
 * Features:
 * - Focus ring animation
 * - Error state styling
 * - Optional icon prefix/suffix
 * - Disabled state
 *
 * Usage:
 * <Input placeholder="Enter text..." />
 * <Input error icon={<SearchIcon />} />
 */

import * as React from "react";
import { cn } from "@/lib/utils";

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  /** Show error state styling */
  error?: boolean;
  /** Icon to display at the start */
  startIcon?: React.ReactNode;
  /** Icon to display at the end */
  endIcon?: React.ReactNode;
  /** Wrapper className */
  wrapperClassName?: string;
}

const Input = React.forwardRef<HTMLInputElement, InputProps>(
  (
    {
      className,
      type = "text",
      error,
      startIcon,
      endIcon,
      wrapperClassName,
      disabled,
      ...props
    },
    ref,
  ) => {
    // If icons are provided, wrap input with container
    if (startIcon || endIcon) {
      return (
        <div className={cn("relative flex items-center", wrapperClassName)}>
          {startIcon && (
            <span className="absolute left-3.5 text-[#4B5563] pointer-events-none">
              {startIcon}
            </span>
          )}
          <input
            type={type}
            className={cn(
              // Base styles
              "flex h-12 w-full rounded-xl border bg-white px-4 py-2.5 text-lg text-[#111827] placeholder:text-[#6B7280]",
              // Focus styles
              "focus:outline-none focus:ring-2 focus:ring-[#2563EB]/25 focus:border-[#2563EB]",
              // Transition
              "transition-all duration-200",
              // Disabled styles
              "disabled:cursor-not-allowed disabled:opacity-50",
              // Error styles
              error
                ? "border-red-500 focus:ring-red-500/25 focus:border-red-500"
                : "border-[#D1D5DB]",
              // Icon padding
              startIcon && "pl-11",
              endIcon && "pr-11",
              className,
            )}
            ref={ref}
            disabled={disabled}
            {...props}
          />
          {endIcon && (
            <span className="absolute right-3.5 text-[#4B5563] pointer-events-none">
              {endIcon}
            </span>
          )}
        </div>
      );
    }

    // Simple input without icons
    return (
      <input
        type={type}
        className={cn(
          // Base styles
          "flex h-12 w-full rounded-xl border bg-white px-4 py-2.5 text-lg text-[#111827] placeholder:text-[#6B7280]",
          // Focus styles
          "focus:outline-none focus:ring-2 focus:ring-[#2563EB]/25 focus:border-[#2563EB]",
          // Transition
          "transition-all duration-200",
          // Disabled styles
          "disabled:cursor-not-allowed disabled:opacity-50",
          // Error styles
          error
            ? "border-red-500 focus:ring-red-500/25 focus:border-red-500"
            : "border-[#D1D5DB]",
          className,
        )}
        ref={ref}
        disabled={disabled}
        {...props}
      />
    );
  },
);

Input.displayName = "Input";

export { Input };
