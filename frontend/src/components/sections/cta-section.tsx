/**
 * CTASection Component
 *
 * Call-to-action with: glass card + outer glow, shell ease-in-out fade,
 * staggered line fades, CTA button (sparkles + ripple + shine-debug like hero).
 */

import * as React from "react";
import { useNavigate } from "react-router-dom";
import { motion, useInView } from "framer-motion";
import { ArrowRight, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassCard, GlassCardContent } from "@/components/ui/glass-card";
import { SectionWrapper } from "@/components/layout/page-wrapper";

const ctaCardShellVariants = {
  hidden: { opacity: 1 },
  visible: {
    opacity: 1,
    transition: {
      duration: 0.35,
    },
  },
};

const ctaContentStaggerVariants = {
  hidden: {},
  visible: {
    transition: {
      delayChildren: 0.05,
      staggerChildren: 0.05,
    },
  },
};

const ctaLineFadeVariants = {
  hidden: { opacity: 1 },
  visible: {
    opacity: 1,
    transition: {
      duration: 0.3,
    },
  },
};

/** One stagger slot in the main column, then three trust lines one by one */
const trustRowStaggerVariants = {
  hidden: {},
  visible: {
    transition: {
      staggerChildren: 0.11,
      delayChildren: 0.04,
    },
  },
};

const trustItems: { label: string; className: string }[] = [
  {
    label: "No signup required",
    className:
      "rounded-full border border-blue-200 bg-blue-50 px-5 py-2 text-[#111827] font-semibold",
  },
  {
    label: "100% open source",
    className:
      "rounded-full border border-purple-200 bg-purple-50 px-5 py-2 text-[#111827] font-semibold",
  },
  {
    label: "Your data stays private",
    className:
      "rounded-full border border-emerald-200 bg-emerald-50 px-5 py-2 text-[#111827] font-semibold",
  },
];

export function CTASection() {
  const navigate = useNavigate();
  const rootRef = React.useRef<HTMLDivElement | null>(null);
  const isInView = useInView(rootRef, {
    once: true,
    amount: 0.1,
  });

  return (
    <SectionWrapper id="cta">
      <div ref={rootRef} className="mx-auto max-w-5xl">
        <motion.div
          variants={ctaCardShellVariants}
          initial="hidden"
          animate={isInView ? "visible" : "hidden"}
        >
          <GlassCard
            variant="default"
            radius="lg"
            padding="lg"
            className="border-[#D1D5DB] bg-[#F8FAFC]"
          >
            <GlassCardContent className="text-center">
              <h2 className="sr-only">
                Start Chatting with Your Documents Today
              </h2>

              <motion.div
                variants={ctaContentStaggerVariants}
                initial="hidden"
                animate={isInView ? "visible" : "hidden"}
                className="flex flex-col items-center gap-6"
              >
                <motion.div
                  variants={ctaLineFadeVariants}
                  className="mb-1 inline-flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50 px-5 py-2 text-lg font-semibold text-[#1D4ED8]"
                >
                  <Sparkles className="h-5 w-5 shrink-0 text-[#2563EB]" />
                  Ready to get started?
                </motion.div>

                <div className="max-w-3xl space-y-1 text-balance">
                  <motion.span
                    variants={ctaLineFadeVariants}
                    className="heading-2 block text-[#111827]"
                  >
                    Start Chatting with Your
                  </motion.span>
                  <motion.span
                    variants={ctaLineFadeVariants}
                    className="heading-2 block text-[#2563EB]"
                  >
                    Documents Today
                  </motion.span>
                </div>

                <motion.p
                  variants={ctaLineFadeVariants}
                  className="body-large max-w-2xl text-pretty text-[#374151]"
                >
                  Upload your first PDF and experience the power of AI-driven
                  document analysis. No signup required.
                </motion.p>

                <motion.div variants={ctaLineFadeVariants} className="w-full">
                  <Button
                    size="lg"
                    variant="default"
                    icon={
                      <Sparkles className="h-5 w-5 shrink-0 text-white" />
                    }
                    className="group w-full sm:w-auto px-10 py-4 text-xl font-semibold rounded-xl"
                    onClick={() => navigate("/chat")}
                  >
                    Try It Now
                    <ArrowRight className="h-6 w-6 transition-transform duration-300 group-hover:translate-x-1" />
                  </Button>
                </motion.div>

                <motion.div
                  variants={trustRowStaggerVariants}
                  className="mt-1 flex w-full flex-wrap items-center justify-center gap-3 sm:gap-4"
                >
                  {trustItems.map((item) => (
                    <motion.span
                      key={item.label}
                      variants={ctaLineFadeVariants}
                      className={`inline-flex items-center gap-2 text-base ${item.className}`}
                    >
                      <span className="text-emerald-700 font-bold">&#10003;</span>
                      {item.label}
                    </motion.span>
                  ))}
                </motion.div>
              </motion.div>
            </GlassCardContent>
          </GlassCard>
        </motion.div>
      </div>
    </SectionWrapper>
  );
}
