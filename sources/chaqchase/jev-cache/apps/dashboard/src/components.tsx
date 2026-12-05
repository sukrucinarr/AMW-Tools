import { Button, Card, Chip, ProgressBar, Table } from '@heroui/react';
import type { ReactNode } from 'react';
import type { Decision, Usage } from './types';
import { chipColor, dollars, ms, number, probability, short, time } from './format';

export function Wordmark({ className = '' }: { className?: string }) {
  return <span className={`font-mono tracking-tight ${className}`}>jev-cache</span>;
}

export function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <Card variant="default" className="gap-0">
      <Card.Content className="flex flex-col gap-1">
        <span className="text-muted text-xs">{label}</span>
        <span className="tabular text-2xl leading-none">{value}</span>
        {sub && <span className="text-muted text-xs">{sub}</span>}
      </Card.Content>
    </Card>
  );
}

export function Panel({
  title,
  action,
  children,
  footer,
}: {
  title: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <Card variant="default">
      <Card.Header className="flex-row items-center justify-between gap-3">
        <Card.Title className="text-base font-medium">{title}</Card.Title>
        {action}
      </Card.Header>
      <Card.Content>{children}</Card.Content>
      {footer && <Card.Footer className="text-muted text-xs">{footer}</Card.Footer>}
    </Card>
  );
}

