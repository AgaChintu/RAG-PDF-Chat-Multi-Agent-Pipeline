/**
 * Footer Component
 *
 * Site footer with links, social media, and copyright information.
 * Glass-friendly area; columns ease-in-out with stagger when scrolled into view.
 */

import * as React from "react";
import { Link } from "react-router-dom";
import { motion, useInView } from "framer-motion";
import { APP_CONFIG, NAV_LINKS, TECH_STACK } from "@/lib/constants";

const footerStaggerVariants = {
  hidden: {},
  visible: {
    transition: {
      staggerChildren: 0.11,
      delayChildren: 0.05,
    },
  },
};

const footerBlockVariants = {
  hidden: {
    opacity: 0,
    y: 12,
  },
  visible: {
    opacity: 1,
    y: 0,
    transition: {
      duration: 0.88,
      ease: [0.42, 0, 0.58, 1],
    },
  },
};

export function Footer() {
  const rootRef = React.useRef<HTMLElement | null>(null);
  const isInView = useInView(rootRef, {
    once: false,
    amount: 0.12,
    margin: "0px 0px 16% 0px",
  });

  return (
    <footer
      ref={rootRef}
      className="relative mt-auto bg-[#F8FAFC] border-t border-[#D1D5DB] text-[#111827]"
    >
      <motion.div
        variants={footerStaggerVariants}
        initial="hidden"
        animate={isInView ? "visible" : "hidden"}
        className="mx-auto grid max-w-10xl auto-rows-auto grid-cols-1 gap-8 px-4 py-12 sm:px-6 md:grid-cols-4 lg:px-10"
      >
        {/* Brand */}
        <motion.div variants={footerBlockVariants} className="md:col-span-2">
          <Link to="/" className="mb-4 flex items-center gap-3">
            <img src="/logo.svg" alt="RAG PDF Chat" className="h-10 w-10" />
            <span className="text-2xl font-bold text-[#111827]">
              {APP_CONFIG.name}
            </span>
          </Link>
          <p className="max-w-xl text-lg text-[#374151] leading-relaxed">
            {APP_CONFIG.description}
          </p>
        </motion.div>

        {/* Navigation */}
        <motion.div variants={footerBlockVariants}>
          <h3 className="mb-4 text-xl font-bold text-[#111827]">Navigation</h3>
          <ul className="space-y-2.5">
            {NAV_LINKS.map((link) => (
              <li key={link.href}>
                <Link
                  to={link.href}
                  className="text-lg text-[#374151] transition-colors hover:text-[#2563EB]"
                >
                  {link.label}
                </Link>
              </li>
            ))}
          </ul>
        </motion.div>

        {/* Tech stack */}
        <motion.div variants={footerBlockVariants}>
          <h3 className="mb-4 text-xl font-bold text-[#111827]">Built With</h3>
          <ul className="space-y-2.5">
            {TECH_STACK.slice(0, 5).map((tech) => (
              <li key={tech.name}>
                <span className="flex items-center gap-2 text-lg text-[#374151]">
                  {tech.name}
                  <span className="text-base capitalize text-[#2563EB] font-medium">
                    ({tech.category})
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </motion.div>

        {/* Bottom bar */}
        <motion.div
          variants={footerBlockVariants}
          className="col-span-full mt-2 flex flex-col items-center justify-center border-t border-[#D1D5DB] pt-6 sm:flex-row"
        >
          <span className="text-center text-base text-[#4B5563]">
            &copy; {new Date().getFullYear()}. All rights reserved.
          </span>
        </motion.div>
      </motion.div>
    </footer>
  );
}
