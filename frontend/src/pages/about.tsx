/**
 * About Page
 *
 * Detailed information about the project architecture, the multi-agent
 * pipeline, and the technologies used.
 *
 * Mostly static educational JSX — good place for readers to understand design decisions.
 */

import * as React from "react";
import { motion, useInView } from "framer-motion";
import {
  GitBranch,
  Layers,
  Shield,
  Cpu,
  Database,
  Globe,
  Code2,
  BookOpen,
} from "lucide-react";
import { PageWrapper, SectionWrapper } from "@/components/layout/page-wrapper";
import { CTASection } from "@/components/sections";
import { GlassCard, GlassCardContent } from "@/components/ui/glass-card";
import { Badge } from "@/components/ui/badge";
import { APP_CONFIG, SOCIAL_LINKS } from "@/lib/constants";

const architectureHighlights = [
  {
    icon: Layers,
    title: "7-Agent Pipeline",
    description:
      "Every question flows through Extractor, Analyzer, Preprocessor, Optimizer, Synthesizer, Validator, and Assembler agents for production-grade reliability.",
  },
  {
    icon: Globe,
    title: "Multi-Provider Fallback",
    description:
      "Automatically switches between OpenRouter, Groq, and OpenAI when a provider is unavailable, ensuring maximum uptime.",
  },
  {
    icon: Database,
    title: "FAISS Vector Store",
    description:
      "Facebook AI Similarity Search enables sub-millisecond retrieval across millions of document chunks.",
  },
  {
    icon: Shield,
    title: "Validation Layer",
    description:
      "The Validator agent checks every generated answer for length, coherence, and uncertainty before it reaches the user.",
  },
  {
    icon: Code2,
    title: "TypeScript + FastAPI",
    description:
      "End-to-end type safety from the React frontend through Pydantic models in the Python backend.",
  },
  {
    icon: Cpu,
    title: "Docker Ready",
    description:
      "Production Dockerfile with non-root user, health checks, and layer-cached dependency installation.",
  },
];

const highlightIconGradients = [
  "from-blue-500 to-cyan-500",
  "from-violet-500 to-purple-500",
  "from-emerald-500 to-teal-500",
  "from-amber-500 to-orange-500",
  "from-pink-500 to-rose-500",
  "from-sky-500 to-indigo-500",
];

const aboutShellReveal = {
  hidden: { opacity: 1 },
  visible: {
    opacity: 1,
    transition: {
      duration: 0.35,
    },
  },
};

const aboutHeaderStagger = {
  hidden: {},
  visible: {
    transition: {
      delayChildren: 0.04,
      staggerChildren: 0.04,
    },
  },
};

const aboutLineFade = {
  hidden: { opacity: 1 },
  visible: {
    opacity: 1,
    transition: {
      duration: 0.3,
    },
  },
};

const highlightCardVariants = {
  hidden: (index: number) => ({
    opacity: 1,
    y: 18,
    transition: {
      duration: 0.38,
      delay: index * 0.06,
      ease: [0.22, 1, 0.36, 1],
    },
  }),
  visible: (index: number) => ({
    opacity: 1,
    y: 0,
    transition: {
      duration: 0.62,
      delay: index * 0.1,
      ease: [0.22, 1, 0.36, 1],
    },
  }),
};

const highlightContentStagger = {
  hidden: {},
  visible: {
    transition: {
      staggerChildren: 0.08,
      delayChildren: 0.12,
    },
  },
};

const highlightRowReveal = {
  hidden: {
    opacity: 1,
    x: 0,
    y: 6,
  },
  visible: {
    opacity: 1,
    x: 0,
    y: 0,
    transition: {
      duration: 0.35,
      ease: [0.22, 1, 0.36, 1],
    },
  },
};

function ArchitectureCard({
  item,
  index,
}: {
  item: (typeof architectureHighlights)[number];
  index: number;
}) {
  const cardRef = React.useRef<HTMLDivElement | null>(null);
  const isInView = useInView(cardRef, {
    once: true,
    amount: 0.1,
  });

  const iconGradient =
    highlightIconGradients[index % highlightIconGradients.length];

  return (
    <motion.div
      ref={cardRef}
      custom={index}
      variants={highlightCardVariants}
      initial="hidden"
      animate={isInView ? "visible" : "hidden"}
      className="min-w-0"
    >
      <GlassCard variant="hover" padding="lg" className="h-full">
        <GlassCardContent>
          <motion.div
            variants={highlightContentStagger}
            initial="hidden"
            animate={isInView ? "visible" : "hidden"}
          >
            <motion.div
              variants={highlightRowReveal}
              className="mb-5 w-fit"
              whileHover={{ scale: 1.06 }}
              transition={{ type: "spring", stiffness: 320 }}
            >
              <div
                className={`w-13 h-13 p-3 rounded-xl bg-gradient-to-br ${iconGradient} flex items-center justify-center shadow-sm`}
              >
                <item.icon className="w-7 h-7 text-white" />
              </div>
            </motion.div>

            <motion.h3
              variants={highlightRowReveal}
              className="heading-3 mb-2 text-[#111827]"
            >
              {item.title}
            </motion.h3>
            <motion.p
              variants={highlightRowReveal}
              className="text-lg leading-relaxed text-[#374151]"
            >
              {item.description}
            </motion.p>
          </motion.div>
        </GlassCardContent>
      </GlassCard>
    </motion.div>
  );
}

