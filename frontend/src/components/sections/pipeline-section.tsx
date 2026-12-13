/**
 * PipelineSection Component
 *
 * Visual representation of the 7-agent RAG pipeline architecture.
 * Shows each agent as a step with animated connectors.
 */

import * as React from "react";
import { motion, useInView } from "framer-motion";
import {
  Download,
  Filter,
  Sparkles,
  SlidersHorizontal,
  Brain,
  ShieldCheck,
  Package,
  ArrowDown,
  Workflow,
} from "lucide-react";
import { GlassCard, GlassCardContent } from "@/components/ui/glass-card";
import { Badge } from "@/components/ui/badge";
import { ScrollReveal } from "@/components/ui/scroll-reveal";
import { SectionWrapper } from "@/components/layout/page-wrapper";

const pipelineSteps = [
  {
    name: "Extractor",
    description:
      "Retrieves the most relevant document chunks from the FAISS vector store using similarity search.",
    icon: Download,
    color: "from-blue-500 to-cyan-500",
    badge: "Retrieval",
  },
  {
    name: "Analyzer",
    description:
      "Filters out low-quality and duplicate chunks; scores remaining chunks for relevance.",
    icon: Filter,
    color: "from-cyan-500 to-teal-500",
    badge: "Quality",
  },
  {
    name: "Preprocessor",
    description:
      "Normalizes unicode, collapses whitespace, and trims excessively long chunks for consistency.",
    icon: Sparkles,
    color: "from-teal-500 to-emerald-500",
    badge: "Clean",
  },
  {
    name: "Optimizer",
    description:
      "Reorders chunks by estimated relevance and trims context to fit the token budget.",
    icon: SlidersHorizontal,
    color: "from-emerald-500 to-green-500",
    badge: "Optimize",
  },
  {
    name: "Synthesizer",
    description:
      "Generates a comprehensive answer using the LLM based on optimized context and question.",
    icon: Brain,
    color: "from-purple-500 to-violet-500",
    badge: "Generate",
  },
  {
    name: "Validator",
    description:
      "Quality-checks the generated answer for length, coherence, and uncertainty markers.",
    icon: ShieldCheck,
    color: "from-violet-500 to-pink-500",
    badge: "Verify",
  },
  {
    name: "Assembler",
    description:
      "Packages the final answer with source citations, model metadata, and pipeline telemetry.",
    icon: Package,
    color: "from-pink-500 to-rose-500",
    badge: "Output",
  },
];

type PipelineStep = (typeof pipelineSteps)[number];

const pipelineRowReveal = {
  hidden: () => ({
    opacity: 1,
    x: 0,
    y: 8,
  }),
  visible: (index: number) => ({
    opacity: 1,
    x: 0,
    y: 0,
    transition: {
      duration: 0.35,
      delay: Math.min(index * 0.05, 0.25),
      ease: [0.22, 1, 0.36, 1],
    },
  }),
};

function PipelineStepRow({
  step,
  index,
  isLast,
}: {
  step: PipelineStep;
  index: number;
  isLast: boolean;
}) {
  const rowRef = React.useRef<HTMLDivElement | null>(null);
  const isInView = useInView(rowRef, {
    once: true,
    amount: 0.1,
  });

  return (
    <div ref={rowRef} className="relative flex items-start gap-4 sm:gap-6">
      {/* Step number + icon column */}
      <div className="flex flex-col items-center shrink-0 w-14 sm:w-16">
        <motion.div
          className={`w-14 h-14 rounded-2xl bg-gradient-to-br ${step.color} flex items-center justify-center shadow-sm`}
          whileHover={{ scale: 1.08 }}
          transition={{ type: "spring", stiffness: 300 }}
        >
          <step.icon className="w-7 h-7 text-white" />
        </motion.div>

        {!isLast && (
          <div className="flex flex-col items-center py-1">
            <div className="w-0.5 h-5 bg-[#2563EB]/40" />
            <ArrowDown className="w-5 h-5 text-[#2563EB]" />
            <div className="w-0.5 h-5 bg-[#2563EB]/40" />
          </div>
        )}
      </div>

      {/* Card */}
      <div className="flex-1 min-w-0">
        <motion.div
          custom={index}
          variants={pipelineRowReveal}
          initial="hidden"
          animate={isInView ? "visible" : "hidden"}
        >
          <GlassCard
            variant="hover"
            padding="default"
            className="h-full"
          >
            <GlassCardContent>
              <div className="flex flex-wrap items-center gap-3 mb-2">
                <span className="text-base font-mono font-bold text-[#2563EB]">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <h3 className="heading-3 text-[#111827]">
                  {step.name} Agent
                </h3>
                <Badge variant="default" size="sm">
                  {step.badge}
                </Badge>
              </div>
              <p className="text-xl text-[#374151] leading-relaxed">
                {step.description}
              </p>
            </GlassCardContent>
          </GlassCard>
        </motion.div>
      </div>
    </div>
  );
}

export function PipelineSection() {
  return (
    <SectionWrapper id="pipeline">
      <div className="text-center mb-10 md:mb-12">
        <ScrollReveal direction="up">
          <Badge
            variant="default"
            size="lg"
            className="mb-4"
            icon={<Workflow className="w-5 h-5" />}
          >
            Multi-Agent Architecture
          </Badge>
        </ScrollReveal>
        <ScrollReveal direction="up" delay={0.08}>
          <h2 className="heading-2 text-[#111827] mb-4">
            7-Agent <span className="text-[#2563EB]">RAG Pipeline</span>
          </h2>
        </ScrollReveal>
        <ScrollReveal direction="up" delay={0.14}>
          <p className="body-large max-w-3xl mx-auto text-[#374151]">
            Every question passes through a structured pipeline of specialized
            AI agents, each responsible for retrieval, context optimization,
            synthesis, or verification.
          </p>
        </ScrollReveal>
      </div>

      <div className="relative flex w-full max-w-5xl flex-col gap-4 mx-auto">
        {pipelineSteps.map((step, index) => {
          const isLast = index === pipelineSteps.length - 1;

          return (
            <PipelineStepRow
              key={step.name}
              step={step}
              index={index}
              isLast={isLast}
            />
          );
        })}
      </div>
    </SectionWrapper>
  );
}
