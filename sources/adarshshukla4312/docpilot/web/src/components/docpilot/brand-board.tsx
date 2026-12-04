import type { ReactNode } from "react";
import { BrandMark } from "@/components/docpilot/brand-mark";
import { CONTRAST, DARK_PALETTE, PALETTE } from "@/components/docpilot/brand-tokens";
import { EmptyIllustration } from "@/components/docpilot/illustration";
import { CiteIcon, RerankIcon, SearchIcon } from "@/components/docpilot/icons";
import { Wordmark } from "@/components/docpilot/wordmark";
import { cn } from "@/lib/utils";

/*
 * The brand board, served at /brand. It draws the brand system with the same
 * components the app uses, so the two cannot drift apart. The source of truth is
 * scripts/brand/generate.mjs and design/BRAND.md.
 */

const LEDGER = {
  backgroundImage:
    "repeating-linear-gradient(to bottom, transparent 0 43px, var(--brand-rule) 43px 44px)",
  maskImage: "linear-gradient(to bottom, black 30%, transparent 100%)",
} as const;

const VOICE = [
  {
    title: "Show the passage.",
    body: "Lead with the source, then the answer. A reader should see where a fact came from before they trust it.",
    example: "Revenue for fiscal year 2026 was $215.9 billion [1].",
  },
  {
    title: "Say what's missing.",
    body: "When the filings don't answer a question, say so plainly. Never guess to fill the gap.",
    example: "I couldn't find this in the filings.",
  },
  {
    title: "Keep numbers exact.",
    body: "Quote figures as the filing states them, with units and fiscal year.",
    example: "$215.9 billion · FY2026 · Item 7",
  },
];

function Section({
  children,
  kicker,
  title,
}: {
  children: ReactNode;
  kicker: string;
  title: string;
}) {
  return (
    <section className="flex flex-col gap-8">
      <header className="flex flex-col gap-2">
        <p className="font-mono text-[12px] text-muted-foreground">
          {kicker}
        </p>
        <h2 className="text-balance font-medium text-[30px] text-foreground leading-[1.15] tracking-[-0.02em] sm:text-[36px]">
          {title}
        </h2>
      </header>
      {children}
    </section>
  );
}

function Tile({ children, dark = false, label }: { children: ReactNode; dark?: boolean; label: string }) {
  return (
    <figure
      className={cn(
        "flex flex-col items-start gap-6 rounded-2xl border border-border/60 p-6",
        dark ? "dark bg-background" : "bg-card",
      )}
    >
      <div className="flex min-h-[96px] items-center">{children}</div>
      <figcaption className="text-[13px] text-muted-foreground">{label}</figcaption>
    </figure>
  );
}

