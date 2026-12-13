/**
 * HeroSection Component
 *
 * Main hero section for the landing page with:
 * - Parallax content (unchanged)
 * - Pets / models-style staircase reveals (opacity 1 + clip-path), nested staggers
 * - Feature badges, CTA (slow opacity ease-in-out), trust stats
 */

import { useNavigate } from "react-router-dom";
import { motion, useTransform, useScroll } from "framer-motion";
import {
  ArrowRight,
  Sparkles,
  FileText,
  Brain,
  Zap,
  ScanText,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

/** Root: orchestrates major blocks in order */
const heroStaggerRoot = {
  hidden: {},
  show: {
    transition: {
      staggerChildren: 0.09,
      delayChildren: 0.05,
    },
  },
};

/** Headline or body: two lines in sequence */
const heroLineGroup = {
  hidden: {},
  show: {
    transition: {
      staggerChildren: 0.08,
      delayChildren: 0.02,
    },
  },
};

/** Row of feature pills */
const heroPillStrip = {
  hidden: {},
  show: {
    transition: {
      staggerChildren: 0.1,
      delayChildren: 0.04,
    },
  },
};

/** Stat grid cells */
const heroStatStrip = {
  hidden: {},
  show: {
    transition: {
      staggerChildren: 0.09,
      delayChildren: 0.04,
    },
  },
};

const heroStairItem = {
  hidden: {
    opacity: 1,
    x: 0,
    y: 8,
  },
  show: {
    opacity: 1,
    x: 0,
    y: 0,
    transition: {
      duration: 0.35,
      ease: [0.22, 1, 0.36, 1],
    },
  },
};

/** CTA block: always visible on projector */
const heroCtaReveal = {
  hidden: { opacity: 1, y: 8 },
  show: {
    opacity: 1,
    y: 0,
    transition: {
      duration: 0.35,
      ease: [0.22, 1, 0.36, 1],
    },
  },
};

export function HeroSection() {
  const navigate = useNavigate();
  const { scrollY } = useScroll();
  const contentY = useTransform(scrollY, [0, 900], [0, 54]);
  const contentOpacity = useTransform(scrollY, [0, 900], [1, 0.9]);

  return (
    <section className="relative min-h-[calc(100svh-5rem)] flex items-center justify-center overflow-hidden bg-white">
      <motion.div
        className="relative z-10 w-full max-w-10xl mx-auto px-4 sm:px-6 lg:px-10 py-10 md:py-12 xl:py-14 text-center flex flex-col items-center"
        style={{ y: contentY, opacity: contentOpacity }}
      >
        <motion.div
          variants={heroStaggerRoot}
          initial="hidden"
          animate="show"
          className="flex w-full flex-col items-center"
        >
          <motion.div
            variants={heroStairItem}
            className="mb-8 flex justify-center"
          >
            <Badge
              variant="default"
              size="lg"
              className="px-5 py-2 text-lg"
              icon={<Sparkles className="w-5 h-5 text-[#2563EB]" />}
            >
              AI-Powered Document Intelligence
            </Badge>
          </motion.div>

          <motion.h1
            variants={heroLineGroup}
            className="heading-1 text-[#111827] mb-6 text-balance space-y-1.5"
          >
            <motion.span
              variants={heroStairItem}
              className="block hero-stair-line"
            >
              Chat with Your{" "}
              <span className="text-[#2563EB]">PDF Documents</span>
            </motion.span>
            <motion.span
              variants={heroStairItem}
              className="block hero-stair-line"
            >
              Using Multi-Agent AI
            </motion.span>
          </motion.h1>

          <motion.p
            variants={heroLineGroup}
            className="body-large max-w-4xl mx-auto mb-8 text-pretty text-[#374151]"
          >
            <motion.span
              variants={heroStairItem}
              className="block hero-stair-copy-line"
            >
              Upload any PDF and instantly get accurate, grounded answers to your
              questions.
            </motion.span>
            <motion.span
              variants={heroStairItem}
              className="block hero-stair-copy-line"
            >
              Powered by Retrieval Augmented Generation across OpenRouter and Groq
              with automatic visual intelligence.
            </motion.span>
          </motion.p>

          <motion.div
            variants={heroPillStrip}
            className="mb-10 flex max-w-4xl flex-wrap justify-center gap-4 mx-auto"
          >
            {[
              { icon: FileText, text: "PDF Analysis" },
              { icon: Brain, text: "AI Understanding" },
              { icon: Zap, text: "Instant Answers" },
            ].map((feature) => (
              <motion.div
                key={feature.text}
                variants={heroStairItem}
                className="hero-pet-badge"
              >
                <feature.icon className="w-5 h-5 text-[#2563EB]" />
                {feature.text}
              </motion.div>
            ))}
          </motion.div>

          <motion.div variants={heroCtaReveal} className="w-full">
            <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
              <Button
                size="lg"
                variant="default"
                className="group w-full sm:w-auto px-10 py-4 text-xl font-semibold rounded-xl"
                onClick={() => navigate("/chat")}
              >
                <span className="inline-flex items-center gap-3">
                  <ScanText className="w-6 h-6" />
                  <span>Start Chatting With Your PDF</span>
                  <ArrowRight className="w-6 h-6 transition-transform duration-300 group-hover:translate-x-1" />
                </span>
              </Button>
            </div>
          </motion.div>

          <motion.div
            variants={heroStatStrip}
            className="mt-10 md:mt-12 grid grid-cols-2 sm:grid-cols-4 gap-4 md:gap-6 max-w-4xl mx-auto w-full"
          >
            {[
              { value: "100%", label: "Open Source" },
              { value: "< 2s", label: "Response Time" },
              { value: "50MB", label: "Max File Size" },
              { value: "RAG", label: "Multi-Agent" },
            ].map((stat) => (
              <motion.div
                key={stat.label}
                variants={heroStairItem}
                className="hero-stat-card text-center"
              >
                <div className="text-3xl lg:text-4xl font-bold mb-1 hero-stat-value">
                  {stat.value}
                </div>
                <div className="text-lg font-medium leading-tight hero-stat-label">
                  {stat.label}
                </div>
              </motion.div>
            ))}
          </motion.div>
        </motion.div>
      </motion.div>
    </section>
  );
}