export function AboutPage() {
  const headerRef = React.useRef<HTMLDivElement | null>(null);
  const sourceRef = React.useRef<HTMLDivElement | null>(null);

  const headerInView = useInView(headerRef, {
    once: true,
    amount: 0.1,
  });
  const sourceInView = useInView(sourceRef, {
    once: true,
    amount: 0.1,
  });

  return (
    <PageWrapper showBackground showFooter className="w-full overflow-x-clip">
      <SectionWrapper>
        {/* Header */}
        <div ref={headerRef} className="mx-auto mb-12 max-w-5xl">
          <motion.div
            variants={aboutShellReveal}
            initial="hidden"
            animate={headerInView ? "visible" : "hidden"}
          >
            <GlassCard
              variant="default"
              radius="lg"
              padding="lg"
              className="border-[#D1D5DB] bg-[#F8FAFC] text-center"
            >
              <GlassCardContent>
                <motion.div
                  variants={aboutHeaderStagger}
                  initial="hidden"
                  animate={headerInView ? "visible" : "hidden"}
                  className="flex flex-col items-center"
                >
                  <motion.div variants={aboutLineFade}>
                    <Badge
                      variant="default"
                      size="lg"
                      className="mb-4"
                      icon={<BookOpen className="w-4 h-4" />}
                    >
                      Project Deep Dive
                    </Badge>
                  </motion.div>
                  <motion.h1
                    variants={aboutLineFade}
                    className="heading-1 mb-5 text-[#111827]"
                  >
                    About{" "}
                    <span className="text-[#2563EB]">{APP_CONFIG.name}</span>
                  </motion.h1>
                  <motion.p
                    variants={aboutLineFade}
                    className="body-large mx-auto max-w-3xl text-[#374151]"
                  >
                    An open-source showcase of Retrieval Augmented Generation
                    built with a real-world multi-agent pipeline, dual-provider
                    switching, and automatic visual generation.
                  </motion.p>
                </motion.div>
              </GlassCardContent>
            </GlassCard>
          </motion.div>
        </div>

        {/* Architecture Highlights */}
        <div className="mb-12 grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
          {architectureHighlights.map((item, index) => (
            <ArchitectureCard key={item.title} item={item} index={index} />
          ))}
        </div>

        {/* Source link */}
        <div ref={sourceRef} className="mx-auto max-w-4xl">
          <motion.div
            variants={aboutShellReveal}
            initial="hidden"
            animate={sourceInView ? "visible" : "hidden"}
          >
            <GlassCard
              variant="default"
              radius="lg"
              padding="lg"
              className="border-[#D1D5DB] bg-white text-center"
            >
              <GlassCardContent>
                <motion.div
                  variants={aboutHeaderStagger}
                  initial="hidden"
                  animate={sourceInView ? "visible" : "hidden"}
                >
                  <motion.div variants={aboutLineFade}>
                    <GitBranch className="mx-auto mb-4 h-10 w-10 text-[#2563EB]" />
                  </motion.div>
                  <motion.h2
                    variants={aboutLineFade}
                    className="heading-2 mb-3 text-[#111827]"
                  >
                    Open Source
                  </motion.h2>
                  <motion.p
                    variants={aboutLineFade}
                    className="mx-auto mb-6 max-w-xl text-xl text-[#374151]"
                  >
                    Explore the full source code, file an issue, or contribute
                    on GitHub.
                  </motion.p>
                  <motion.a
                    variants={aboutLineFade}
                    href={SOCIAL_LINKS.github}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-2.5 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] px-7 py-3.5 text-lg font-semibold text-white shadow-sm transition-colors"
                  >
                    <GitBranch className="w-5 h-5" />
                    View on GitHub
                  </motion.a>
                </motion.div>
              </GlassCardContent>
            </GlassCard>
          </motion.div>
        </div>
      </SectionWrapper>

      <CTASection />
    </PageWrapper>
  );
}

export default AboutPage;
