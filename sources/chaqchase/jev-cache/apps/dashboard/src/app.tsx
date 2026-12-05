import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  AlertDialog,
  Button,
  Card,
  Chip,
  Input,
  Label,
  ListBox,
  Select,
  Spinner,
  Table,
  Tabs,
  TextField,
} from '@heroui/react';
import {
  Code,
  DataList,
  DecisionTable,
  Empty,
  Facts,
  Ledger,
  Panel,
  Pipeline,
  Section,
  Stat,
  StatusBars,
  UsageTable,
  Wordmark,
} from './components';
import {
  age,
  chipColor,
  dollars,
  ms,
  number,
  percent,
  probability,
  short,
  stamp,
  time,
} from './format';
import {
  OUTCOMES,
  type Decision,
  type Entry,
  type Label as DecisionLabel,
  type Summary,
} from './types';

const TABS = [
  { id: 'overview', name: 'Overview' },
  { id: 'decisions', name: 'Decisions' },
  { id: 'entries', name: 'Entries' },
  { id: 'config', name: 'Config' },
];

export function App() {
  const [token, setToken] = useState('');
  const [draft, setDraft] = useState('');
  const [tab, setTab] = useState('overview');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [config, setConfig] = useState<any>(null);
  const [labels, setLabels] = useState<DecisionLabel[]>([]);
  const [selected, setSelected] = useState<Decision | null>(null);
  const [entryDetail, setEntryDetail] = useState<any>(null);
  const [filter, setFilter] = useState('');
  const [updated, setUpdated] = useState<Date | null>(null);

  const api = useCallback(
    async (path: string, init: RequestInit = {}) => {
      const r = await fetch('/admin/api' + path, {
        ...init,
        headers: {
          authorization: `Bearer ${token}`,
          ...(init.body ? { 'content-type': 'application/json' } : {}),
        },
      });

      if (r.status === 401) {
        setToken('');
        throw new Error('Operator key was rejected. Enter a valid key.');
      }
      if (!r.ok)
        throw new Error(`Request failed (${r.status}). Check service connectivity and try again.`);

      return r.json();
    },
    [token],
  );

  const refresh = useCallback(async () => {
    if (!token) return;
    setBusy(true);
    try {
      const [s, d, e, c, l] = await Promise.all(
        ['/metrics', '/decisions', '/entries', '/config', '/labels'].map((p) => api(p)),
      );

      setSummary(s);
      setDecisions(d);
      setEntries(e);
      setConfig(c);
      setLabels(l);
      setUpdated(new Date());
      setError('');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [token, api]);

  useEffect(() => {
    void refresh();
    const timer = setInterval(() => void refresh(), 10000);

    return () => clearInterval(timer);
  }, [refresh]);

  async function act(work: () => Promise<unknown>, message: string) {
    setBusy(true);
    try {
      await work();
      setNotice(message);
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function signOut() {
    setToken('');
    setDraft('');
    setSummary(null);
    setDecisions([]);
    setEntries([]);
    setLabels([]);
    setSelected(null);
    setEntryDetail(null);
    setConfig(null);
    setUpdated(null);
  }

  if (!token) return <SignIn draft={draft} setDraft={setDraft} onSubmit={setToken} error={error} />;

  const visible = decisions.filter((d) => !filter || d.status === filter);

  return (
    <div className="bg-background text-foreground min-h-full">
      <header className="border-border sticky top-0 z-20 border-b backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
          <Wordmark className="text-sm" />
          <div className="flex items-center gap-2">
            <span className="text-muted hidden text-xs sm:inline">
              {updated ? `Updated ${updated.toLocaleTimeString()}` : 'Connecting'}
            </span>
            <Button size="sm" variant="ghost" isPending={busy} onPress={() => void refresh()}>
              Refresh
            </Button>
            <Button size="sm" variant="ghost" onPress={signOut}>
              Sign out
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
        <Tabs
          variant="secondary"
          align="start"
          selectedKey={tab}
          onSelectionChange={(key) => {
            setTab(String(key));
            setSelected(null);
            setEntryDetail(null);
          }}
        >
          <Tabs.ListContainer>
            <Tabs.List aria-label="Sections" className="w-fit min-w-0">
              {TABS.map((t) => (
                <Tabs.Tab key={t.id} id={t.id} className="w-auto">
                  {t.name}
                  <Tabs.Indicator />
                </Tabs.Tab>
              ))}
            </Tabs.List>
          </Tabs.ListContainer>

          <div className="flex flex-col gap-4 pt-6">
            {error && (
              <Alert status="danger">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Description>{error}</Alert.Description>
                </Alert.Content>
              </Alert>
            )}
            {notice && (
              <Alert status="success">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Description role="status">{notice}</Alert.Description>
                </Alert.Content>
                <Button size="sm" variant="ghost" onPress={() => setNotice('')}>
                  Dismiss
                </Button>
              </Alert>
            )}
            {config?.jev.model.startsWith('offline-') && (
              <Alert status="warning">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Description>
                    Offline demo. Provider decisions and usage are simulated.
                  </Alert.Description>
                </Alert.Content>
              </Alert>
            )}

            <Tabs.Panel id="overview">
              {summary ? (
                <Overview summary={summary} decisions={decisions} onOpen={setTab} />
              ) : (
                <Loading />
              )}
            </Tabs.Panel>

            <Tabs.Panel id="decisions">
              <Decisions
                rows={visible}
                filter={filter}
                setFilter={setFilter}
                selected={selected}
                setSelected={setSelected}
                labels={labels}
                busy={busy}
                onLabel={(decisionId, candidateId, label) =>
                  void act(
                    () =>
                      api('/labels', {
                        method: 'POST',
                        body: JSON.stringify({
                          decisionId,
                          candidateId,
                          label,
                        }),
                      }),
                    'Label saved.',
                  )
                }
              />
            </Tabs.Panel>

            <Tabs.Panel id="entries">
              <Entries
                entries={entries}
                detail={entryDetail}
                closeDetail={() => setEntryDetail(null)}
                open={(id) =>
                  void api('/entries/' + id)
                    .then(setEntryDetail)
                    .catch((e) => setError((e as Error).message))
                }
                invalidate={(id) =>
                  void act(() => api('/entries/' + id, { method: 'DELETE' }), 'Entry invalidated.')
                }
                invalidateNamespace={(namespace) =>
                  void act(
                    () =>
                      api('/invalidate', {
                        method: 'POST',
                        body: JSON.stringify({ namespace }),
                      }),
                    'Namespace invalidated.',
                  )
                }
              />
            </Tabs.Panel>

            <Tabs.Panel id="config">
              {config ? (
                <Panel
                  title="Effective configuration"
                  action={
                    <Chip size="sm" variant="soft">
                      Read only
                    </Chip>
                  }
                  footer="Credentials are read from environment variables and never sent to this console."
                >
                  <Code value={config} />
                </Panel>
              ) : (
                <Loading />
              )}
            </Tabs.Panel>
          </div>
        </Tabs>
      </main>
    </div>
  );
}

function Loading() {
  return (
    <div className="flex items-center gap-2 py-12">
      <Spinner size="sm" />
      <span className="text-muted text-sm" role="status">
        Loading
      </span>
    </div>
  );
}

function SignIn({
  draft,
  setDraft,
  onSubmit,
  error,
}: {
  draft: string;
  setDraft: (v: string) => void;
  onSubmit: (v: string) => void;
  error: string;
}) {
  return (
    <div className="bg-background text-foreground flex min-h-full items-center justify-center px-4">
      <Card variant="default" className="w-full max-w-sm">
        <Card.Header>
          <Card.Title>
            <Wordmark className="text-base" />
          </Card.Title>
          <Card.Description>Operator console</Card.Description>
        </Card.Header>
        <Card.Content>
          <form
            className="flex flex-col gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              onSubmit(draft);
              setDraft('');
            }}
          >
            <TextField isRequired value={draft} onChange={setDraft} autoComplete="off">
              <Label>Operator key</Label>
              <Input type="password" placeholder="JEV_OPERATOR_KEY" />
            </TextField>
            <Button type="submit" fullWidth>
              Open console
            </Button>
            {error && (
              <Alert status="danger">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Description>{error}</Alert.Description>
                </Alert.Content>
              </Alert>
            )}
          </form>
        </Card.Content>
        <Card.Footer className="text-muted text-xs">
          The key stays in this tab and is never stored.
        </Card.Footer>
      </Card>
    </div>
  );
}

function Overview({
  summary,
  decisions,
  onOpen,
}: {
  summary: Summary;
  decisions: Decision[];
  onOpen: (tab: string) => void;
}) {
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          label="Requests"
          value={number(summary.requests)}
          sub={`${summary.upstreamCalls} upstream calls`}
        />
        <Stat
          label="Hit rate"
          value={percent(summary.hitRate)}
          sub={`${summary.hits} served from cache`}
        />
        <Stat
          label="Tokens avoided"
          value={number(summary.tokens.avoided)}
          sub="Upstream generation"
        />
        <Stat
          label="Net savings"
          value={dollars(summary.estimatedNetSavings)}
          sub="After embedding and Jev cost"
        />
      </div>

      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
        <Panel
          title="Outcomes"
          action={
            <Chip size="sm" variant="soft">
              {summary.window.count} records
            </Chip>
          }
          footer={`Window capacity ${summary.window.capacity.toLocaleString()}`}
        >
          <StatusBars statuses={summary.statuses} total={summary.requests} />
        </Panel>

        <div className="flex flex-col gap-4">
          <Panel title="Latency">
            <DataList
              rows={[
                ['Lookup p50', ms(summary.latency.lookupP50)],
                ['Lookup p95', ms(summary.latency.lookupP95)],
                ['End-to-end p50', ms(summary.latency.totalP50)],
                ['End-to-end p95', ms(summary.latency.totalP95)],
              ]}
            />
          </Panel>

          <Panel
            title="Shadow mode"
            action={
              <Chip size="sm" variant="soft" color="warning">
                Observed only
              </Chip>
            }
            footer="Shadow requests still call the upstream model."
          >
            <DataList
              rows={[
                ['Proposed hits', number(summary.shadowHits)],
                ['Potential tokens avoided', number(summary.tokens.hypothetical)],
                ['Potential savings', dollars(summary.costs.hypothetical)],
              ]}
            />
          </Panel>
        </div>
      </div>

      <Panel
        title="Token and cost ledger"
        footer={
          summary.incompleteAccounting
            ? 'Some failed calls have unknown costs.'
            : 'Based on reported usage and configured prices.'
        }
      >
        <Ledger
          rows={[
            ['Upstream generation', summary.tokens.upstream, summary.costs.upstream],
            ['Embedding retrieval', summary.tokens.embedding, summary.costs.embedding],
            ['Jev verification', summary.tokens.jev, summary.costs.jev],
          ]}
        />
      </Panel>

      <Panel
        title="Recent decisions"
        action={
          <Button size="sm" variant="ghost" onPress={() => onOpen('decisions')}>
            View all
          </Button>
        }
      >
        <DecisionTable rows={decisions.slice(0, 5)} select={() => onOpen('decisions')} />
      </Panel>
    </div>
  );
}

function Decisions({
  rows,
  filter,
  setFilter,
  selected,
  setSelected,
  labels,
  busy,
  onLabel,
}: {
  rows: Decision[];
  filter: string;
  setFilter: (v: string) => void;
  selected: Decision | null;
  setSelected: (d: Decision | null) => void;
  labels: DecisionLabel[];
  busy: boolean;
  onLabel: (decisionId: string, candidateId: string, label: string) => void;
}) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <Select
          className="w-56"
          value={filter || 'all'}
          onChange={(v) => setFilter(v === 'all' ? '' : String(v))}
        >
          <Label>Outcome</Label>
          <Select.Trigger>
            <Select.Value />
            <Select.Indicator />
          </Select.Trigger>
          <Select.Popover>
            <ListBox>
              <ListBox.Item id="all" textValue="All outcomes">
                All outcomes
                <ListBox.ItemIndicator />
              </ListBox.Item>
              {OUTCOMES.map((s) => (
                <ListBox.Item key={s} id={s} textValue={s}>
                  {s}
                  <ListBox.ItemIndicator />
                </ListBox.Item>
              ))}
            </ListBox>
          </Select.Popover>
        </Select>
        <span className="text-muted tabular pb-2.5 text-sm">{rows.length} decisions</span>
      </div>

      <Card variant="default">
        <Card.Content>
          <DecisionTable rows={rows} select={setSelected} />
        </Card.Content>
      </Card>

      {selected && (
        <Panel
          title={
            <>
              Decision <span className="tabular">{short(selected.id)}</span>
            </>
          }
          action={
            <Button size="sm" variant="ghost" onPress={() => setSelected(null)}>
              Close
            </Button>
          }
        >
          <div className="flex flex-col gap-6">
            <div className="flex flex-wrap items-center gap-2">
              <Chip size="sm" variant="soft" color={chipColor(selected.status)}>
                {selected.status}
              </Chip>
              <span className="text-muted text-sm">
                {selected.reason ?? 'Reuse threshold satisfied'}
              </span>
            </div>

            {selected.error && (
              <Alert status="danger">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Description>{selected.error}</Alert.Description>
                </Alert.Content>
              </Alert>
            )}

            <Section title="Request">
              <Facts
                rows={[
                  ['Decision id', <span className="tabular">{selected.id}</span>],
                  ['Started', stamp(selected.at)],
                  ['Application', selected.application],
                  ['Model', selected.model],
                  ['Mode', selected.mode],
                  ['Policy version', selected.policyVersion],
                  ['Namespace', <span className="tabular text-xs">{selected.namespace}</span>],
                  [
                    'Reused entry',
                    selected.candidateId ? (
                      <span className="tabular">{selected.candidateId}</span>
                    ) : (
                      'None'
                    ),
                  ],
                ]}
              />
            </Section>

            <Section title="Verification">
              <Facts
                rows={[
                  ['Verifier model', selected.verifierModel],
                  ['Threshold', <span className="tabular">{selected.threshold}</span>],
                  [
                    'Reuse probability',
                    <span className="tabular">{probability(selected.probability)}</span>,
                  ],
                  [
                    'Candidates retrieved',
                    <span className="tabular">{selected.candidates.length}</span>,
                  ],
                ]}
              />
            </Section>

            <Section title="Timing">
              <Facts
                rows={[
                  ['Cache lookup', <span className="tabular">{ms(selected.lookupMs)}</span>],
                  ['End to end', <span className="tabular">{ms(selected.durationMs)}</span>],
                  [
                    'Outside lookup',
                    <span className="tabular">
                      {ms(Math.max(0, selected.durationMs - selected.lookupMs))}
                    </span>,
                  ],
                ]}
              />
            </Section>

            <Section title="Work performed">
              <Pipeline decision={selected} />
            </Section>

            <Section title="Token usage">
              <UsageTable
                rows={[
                  ['Upstream generation', selected.upstreamUsage],
                  ['Avoided generation', selected.avoidedUsage],
                  ['Potential (shadow)', selected.hypotheticalUsage],
                  ['Embedding', selected.embeddingTokens],
                  ['Verifier input', selected.verifierTokens],
                  ['Verifier output', selected.verifierOutputTokens],
                ]}
              />
            </Section>

            <Section title="Conversation">
              {selected.payload ? (
                <details>
                  <summary className="cursor-pointer text-sm">Incoming request</summary>
                  <div className="pt-2">
                    <Code value={selected.payload.request} />
                  </div>
                </details>
              ) : (
                <p className="text-muted text-sm">
                  Payload retention is off. Conversation text was not kept in this record.
                </p>
              )}
            </Section>

            {selected.candidates.length ? (
              <Section title="Candidates">
                {selected.candidates.map((c) => {
                  const payload = selected.payload?.candidates.find((v) => v.id === c.id);

                  return (
                    <div key={c.id} className="border-separator flex flex-col gap-2 border-t pt-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <p className="tabular text-sm">
                            {short(c.id)}
                            {c.id === selected.candidateId && (
                              <Chip size="sm" variant="soft" color="success" className="ml-2">
                                reused
                              </Chip>
                            )}
                          </p>
                          <p className="text-muted text-xs">
                            {probability(c.probability)} reuse probability · {age(c.ageMs)} old
                          </p>
                        </div>
                        <div className="flex gap-2">
                          {['reusable', 'not-reusable', 'uncertain'].map((label) => {
                            const chosen = labels.some(
                              (l) =>
                                l.decisionId === selected.id &&
                                l.candidateId === c.id &&
                                l.label === label,
                            );

                            return (
                              <Button
                                key={label}
                                size="sm"
                                variant={chosen ? 'primary' : 'outline'}
                                isDisabled={busy}
                                onPress={() => onLabel(selected.id, c.id, label)}
                              >
                                {label}
                              </Button>
                            );
                          })}
                        </div>
                      </div>
                      {payload && (
                        <details>
                          <summary className="cursor-pointer text-sm">
                            Cached conversation and answer
                          </summary>
                          <div className="pt-2">
                            <Code value={payload} />
                          </div>
                        </details>
                      )}
                    </div>
                  );
                })}
              </Section>
            ) : (
              <Section title="Candidates">
                <p className="text-muted text-sm">No candidates reached verification.</p>
              </Section>
            )}
          </div>
        </Panel>
      )}
    </div>
  );
}

