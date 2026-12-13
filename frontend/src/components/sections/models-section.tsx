/**
 * ModelsSection Component
 *
 * Multi-provider model support aligned with backend `AI_PROVIDERS` /
 * `PROVIDER_PRIORITY`. Cards use scroll-driven stagger (features-style).
 */

import * as React from "react";
import { motion, useInView } from "framer-motion";
import {
  Cpu,
  Globe,
  Zap,
  Sparkles,
  Library,
  RefreshCw,
  Server,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { GlassCard, GlassCardContent } from "@/components/ui/glass-card";
import { Badge } from "@/components/ui/badge";
import { ScrollReveal } from "@/components/ui/scroll-reveal";
import { SectionWrapper } from "@/components/layout/page-wrapper";

type ProviderBlock = {
  name: string;
  icon: LucideIcon;
  color: string;
  description: string;
  models: string[];
  badge: string;
};

/** Mirrors backend/app/config.py — display names for marketing UI */
const providers: ProviderBlock[] = [
  {
    name: "OpenRouter",
    icon: Globe,
    color: "from-blue-500 to-purple-500",
    description:
      "Primary free-tier gateway: :free models and the openrouter/free router via one OpenAI-compatible API.",
    models: [
      "Free Router",
      "GPT-OSS 20B :free",
      "Gemma 4 26B :free",
      "Nemotron 3 Nano :free",
      "Nemotron 3 Super :free",
    ],
    badge: "Primary",
  },
  {
    name: "Groq",
    icon: Zap,
    color: "from-amber-500 to-orange-500",
    description:
      "LPU-backed gpt-oss / Qwen fallbacks (replaces deprecated Llama IDs) when OpenRouter is slow or unavailable.",
    models: ["GPT-OSS 120B", "GPT-OSS 20B", "Qwen 3.6 27B"],
    badge: "Fast fallback",
  },
  {
    name: "Google Gemini",
    icon: Sparkles,
    color: "from-cyan-500 to-blue-600",
    description:
      "Native Gemini free-tier Flash family (2.5 Flash, Flash-Lite, rolling latest, and 2.0 Flash).",
    models: [
      "Gemini 2.5 Flash",
      "Gemini 2.5 Flash-Lite",
      "Gemini Flash (latest)",
      "Gemini 2.0 Flash",
    ],
    badge: "Fallback",
  },
  {
    name: "Hugging Face",
    icon: Library,
    color: "from-yellow-500 to-amber-600",
    description:
      "Open-weight models via the Hugging Face router for extra resilience without closed APIs.",
    models: ["Mistral 7B", "Zephyr 7B", "Llama 3 8B Instruct"],
    badge: "Fallback",
  },
  {
    name: "OpenAI Direct",
    icon: Cpu,
    color: "from-emerald-500 to-teal-500",
    description:
      "Optional paid direct api.openai.com access when you set OPENAI_DIRECT_API_KEY (chat failover only).",
    models: ["GPT-4o Mini", "GPT-4o", "GPT-4 Turbo"],
    badge: "Optional",
  },
];

const PROVIDER_COUNT = providers.length;
const CARD_STAGGER_S = 0.12;

const modelCardVariants = {
  hidden: (index: number) => ({
    opacity: 1,
    y: 20,
    transition: {
      duration: 0.42,
      delay: index * 0.05,
      ease: [0.22, 1, 0.36, 1],
    },
  }),
  visible: (index: number) => ({
    opacity: 1,
    y: 0,
    transition: {
      duration: 0.62,
      delay: index * CARD_STAGGER_S,
      ease: [0.22, 1, 0.36, 1],
    },
  }),
};

const modelListVariants = {
  hidden: {},
  visible: (index: number) => ({
    transition: {
      staggerChildren: 0.08,
      delayChildren: 0.14 + index * 0.045,
    },
  }),
};

const modelItemVariants = {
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

const modelsFooterNoteVariants = {
  hidden: { opacity: 1 },
  visible: {
    opacity: 1,
    transition: {
      duration: 0.35,
    },
  },
};

function ProviderCard({
  provider,
  index,
}: {
  provider: ProviderBlock;
  index: number;
}) {
  const cardRef = React.useRef<HTMLDivElement | null>(null);
  const isInView = useInView(cardRef, {
    once: true,
    amount: 0.1,
  });

  return (
    <motion.div
      ref={cardRef}
      custom={index}
      variants={modelCardVariants}
      initial="hidden"
      animate={isInView ? "visible" : "hidden"}
      className="min-w-0"
    >
      <GlassCard variant="hover" padding="lg" className="h-full">
        <GlassCardContent>
          <div className="flex items-start gap-4 mb-5">
            <motion.div
              className={`w-13 h-13 p-3 rounded-xl bg-gradient-to-br ${provider.color} flex items-center justify-center shadow-sm`}
              whileHover={{ scale: 1.06 }}
              transition={{ type: "spring", stiffness: 320 }}
            >
              <provider.icon className="w-7 h-7 text-white" />
            </motion.div>
            <div className="min-w-0">
              <h3 className="heading-3 text-[#111827]">
                {provider.name}
              </h3>
              <Badge variant="default" size="sm" className="mt-1.5">
                {provider.badge}
              </Badge>
            </div>
          </div>

          <p className="text-lg text-[#374151] mb-4 leading-relaxed">
            {provider.description}
          </p>

          <motion.ul
            custom={index}
            className="space-y-2 min-w-0 list-none p-0 m-0"
            variants={modelListVariants}
            initial="hidden"
            animate={isInView ? "visible" : "hidden"}
          >
            {provider.models.map((model) => (
              <motion.li
                key={model}
                variants={modelItemVariants}
                className="flex items-center gap-2.5 text-lg font-medium text-[#111827] break-words"
              >
                <span className="w-2 h-2 shrink-0 rounded-full bg-[#2563EB]" />
                {model}
              </motion.li>
            ))}
          </motion.ul>
        </GlassCardContent>
      </GlassCard>
    </motion.div>
  );
}

export function ModelsSection() {
  return (
    <SectionWrapper id="models">
      <div className="text-center mb-10 md:mb-12">
        <ScrollReveal direction="up">
          <Badge
            variant="info"
            size="lg"
            className="mb-4"
            icon={<Server className="w-5 h-5" />}
          >
            Multi-Provider Support
          </Badge>
        </ScrollReveal>
        <ScrollReveal direction="up" delay={0.08}>
          <h2 className="heading-2 text-[#111827] mb-4">
            Powered by <span className="text-[#2563EB]">Multiple AI Models</span>
          </h2>
        </ScrollReveal>
        <ScrollReveal direction="up" delay={0.14}>
          <p className="body-large max-w-3xl mx-auto text-[#374151]">
            Switch strictly between OpenRouter and Groq from the chat interface,
            with curated models for every workload.
          </p>
        </ScrollReveal>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
        {providers.map((provider, index) => (
          <ProviderCard key={provider.name} provider={provider} index={index} />
        ))}
      </div>

      <motion.div
        variants={modelsFooterNoteVariants}
        initial="hidden"
        whileInView="visible"
        viewport={{ once: true, amount: 0.1 }}
        className="mx-auto mt-10 flex max-w-10xl flex-wrap items-center justify-center gap-2 text-center text-lg text-[#374151]"
      >
        <RefreshCw className="h-5 w-5 shrink-0 text-[#2563EB]" />
        <span>
          Up to {PROVIDER_COUNT} providers supported — the chat UI loads live
          models from the{" "}
          <code className="rounded bg-gray-100 border border-[#D1D5DB] px-2 py-0.5 text-base font-mono text-[#111827]">
            /models
          </code>{" "}
          endpoint when the backend is reachable.
        </span>
      </motion.div>
    </SectionWrapper>
  );
}
