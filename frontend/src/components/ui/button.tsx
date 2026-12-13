/**
 * Button Component with Ripple Effect
 *
 * A versatile button component featuring:
 * - Multiple variants (default, destructive, outline, secondary, ghost, link)
 * - Size options (default, sm, lg, icon)
 * - Ripple click effect animation
 * - Optional CTA shine wrapper for primary actions
 *
 * Usage:
 * <Button variant="default" size="lg" withRipple>Click Me</Button>
 * <Button variant="outline" withShine>CTA Button</Button>
 */

import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

// Button variant styles using class-variance-authority
const buttonVariants = cva(
  // Base styles applied to all buttons
  "inline-flex items-center justify-center gap-2.5 whitespace-nowrap rounded-xl text-lg font-semibold transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: {
        default:
          "bg-[#2563EB] text-white shadow-sm hover:bg-[#1D4ED8]",
        destructive:
          "bg-red-600 text-white shadow-sm hover:bg-red-700",
        outline:
          "border-2 border-[#D1D5DB] bg-white text-[#111827] hover:bg-gray-50 hover:border-[#9CA3AF]",
        secondary:
          "border border-[#D1D5DB] bg-[#F3F4F6] text-[#111827] hover:bg-[#E5E7EB]",
        ghost: "text-[#374151] hover:bg-gray-100 hover:text-[#111827]",
        link: "text-[#2563EB] underline-offset-4 hover:underline hover:text-[#1D4ED8]",
      },
      size: {
        default: "h-12 px-6 py-2.5 text-lg",
        sm: "h-10 px-4 text-base",
        lg: "h-14 px-8 text-xl",
        icon: "h-11 w-11",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
);

// Button props interface extending HTML button attributes
export interface ButtonProps
  extends
    React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  /** Enable ripple click effect */
  withRipple?: boolean;
  /** Enable CTA shine animation wrapper */
  withShine?: boolean;
  /** Custom icon to display before text */
  icon?: React.ReactNode;
  /** Render as child component (for Link wrapping) */
  asChild?: boolean;
}

/**
 * Creates a ripple effect at click position
 *
 * @param event - Mouse event from button click
 * @param button - Button element reference
 */
function createRipple(
  event: React.MouseEvent<HTMLButtonElement>,
  button: HTMLButtonElement,
): void {
  // Calculate ripple position relative to button
  const rect = button.getBoundingClientRect();
  const size = Math.max(rect.width, rect.height);
  const x = event.clientX - rect.left - size / 2;
  const y = event.clientY - rect.top - size / 2;

  // Create ripple element
  const ripple = document.createElement("span");
  ripple.style.width = ripple.style.height = `${size}px`;
  ripple.style.left = `${x}px`;
  ripple.style.top = `${y}px`;
  ripple.className = "ripple";

  // Add to button and remove after animation
  button.appendChild(ripple);
  ripple.addEventListener("animationend", () => {
    ripple.remove();
  });
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      className,
      variant,
      size,
      withRipple = true,
      withShine = false,
      icon,
      children,
      onClick,
      asChild = false,
      ...props
    },
    ref,
  ) => {
    // Handle click with optional ripple effect
    const handleClick = (event: React.MouseEvent<HTMLButtonElement>) => {
      if (withRipple && !asChild) {
        createRipple(event, event.currentTarget);
      }
      onClick?.(event);
    };

    const buttonClasses = cn(
      buttonVariants({ variant, size }),
      withRipple && !asChild && "ripple-container",
      withShine && variant === "default" && "cta-shine-button",
      className,
    );

    // If asChild, render children with button styles
    if (asChild && React.isValidElement(children)) {
      return React.cloneElement(
        children as React.ReactElement<{ className?: string }>,
        {
          className: cn(
            buttonClasses,
            (children as React.ReactElement<{ className?: string }>).props
              .className,
          ),
        },
      );
    }

    // Base button element
    const buttonElement = (
      <button
        className={buttonClasses}
        ref={ref}
        onClick={handleClick}
        {...props}
      >
        {icon && <span className="shrink-0">{icon}</span>}
        {children}
      </button>
    );

    // Wrap with shine effect if enabled
    if (withShine && variant === "default") {
      return <div className="cta-shine-wrap">{buttonElement}</div>;
    }

    return buttonElement;
  },
);

Button.displayName = "Button";

export { Button, buttonVariants };