export function DataList({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="flex flex-col gap-2">
      {rows.map(([term, value]) => (
        <div key={term} className="flex items-baseline justify-between gap-4">
          <dt className="text-muted text-sm">{term}</dt>
          <dd className="tabular text-sm">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Ledger({ rows }: { rows: [string, number | null, number | null][] }) {
  return (
    <Table variant="secondary">
      <Table.ScrollContainer>
        <Table.Content aria-label="Token and cost ledger">
          <Table.Header>
            <Table.Column isRowHeader>Service</Table.Column>
            <Table.Column>Tokens</Table.Column>
            <Table.Column>API cost</Table.Column>
          </Table.Header>
          <Table.Body>
            {rows.map(([service, tokens, cost]) => (
              <Table.Row key={service}>
                <Table.Cell>{service}</Table.Cell>
                <Table.Cell className="tabular">{number(tokens)}</Table.Cell>
                <Table.Cell className="tabular">{dollars(cost)}</Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Content>
      </Table.ScrollContainer>
    </Table>
  );
}

/** Two-column key/value grid for the dense per-run facts. */
export function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-8 gap-y-3 sm:grid-cols-2">
      {rows.map(([term, value]) => (
        <div key={term} className="flex flex-col gap-0.5">
          <dt className="text-muted text-xs">{term}</dt>
          <dd className="text-sm break-all">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-muted text-xs font-medium tracking-wide uppercase">{title}</h3>
      {children}
    </section>
  );
}

/** Which of the three upstream services this run actually paid for. */
export function Pipeline({ decision }: { decision: Decision }) {
  const steps: [string, boolean][] = [
    ['Embedding', decision.embeddingCalled],
    ['Verifier', decision.verifierCalled],
    ['Upstream', decision.upstreamCalled],
  ];

  return (
    <div className="flex flex-wrap gap-2">
      {steps.map(([name, called]) => (
        <Chip key={name} size="sm" variant={called ? 'soft' : 'tertiary'}>
          {name} {called ? 'called' : 'skipped'}
        </Chip>
      ))}
    </div>
  );
}

export function UsageTable({ rows }: { rows: [string, Usage | number | undefined][] }) {
  const present = rows.filter(([, v]) => v != null);

  if (!present.length)
    return <p className="text-muted text-sm">No token usage was reported for this run.</p>;

  return (
    <Table variant="secondary">
      <Table.ScrollContainer>
        <Table.Content aria-label="Token usage" className="min-w-[440px]">
          <Table.Header>
            <Table.Column isRowHeader>Source</Table.Column>
            <Table.Column>Prompt</Table.Column>
            <Table.Column>Completion</Table.Column>
            <Table.Column>Total</Table.Column>
          </Table.Header>
          <Table.Body>
            {present.map(([label, value]) => (
              <Table.Row key={label}>
                <Table.Cell>{label}</Table.Cell>
                <Table.Cell className="tabular">
                  {typeof value === 'object' ? number(value.prompt_tokens) : '—'}
                </Table.Cell>
                <Table.Cell className="tabular">
                  {typeof value === 'object' ? number(value.completion_tokens) : '—'}
                </Table.Cell>
                <Table.Cell className="tabular">
                  {number(typeof value === 'object' ? value.total_tokens : value)}
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Content>
      </Table.ScrollContainer>
    </Table>
  );
}

export function Empty({ title, text }: { title: string; text: string }) {
  return (
    <div className="flex flex-col items-center gap-1 px-4 py-12 text-center">
      <p className="text-sm font-medium">{title}</p>
      <p className="text-muted max-w-sm text-sm">{text}</p>
    </div>
  );
}

export function StatusBars({
  statuses,
  total,
}: {
  statuses: Record<string, number>;
  total: number;
}) {
  const entries = Object.entries(statuses);

  if (!entries.length)
    return (
      <Empty title="No traffic yet" text="Outcomes appear once the proxy handles a request." />
    );

  return (
    <div className="flex flex-col gap-4">
      {entries.map(([status, count]) => (
        <ProgressBar
          key={status}
          aria-label={status}
          value={total ? (count / total) * 100 : 0}
          size="sm"
        >
          <div className="mb-1.5 flex items-baseline justify-between gap-4">
            <span className="text-sm">{status}</span>
            <span className="tabular text-muted text-xs">{count}</span>
          </div>
          <ProgressBar.Track>
            <ProgressBar.Fill />
          </ProgressBar.Track>
        </ProgressBar>
      ))}
    </div>
  );
}

/**
 * Only an exact-key hit is "Exact"; every other outcome without a scored
 * candidate has no match to report.
 */
const match = (d: Decision) =>
  d.probability != null ? probability(d.probability) : d.status === 'exact-hit' ? 'Exact' : '—';

/** Compact initials for the services a run called: E(mbedding), V(erifier), U(pstream). */
const work = (d: Decision) =>
  [d.embeddingCalled && 'E', d.verifierCalled && 'V', d.upstreamCalled && 'U']
    .filter(Boolean)
    .join(' · ') || 'none';

export function DecisionTable({
  rows,
  select,
}: {
  rows: Decision[];
  select: (d: Decision) => void;
}) {
  if (!rows.length)
    return (
      <Empty
        title="No decisions recorded"
        text="Point an application at the proxy. Every lookup is recorded here."
      />
    );

  return (
    <Table variant="secondary">
      <Table.ScrollContainer>
        <Table.Content aria-label="Decisions" className="min-w-[860px]">
          <Table.Header>
            <Table.Column isRowHeader>Decision</Table.Column>
            <Table.Column>Application</Table.Column>
            <Table.Column>Outcome</Table.Column>
            <Table.Column>Match</Table.Column>
            <Table.Column>Work</Table.Column>
            <Table.Column>Lookup</Table.Column>
            <Table.Column>Total</Table.Column>
            <Table.Column>Time</Table.Column>
          </Table.Header>
          <Table.Body>
            {rows.map((d) => (
              <Table.Row key={d.id}>
                <Table.Cell>
                  <Button
                    size="sm"
                    variant="ghost"
                    className="tabular -mx-2 h-auto px-2 py-1"
                    onPress={() => select(d)}
                  >
                    {short(d.id)}
                  </Button>
                </Table.Cell>
                <Table.Cell>
                  <span className="block">{d.application}</span>
                  <span className="text-muted text-xs">{d.model}</span>
                </Table.Cell>
                <Table.Cell>
                  <Chip size="sm" variant="soft" color={chipColor(d.status)}>
                    {d.status}
                  </Chip>
                </Table.Cell>
                <Table.Cell className="tabular">{match(d)}</Table.Cell>
                <Table.Cell className="text-muted text-xs">{work(d)}</Table.Cell>
                <Table.Cell className="tabular">{ms(d.lookupMs)}</Table.Cell>
                <Table.Cell className="tabular">{ms(d.durationMs)}</Table.Cell>
                <Table.Cell className="tabular text-muted">{time(d.at)}</Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Content>
      </Table.ScrollContainer>
    </Table>
  );
}

export function Code({ value }: { value: unknown }) {
  return (
    <pre className="bg-surface-secondary text-foreground max-h-96 overflow-auto rounded-md p-3 font-mono text-xs leading-relaxed">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}
