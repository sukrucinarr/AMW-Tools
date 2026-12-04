import type { Conversation } from "@/components/docpilot/types";

/*
 * Real DocPilot output, captured from POST /query on the local index, so the
 * empty app shows what a finished answer looks like. Live conversations replace
 * these as soon as you ask something new.
 */

const NVDA_PASSAGE =
  "Revenue for fiscal year 2026 was $215.9 billion, up 65% from a year ago.\nData Center revenue for fiscal year 2026 was up 68% from a year ago. The strong year-on-year growth was driven by the major platform shifts – accelerated computing and AI.\nGaming revenue for fiscal year 2026 was up 41% from a year ago, driven by strong Blackwell demand. We expect supply constraints to be a headwind to Gaming in the first quarter of fiscal 2027 and beyond.\nProfessional Visualization revenue for fiscal year 2026 was up 70% from a year ago, driven by exceptional demand for Blackwell as well as the launch of our new DGX Spark.\nAutomotive revenue for fiscal year 2026 was up 39% from a year ago, driven by continued adoption of our self-driving platforms.";

const NVDA_QUESTION = "What was NVIDIA's total revenue in fiscal 2026?";
const TESLA_QUESTION = "What is Tesla's CEO's favorite breakfast food?";

export const FIXTURE_CONVERSATIONS: Conversation[] = [
  {
    id: "nvidia-revenue",
    title: NVDA_QUESTION,
    group: "Today",
    turns: [
      { kind: "user", id: "nv-q", text: NVDA_QUESTION, time: "14:31" },
      {
        kind: "assistant",
        id: "nv-a",
        time: "14:32",
        question: NVDA_QUESTION,
        mode: "rag",
        status: "done",
        steps: [],
        partial: "",
        error: null,
        answer: {
          text: "NVIDIA's total revenue in fiscal year 2026 was $215.9 billion [1].",
          citations: [
            {
              index: 1,
              chunkId: "NVDA-2026-7-0012",
              ticker: "NVDA",
              fiscalYear: 2026,
              item: "7",
              text: NVDA_PASSAGE,
              url: "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm",
            },
          ],
          grounded: true,
          latencyMs: 4882,
          costUsd: 0.00020715,
          mode: "rag",
          trace: ["Retrieved 5 chunks", "Generated cited answer"],
        },
      },
    ],
  },
  {
    id: "tesla-refusal",
    title: TESLA_QUESTION,
    group: "Today",
    turns: [
      { kind: "user", id: "tc-q", text: TESLA_QUESTION, time: "11:04" },
      {
        kind: "assistant",
        id: "tc-a",
        time: "11:04",
        question: TESLA_QUESTION,
        mode: "rag",
        status: "done",
        steps: [],
        partial: "",
        error: null,
        answer: {
          text: "I couldn't find this in the filings.",
          citations: [],
          grounded: true,
          latencyMs: 4709,
          costUsd: 0.00019365,
          mode: "rag",
          trace: ["Retrieved 5 chunks", "Generated cited answer"],
        },
      },
    ],
  },
];