function Entries({
  entries,
  detail,
  open,
  closeDetail,
  invalidate,
  invalidateNamespace,
}: {
  entries: Entry[];
  detail: any;
  open: (id: string) => void;
  closeDetail: () => void;
  invalidate: (id: string) => void;
  invalidateNamespace: (namespace: string) => void;
}) {
  return (
    <div className="flex flex-col gap-4">
      <Card variant="default">
        <Card.Content>
          {entries.length ? (
            <EntryTable entries={entries} open={open} invalidate={invalidate} />
          ) : (
            <Empty
              title="No cached answers"
              text="Completed answers appear here until their TTL expires."
            />
          )}
        </Card.Content>
      </Card>

      {detail && (
        <Panel
          title={
            <>
              Stored answer <span className="tabular">{short(detail.id)}</span>
            </>
          }
          action={
            <Button size="sm" variant="ghost" onPress={closeDetail}>
              Close
            </Button>
          }
        >
          <div className="flex flex-col gap-4">
            <Code value={detail} />
            <div>
              <AlertDialog>
                <Button size="sm" variant="danger">
                  Invalidate namespace
                </Button>
                <AlertDialog.Backdrop>
                  <AlertDialog.Container>
                    <AlertDialog.Dialog>
                      {({ close }) => (
                        <>
                          <AlertDialog.Header>
                            <AlertDialog.Icon status="danger" />
                            <AlertDialog.Heading>Invalidate namespace</AlertDialog.Heading>
                          </AlertDialog.Header>
                          <AlertDialog.Body>
                            Every cached answer in this namespace is removed. Requests fall through
                            to the upstream model until the cache refills.
                          </AlertDialog.Body>
                          <AlertDialog.Footer>
                            <Button variant="tertiary" onPress={close}>
                              Cancel
                            </Button>
                            <Button
                              variant="danger"
                              onPress={() => {
                                close();
                                invalidateNamespace(detail.namespace);
                              }}
                            >
                              Invalidate
                            </Button>
                          </AlertDialog.Footer>
                        </>
                      )}
                    </AlertDialog.Dialog>
                  </AlertDialog.Container>
                </AlertDialog.Backdrop>
              </AlertDialog>
            </div>
          </div>
        </Panel>
      )}
    </div>
  );
}

