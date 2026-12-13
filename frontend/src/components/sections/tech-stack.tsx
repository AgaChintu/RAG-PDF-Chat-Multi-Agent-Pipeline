/**
 * TechStackSection Component
 *
 * Technologies by category with:
 * - Gradient-framed category icons (distinct colors)
 * - Per-card opacity ease-in-out + in-card badge staircase
 * - RAG pipeline footer with icon + matching fade
 */

import * as React from "react";
import { motion, useInView } from "framer-motion";
import { Code2, Server, Brain, Database, Workflow } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { GlassCard, GlassCardContent } from "@/components/ui/glass-card";
import { Badge } from "@/components/ui/badge";
import { ScrollReveal } from "@/components/ui/scroll-reveal";
import { SectionWrapper } from "@/components/layout/page-wrapper";

type TechEntry = { name: string; description: string };

type TechCategory = {
  name: string;
  icon: LucideIcon;
  /** Tailwind gradient for icon ring */
  color: string;
  techs: TechEntry[];
};

const techCategories: TechCategory[] = [
  {
    name: "Frontend",
    icon: Code2,
    color: "from-sky-500 to-indigo-500",
    techs: [
      { name: "React", description: "UI Library" },
      { name: "TypeScript", description: "Type Safety" },
      { name: "Tailwind CSS", description: "Styling" },
      { name: "Framer Motion", description: "Animations" },
      { name: "Vite", description: "Build Tool" },
    ],
  },
  {
    name: "Backend",
    icon: Server,
    color: "from-emerald-500 to-teal-500",
    techs: [
      { name: "FastAPI", description: "Web Framework" },
      { name: "Python", description: "Language" },
      { name: "Uvicorn", description: "ASGI Server" },
      { name: "Pydantic", description: "Validation" },
    ],
  },
  {
    name: "AI & ML",
    icon: Brain,
    color: "from-fuchsia-500 to-violet-600",
    techs: [
      { name: "LangChain", description: "LLM Framework" },
      { name: "OpenRouter", description: "API Gateway" },
      { name: "GPT-4o Mini", description: "Language Model" },
      { name: "Embeddings", description: "Text Vectors" },
    ],
  },
  {
    name: "Data",
    icon: Database,
    color: "from-amber-500 to-rose-500",
    techs: [
      { name: "FAISS", description: "Vector Store" },
      { name: "PyPDF", description: "PDF Parser" },
      { name: "RAG", description: "Architecture" },
    ],
  },
];

const techCardRevealVariants = {
  hidden: () => ({
    opacity: 1,
    y: 10,
  }),
  visible: (index: number) => ({
    opacity: 1,
    y: 0,
    transition: {
      type: "tween",
      duration: 0.35,
      delay: Math.min(index * 0.05, 0.2),
      ease: [0.22, 1, 0.36, 1],
    },
  }),
};

const techBadgeListVariants = {
  hidden: {},
  visible: () => ({
    transition: {
      staggerChildren: 0.04,
      delayChildren: 0.05,
    },
  }),
};

const techBadgeItemVariants = {
  hidden: {
    opacity: 1,
    x: 0,
    y: 4,
  },
  visible: {
    opacity: 1,
    x: 0,
    y: 0,
    transition: {
      duration: 0.3,
      ease: [0.22, 1, 0.36, 1],
    },
  },
};

const ragPipelineFooterVariants = {
  hidden: { opacity: 1 },
  visible: {
    opacity: 1,
    transition: {
      duration: 0.3,
    },
  },
};

function TechCategoryCard({
  category,
  index,
}: {
  category: TechCategory;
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
      variants={techCardRevealVariants}
      initial="hidden"
      animate={isInView ? "visible" : "hidden"}
      className="min-w-0 rounded-[20px]"
    >
      <GlassCard variant="hover" padding="lg" className="h-full">
        <GlassCardContent>
          <div className="mb-6 flex items-center gap-4">
            <motion.div
              className={`flex h-13 w-13 p-3 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br ${category.color} shadow-sm`}
              whileHover={{ scale: 1.06 }}
              transition={{ type: "spring", stiffness: 320 }}
            >
              <category.icon className="h-7 w-7 text-white" />
            </motion.div>
            <h3 className="heading-3 text-[#111827]">
              {category.name}
            </h3>
          </div>

          <motion.div
            custom={index}
            variants={techBadgeListVariants}
            initial="hidden"
            animate={isInView ? "visible" : "hidden"}
            className="flex min-w-0 flex-wrap gap-2.5"
          >
            {category.techs.map((tech) => (
              <motion.div key={tech.name} variants={techBadgeItemVariants}>
                <Badge
                  variant="outline"
                  size="default"
                  className="cursor-default bg-[#F8FAFC]"
                >
                  <span className="font-bold text-[#111827]">{tech.name}</span>
                  <span className="ml-1.5 text-[#4B5563]">
                    &bull; {tech.description}
                  </span>
                </Badge>
              </motion.div>
            ))}
          </motion.div>
        </GlassCardContent>
      </GlassCard>
    </motion.div>
  );
}

export function TechStackSection() {
  return (
    <SectionWrapper id="tech-stack">
      <div className="mb-10 text-center md:mb-12">
        <ScrollReveal direction="up">
          <h2 className="heading-2 mb-4 text-[#111827]">
            Built With <span className="text-[#2563EB]">Modern Tech</span>
          </h2>
        </ScrollReveal>
        <ScrollReveal direction="up" delay={0.08}>
          <p className="body-large mx-auto max-w-3xl text-[#374151]">
            A carefully selected stack for performance, developer experience,
            and scalability
          </p>
        </ScrollReveal>
      </div>

      <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
        {techCategories.map((category, categoryIndex) => (
          <TechCategoryCard
            key={category.name}
            category={category}
            index={categoryIndex}
          />
        ))}
      </div>

      <motion.div
        variants={ragPipelineFooterVariants}
        initial="hidden"
        whileInView="visible"
        viewport={{ once: true, amount: 0.1 }}
        className="mx-auto mt-10 flex max-w-5xl flex-col items-center justify-center gap-3 rounded-2xl border border-[#D1D5DB] bg-[#F8FAFC] px-6 py-4 text-center sm:flex-row sm:text-left"
      >
        <Workflow
          className="h-6 w-6 shrink-0 text-[#2563EB]"
          aria-hidden
        />
        <p className="text-lg text-[#374151]">
          <span className="font-bold text-[#111827]">Full RAG pipeline:</span>{" "}
          PDF → Chunks → Embeddings → Vector Store → Retrieval → LLM → Response
        </p>
      </motion.div>
    </SectionWrapper>
  );
}
