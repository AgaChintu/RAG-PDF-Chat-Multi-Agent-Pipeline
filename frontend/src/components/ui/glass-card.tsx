/**
 * GlassCard Component
 *
 * A glassmorphism-styled card component with backdrop blur effect.
 * Perfect for creating modern, translucent UI elements.
 *
 * Features:
 * - Backdrop blur effect
 * - Multiple variants (default, hover, glow)
 * - Customizable padding and border radius
 * - Optional header and footer sections
 *
 * Usage:
 * <GlassCard variant="hover">
 *   <GlassCardHeader>Title</GlassCardHeader>
 *   <GlassCardContent>Content here</GlassCardContent>
 * </GlassCard>
 */

import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

// Outer shell: shadow and border must not sit on the same layer as overflow-hidden
// (that clips box-shadow). Inner layer keeps blur + rounded clip.
const glassCardShellVariants = cva("relative border border-[#D1D5DB] bg-white", {
  variants: {
    variant: {
      default: "shadow-sm",
      hover:
        "shadow-sm transition-all duration-200 hover:border-blue-300 hover:shadow-md",
      glow: "shadow-md border-blue-300",
      outline: "bg-white border-2 border-[#D1D5DB]",
    },
    radius: {
      default: "rounded-2xl",
      sm: "rounded-xl",
      lg: "rounded-3xl",
      full: "rounded-full",
    },
  },
  defaultVariants: {
    variant: "default",
    radius: "default",
  },
});

const glassCardInnerVariants = cva(
  "h-full min-h-0 w-full bg-white overflow-hidden",
  {
    variants: {
      radius: {
        default: "rounded-[20px]",
        sm: "rounded-xl",
        lg: "rounded-[28px]",
        full: "rounded-full",
      },
      padding: {
        none: "p-0",
        sm: "p-4",
        default: "p-4 sm:p-6",
        lg: "p-8",
      },
    },
    defaultVariants: {
      radius: "default",
      padding: "default",
    },
  },
);

export interface GlassCardProps
  extends
    React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof glassCardShellVariants>,
    VariantProps<typeof glassCardInnerVariants> {}

const GlassCard = React.forwardRef<HTMLDivElement, GlassCardProps>(
  ({ className, variant, radius, padding, children, ...props }, ref) => (
    <div
      ref={ref}
      className={cn(glassCardShellVariants({ variant, radius }), className)}
      {...props}
    >
      <div className={glassCardInnerVariants({ radius, padding })}>
        {children}
      </div>
    </div>
  ),
);
GlassCard.displayName = "GlassCard";

/**
 * GlassCardHeader Component
 */
const GlassCardHeader = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement>
>(({ className, ...props }, ref) => (
  <div
    ref={ref}
    className={cn("flex flex-col space-y-1.5 pb-4", className)}
    {...props}
  />
));
GlassCardHeader.displayName = "GlassCardHeader";

/**
 * GlassCardTitle Component
 */
const GlassCardTitle = React.forwardRef<
  HTMLParagraphElement,
  React.HTMLAttributes<HTMLHeadingElement>
>(({ className, ...props }, ref) => (
  <h3
    ref={ref}
    className={cn(
      "text-2xl font-bold leading-snug tracking-tight text-[#111827]",
      className,
    )}
    {...props}
  />
));
GlassCardTitle.displayName = "GlassCardTitle";

/**
 * GlassCardDescription Component
 */
const GlassCardDescription = React.forwardRef<
  HTMLParagraphElement,
  React.HTMLAttributes<HTMLParagraphElement>
>(({ className, ...props }, ref) => (
  <p ref={ref} className={cn("text-lg text-[#374151] leading-relaxed", className)} {...props} />
));
GlassCardDescription.displayName = "GlassCardDescription";

/**
 * GlassCardContent Component
 */
const GlassCardContent = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement>
>(({ className, ...props }, ref) => (
  <div ref={ref} className={cn("text-[#111827]", className)} {...props} />
));
GlassCardContent.displayName = "GlassCardContent";

/**
 * GlassCardFooter Component
 */
const GlassCardFooter = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement>
>(({ className, ...props }, ref) => (
  <div
    ref={ref}
    className={cn("flex items-center pt-4 border-t border-[#D1D5DB]", className)}
    {...props}
  />
));
GlassCardFooter.displayName = "GlassCardFooter";

export {
  GlassCard,
  GlassCardHeader,
  GlassCardTitle,
  GlassCardDescription,
  GlassCardContent,
  GlassCardFooter,
  glassCardShellVariants,
  glassCardInnerVariants,
};