function EntryTable({
  entries,
  open,
  invalidate,
}: {
  entries: Entry[];
  open: (id: string) => void;
  invalidate: (id: string) => void;
}) {
  const now = Date.now();

  return (
    <Table variant="secondary">
      <Table.ScrollContainer>
        <Table.Content aria-label="Cache entries" className="min-w-[720px]">
          <Table.Header>
            <Table.Column isRowHeader>Entry</Table.Column>
            <Table.Column>Model</Table.Column>
            <Table.Column>Namespace</Table.Column>
            <Table.Column>Created</Table.Column>
            <Table.Column>Expires</Table.Column>
            <Table.Column>TTL left</Table.Column>
            <Table.Column>Actions</Table.Column>
          </Table.Header>
          <Table.Body>
            {entries.map((e) => (
              <Table.Row key={e.id}>
                <Table.Cell>
                  <Button
                    size="sm"
                    variant="ghost"
                    className="tabular -mx-2 h-auto px-2 py-1"
                    onPress={() => open(e.id)}
                  >
                    {short(e.id)}
                  </Button>
                </Table.Cell>
                <Table.Cell>{e.model}</Table.Cell>
                <Table.Cell className="text-muted">{short(e.namespace)}</Table.Cell>
                <Table.Cell className="tabular">{time(e.createdAt)}</Table.Cell>
                <Table.Cell className="tabular">{time(e.expiresAt)}</Table.Cell>
                <Table.Cell className="tabular text-muted">
                  {e.expiresAt > now ? age(e.expiresAt - now) : 'expired'}
                </Table.Cell>
                <Table.Cell>
                  <Button size="sm" variant="ghost" onPress={() => invalidate(e.id)}>
                    Invalidate
                  </Button>
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Content>
      </Table.ScrollContainer>
    </Table>
  );
}
