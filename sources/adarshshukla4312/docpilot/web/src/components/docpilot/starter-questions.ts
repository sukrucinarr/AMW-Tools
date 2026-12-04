export type StarterQuestion = {
  id: string;
  /** What kind of question this is, shown as the card's label. */
  kind: string;
  question: string;
};

/**
 * Example questions for the empty state. Each one exercises a different part
 * of the pipeline: a single figure, a comparison across companies, arithmetic,
 * and a qualitative section.
 */
export const STARTER_QUESTIONS: StarterQuestion[] = [
  {
    id: "lookup",
    kind: "Lookup",
    question: "What was NVIDIA's total revenue in fiscal 2026?",
  },
  {
    id: "compare",
    kind: "Compare",
    question:
      "Compare Microsoft's cloud revenue growth with AMD's data center segment.",
  },
  {
    id: "calculate",
    kind: "Calculate",
    question:
      "Calculate Apple's gross margin percentage change between fiscal 2024 and 2025.",
  },
  {
    id: "risk",
    kind: "Risk",
    question:
      "What are the primary risk factors Tesla disclosed about autonomous driving?",
  },
];
