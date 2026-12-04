import { ArrowUpRight } from "@phosphor-icons/react";
import { EmptyIllustration } from "@/components/docpilot/illustration";
import { STARTER_QUESTIONS } from "@/components/docpilot/starter-questions";

/**
 * The empty conversation: a headline with the filing illustration beside it,
 * and the four example questions as cards. A faint filing ledger sits behind
 * the header and fades out.
 */
export function EmptyState({ onPick }: { onPick: (question: string) => void }) {
  return (
    <section
      aria-labelledby="empty-state-title"
      className="relative my-auto flex w-full flex-col gap-8 py-2"
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 -top-2 h-64 opacity-70"
        style={{
          backgroundImage:
            "repeating-linear-gradient(to bottom, transparent 0 31px, var(--brand-rule) 31px 32px)",
          maskImage: "linear-gradient(to bottom, black 20%, transparent 100%)",
        }}
      />

      <div className="relative grid items-center gap-8 sm:grid-cols-[minmax(0,1fr)_200px]">
        <div className="flex flex-col gap-3">
          <p className="text-[12px] leading-4 font-medium text-muted-foreground">
            SEC 10-K research
          </p>
          <h2
            className="text-balance font-medium text-[32px] text-foreground leading-[1.12] tracking-[-0.02em] sm:text-[36px]"
            id="empty-state-title"
          >
            What do the filings say?
          </h2>
          <p className="max-w-[54ch] text-pretty text-[15px] leading-6 text-muted-foreground">
            Every answer cites the passage it came from and links to the filing on SEC EDGAR.
            The index covers five companies, each one&apos;s latest 10-K.
          </p>
        </div>
        <EmptyIllustration className="order-first mx-auto w-[160px] sm:order-none sm:mx-0 sm:w-[200px] sm:justify-self-end" />
      </div>

      <div className="relative flex flex-col gap-3">
        <h3 className="font-medium text-[12px] leading-4 text-muted-foreground">Try asking</h3>
        <ul className="grid gap-3 sm:grid-cols-2">
          {STARTER_QUESTIONS.map((item) => (
            <li className="min-w-0" key={item.id}>
              <button
                className="group flex h-full w-full min-w-0 flex-col items-start gap-3 rounded-xl border border-border bg-card p-4 text-left transition-[border-color,background-color] duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:border-foreground/20 focus-visible:outline-2 focus-visible:outline-ring focus-visible:outline-offset-2"
                onClick={() => onPick(item.question)}
                type="button"
              >
                <span className="flex w-full items-center justify-between gap-3">
                  <span className="font-mono text-[12px] leading-4 text-muted-foreground">
                    {item.kind}
                  </span>
                  <ArrowUpRight
                    aria-hidden="true"
                    className="text-muted-foreground transition-transform duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover:-translate-y-0.5 group-hover:translate-x-0.5 motion-reduce:transition-none"
                    size={16}
                  />
                </span>
                <span className="text-balance text-[14px] leading-5 text-foreground">
                  {item.question}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