export function BrandBoard() {
  return (
    <div className="min-h-dvh bg-background text-foreground">
      <main className="mx-auto flex max-w-5xl flex-col gap-24 px-6 py-16 sm:px-10">
        <header className="relative overflow-hidden rounded-3xl border border-border/60 bg-card p-8 sm:p-12">
          <div aria-hidden="true" className="pointer-events-none absolute inset-0 opacity-60" style={LEDGER} />
          <div className="relative flex flex-col gap-12">
            <div className="flex items-center gap-4">
              <BrandMark size={64} />
              <Wordmark className="text-foreground" height={36} />
            </div>
            <div className="flex flex-col gap-5">
              <h1 className="text-balance font-medium text-[44px] leading-[1.05] tracking-[-0.02em] sm:text-[60px]">
                Answers you can{" "}
                <span className="rounded-xl bg-primary px-3 text-primary-foreground">check</span>
              </h1>
              <p className="max-w-[52ch] text-[17px] text-muted-foreground leading-7">
                DocPilot answers questions about SEC 10-K filings, and cites a passage for every
                claim. The whole brand comes from one idea: show the passage.
              </p>
            </div>
          </div>
        </header>

        <Section kicker="01 · The mark" title="A citation, drawn as a mark">
          <div className="grid items-center gap-10 sm:grid-cols-[auto_1fr]">
            <BrandMark size={200} />
            <ol className="flex flex-col gap-6">
              <li className="flex flex-col gap-1">
                <p className="font-semibold text-[16px]">Brackets</p>
                <p className="text-[15px] text-muted-foreground leading-6">
                  A citation. Every answer points at a source, and the brackets say so.
                </p>
              </li>
              <li className="flex flex-col gap-1">
                <p className="font-semibold text-[16px]">Lines</p>
                <p className="text-[15px] text-muted-foreground leading-6">
                  The filing itself, read in context. The two faint lines are the text around the passage.
                </p>
              </li>
              <li className="flex flex-col gap-1">
                <p className="font-semibold text-[16px]">Lime</p>
                <p className="text-[15px] text-muted-foreground leading-6">
                  The one cited passage, and the only accent colour in the brand.
                </p>
              </li>
            </ol>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <Tile label="Light UI">
              <BrandMark size={96} />
            </Tile>
            <Tile dark label="Dark UI">
              <BrandMark size={96} />
            </Tile>
            <Tile label="Marketing, lime tile">
              <img alt="" height={96} src="/brand/mark-lime.svg" width={96} />
            </Tile>
            <Tile label="While an answer is written">
              <BrandMark pulse size={96} />
            </Tile>
            <Tile label="App icon">
              <img alt="" className="rounded-[22%]" height={96} src="/brand/app-icon.svg" width={96} />
            </Tile>
            <Tile label="Browser tab, 32 px">
              <img alt="" height={32} src="/favicon.svg" width={32} />
            </Tile>
          </div>
        </Section>

        <Section kicker="02 · Wordmark" title="Heavy for the name, light for the rest">
          <p className="max-w-[60ch] text-[15px] text-muted-foreground leading-6">
            "Doc" is set in Inter Extra Bold, and "Pilot" in Inter Medium. The contrast in weight is
            the signature. The wordmark is outlined, so it renders the same without any font installed.
          </p>
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="flex h-40 items-center justify-center rounded-2xl border border-border/60 bg-card">
              <Wordmark className="text-foreground" height={36} />
            </div>
            <div className="dark flex h-40 items-center justify-center rounded-2xl border border-border/60 bg-background">
              <Wordmark className="text-foreground" height={36} />
            </div>
            <div className="flex h-40 items-center justify-center rounded-2xl bg-primary text-primary-foreground">
              <Wordmark height={36} />
            </div>
          </div>
        </Section>

        <Section kicker="03 · Colour" title="One accent, used once per screen">
          <div className="grid gap-3 sm:grid-cols-4">
            {PALETTE.map((colour) => (
              <div className="flex flex-col gap-3 rounded-2xl border border-border/60 bg-card p-3" key={colour.name}>
                <span className="h-20 rounded-xl border border-border/60" style={{ background: colour.hex }} />
                <div className="flex flex-col gap-1 px-1">
                  <p className="font-semibold text-[14px]">{colour.name}</p>
                  <p className="font-mono text-[11px] text-muted-foreground">{colour.hex}</p>
                  <p className="text-[12px] text-muted-foreground leading-4">{colour.role}</p>
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span className="mr-2 font-mono text-[11px] text-muted-foreground uppercase tracking-[0.08em]">
              Dark
            </span>
            {Object.entries(DARK_PALETTE).map(([name, hex]) => (
              <span className="inline-flex items-center gap-2 rounded-full border border-border/60 bg-card px-2.5 py-1 text-[12px]" key={name}>
                <span className="size-3 rounded-full border border-border/60" style={{ background: hex }} />
                {name}
                <span className="font-mono text-[11px] text-muted-foreground">{hex}</span>
              </span>
            ))}
          </div>

          <ul className="grid gap-2 sm:grid-cols-2">
            {CONTRAST.map((pair) => (
              <li className="flex items-center justify-between gap-4 rounded-xl border border-border/60 bg-card px-4 py-3 text-[13px]" key={pair.label}>
                <span className="flex items-center gap-3">
                  <span
                    className="grid size-7 place-items-center rounded-lg border border-border/60 font-semibold text-[11px]"
                    style={{ background: pair.bg, color: pair.fg }}
                  >
                    Aa
                  </span>
                  {pair.label}
                </span>
                <span className="flex items-center gap-2 font-mono tabular-nums">
                  {pair.ratio}:1
                  <span className="rounded-full bg-accent px-2 py-0.5 font-sans text-[11px] text-accent-foreground">
                    {pair.ratio >= 4.5 ? "AA" : "Large text"}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </Section>

        <Section kicker="04 · Type" title="Two families, three jobs">
          <div className="flex flex-col gap-8 rounded-2xl border border-border/60 bg-card p-6 sm:p-8">
            <div className="flex flex-col gap-2">
              <p className="font-mono text-[12px] text-muted-foreground">
                Display · Inter Medium 500
              </p>
              <p className="text-balance font-medium text-[36px] leading-[1.12] tracking-[-0.02em]">
                What do the filings say?
              </p>
            </div>
            <div className="flex flex-col gap-2">
              <p className="font-mono text-[11px] text-muted-foreground uppercase tracking-[0.08em]">
                Interface · Inter Medium 500 and Semibold 600
              </p>
              <p className="font-medium text-[15px]">New chat · Search chats · Sources</p>
              <p className="font-semibold text-[15px]">Filings · latest 10-K</p>
              <p className="text-[16px] leading-[26px]">
                Answer text is 16 px on a 26 px line, so long answers stay readable.
              </p>
            </div>
            <div className="flex flex-col gap-2">
              <p className="font-mono text-[11px] text-muted-foreground uppercase tracking-[0.08em]">
                Citations and figures · Geist Mono 500
              </p>
              <p className="font-mono text-[15px]">NVDA · FY2026 · Item 7 · $215.9 billion</p>
            </div>
          </div>
        </Section>

        <Section kicker="05 · Illustration and icons" title="The filing, looked up">
          <div className="grid items-center gap-10 rounded-2xl border border-border/60 bg-card p-6 sm:grid-cols-[1fr_auto] sm:p-10">
            <EmptyIllustration className="mx-auto max-w-[360px]" />
            <ul className="flex flex-col gap-5">
              {[
                { Icon: SearchIcon, label: "Search" },
                { Icon: RerankIcon, label: "Re-rank" },
                { Icon: CiteIcon, label: "Cite" },
              ].map(({ Icon, label }) => (
                <li className="flex items-center gap-4" key={label}>
                  <span className="grid size-12 place-items-center rounded-xl bg-accent text-accent-foreground">
                    <Icon size={22} />
                  </span>
                  <span className="font-semibold text-[15px]">{label}</span>
                </li>
              ))}
            </ul>
          </div>
        </Section>

        <Section kicker="06 · Social card" title="What a shared link shows">
          <img
            alt="Social card: DocPilot, answers you can check."
            className="w-full rounded-2xl border border-border/60"
            height={630}
            src="/brand/og-image.svg"
            width={1200}
          />
        </Section>

        <Section kicker="07 · Voice" title="Plain, specific, and honest about gaps">
          <ul className="grid gap-4 sm:grid-cols-3">
            {VOICE.map((item) => (
              <li className="flex flex-col gap-3 rounded-2xl border border-border/60 bg-card p-5" key={item.title}>
                <p className="font-semibold text-[16px]">{item.title}</p>
                <p className="text-[14px] text-muted-foreground leading-6">{item.body}</p>
                <p className="rounded-xl bg-muted px-3 py-2 font-mono text-[12px] leading-5">{item.example}</p>
              </li>
            ))}
          </ul>
        </Section>
      </main>
    </div>
  );
}
