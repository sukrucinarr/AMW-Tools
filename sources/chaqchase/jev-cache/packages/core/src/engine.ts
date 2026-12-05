import { randomUUID } from 'node:crypto';
import {
  admissible,
  cosine,
  eligibility,
  hash,
  namespaceFor,
  normalized,
  numericSignature,
  partitionFor,
  replayResponse,
  validUsage,
} from './canonical.js';
import {
  defaultPolicy,
  type AuditStore,
  type CacheEntry,
  type CacheStore,
  type ChatRequest,
  type ChatResponse,
  type DecisionProvider,
  type EmbeddingProvider,
  type Policy,
  type Scope,
  type Transaction,
} from './types.js';

export async function bounded<T>(
  work: (signal: AbortSignal) => Promise<T>,
  timeout: number,
  parent?: AbortSignal,
): Promise<T> {
  const controller = new AbortController();
  const abort = () => controller.abort(parent?.reason);
  parent?.addEventListener('abort', abort, { once: true });
  if (parent?.aborted) abort();
  const timer = setTimeout(() => controller.abort(new Error('lookup-timeout')), timeout);
  try {
    controller.signal.throwIfAborted();

    return await Promise.race([
      work(controller.signal),
      new Promise<never>((_, reject) =>
        controller.signal.addEventListener('abort', () => reject(controller.signal.reason), {
          once: true,
        }),
      ),
    ]);
  } finally {
    clearTimeout(timer);
    parent?.removeEventListener('abort', abort);
  }
}

export class JevCache {
  readonly policy: Policy;
  private positiveDecisions = new Map<
    string,
    { candidateId: string; probability: number; until: number; fingerprint: string }
  >();

  private decisions = new Map<
    string,
    { until: number; value: Awaited<ReturnType<DecisionProvider['evaluate']>> }
  >();

  constructor(
    readonly options: {
      store: CacheStore;
      embedding: EmbeddingProvider;
      verifier: DecisionProvider;
      audit?: AuditStore;
      policy?: Partial<Policy>;
      now?: () => number;
    },
  ) {
    this.policy = { ...defaultPolicy, ...options.policy };
  }

  private now() {
    return this.options.now?.() ?? Date.now();
  }

  async lookup(
    request: ChatRequest,
    scope: Scope,
    options: { signal?: AbortSignal; bypass?: boolean } = {},
  ): Promise<Transaction> {
    const start = this.now(),
      namespace = namespaceFor(scope),
      normalizedRequest = normalized(structuredClone(request));
    const allowed = eligibility(request);
    const tx: Transaction = {
      id: randomUUID(),
      startedAt: start,
      request: normalizedRequest,
      scope,
      namespace,
      exactKey: hash({
        namespace,
        scope: { ...scope, user: scope.shared ? '__shared__' : scope.user },
        policy: this.policy.version,
        request: normalizedRequest,
      }),
      partition: '',
      status: 'miss',
      decisions: [],
      candidates: [],
      lookupMs: 0,
      embeddingCalled: false,
      verifierCalled: false,
      ...allowed,
      signal: options.signal,
    };
    if (
      this.policy.mode === 'off' ||
      options.bypass ||
      (!scope.shared && !scope.user) ||
      !allowed.cacheable
    ) {
      tx.cacheable = false;
      tx.status = 'bypass';
      tx.reason =
        allowed.reason ??
        (this.policy.mode === 'off'
          ? 'mode-off'
          : options.bypass
            ? 'explicit-bypass'
            : 'missing-user-scope');

      return tx;
    }
    try {
      // Work on an isolated transaction: a timed-out adapter must never mutate the returned decision later.
      const result = await bounded(
        async (signal) => {
          const local = {
            ...tx,
            candidates: [] as CacheEntry[],
            decisions: [] as Transaction['decisions'],
          };
          const store = this.options.store;
          local.version = await store.version(namespace, tx.exactKey);
          signal.throwIfAborted();
          local.partition = partitionFor(
            normalizedRequest,
            scope,
            this.policy.version,
            local.version.generation,
            this.options.embedding.model,
          );
          const exact = await store.getExact(tx.exactKey);
          if (exact && (await this.valid(exact, local))) {
            local.selected = exact;
            local.vector = exact.vector;
            local.candidates = [exact];
            local.status = this.policy.mode === 'shadow' ? 'shadow-hit' : 'exact-hit';

            return local;
          }
          if (
            !local.semantic ||
            Buffer.byteLength(JSON.stringify(normalizedRequest)) > this.policy.maxSemanticBytes
          ) {
            local.reason = local.semantic ? 'semantic-context-budget' : 'exact-only-format';

            return local;
          }
          signal.throwIfAborted();
          const positiveKey = hash({
            exactKey: local.exactKey,
            partition: local.partition,
            model: this.options.verifier.model,
          });
          const positive = this.positiveDecisions.get(positiveKey);
          if (positive) {
            const candidate =
              positive.until > this.now() ? await store.get(positive.candidateId) : null;
            if (
              candidate &&
              hash({ request: candidate.request, response: candidate.response }) ===
                positive.fingerprint &&
              positive.probability >= this.policy.threshold &&
              (await this.valid(candidate, local))
            ) {
              local.selected = candidate;
              local.candidates = [candidate];
              local.decisions = [
                { candidateId: candidate.id, reuseProbability: positive.probability },
              ];
              local.status = this.policy.mode === 'shadow' ? 'shadow-hit' : 'semantic-hit';
              local.verifierTokens = local.verifierOutputTokens = 0;

              return local;
            }
            this.positiveDecisions.delete(positiveKey);
          }
          const directLimit = Math.min(this.policy.directCandidateLimit, this.policy.topK);
          const sample =
            directLimit && store.partitionEntries
              ? await store.partitionEntries(local.partition, directLimit + 1)
              : undefined;
          let candidates: CacheEntry[];
          if (sample && sample.length <= directLimit) {
            // Every compatible entry fits in the verifier batch. A vector cannot narrow it further.
            candidates = sample;
          } else {
            local.embeddingCalled = tx.embeddingCalled = true;
            const embedding = await this.options.embedding.embed(
              JSON.stringify(normalizedRequest.messages),
              signal,
            );
            signal.throwIfAborted();
            local.vector = embedding.vector;
            local.embeddingTokens = embedding.inputTokens;
            candidates = await store.search(local.partition, embedding.vector, this.policy.topK);
            // Small-partition entries were admitted without vectors. Include a bounded sample
            // during transition to vector search, without rewriting entries or extending TTL.
            for (const entry of sample ?? []) {
              if (entry.vector || candidates.some((c) => c.id === entry.id)) continue;
              const embedded = await this.options.embedding.embed(
                JSON.stringify(entry.request.messages),
                signal,
              );
              signal.throwIfAborted();
              local.embeddingTokens =
                local.embeddingTokens !== undefined && embedded.inputTokens !== undefined
                  ? local.embeddingTokens + embedded.inputTokens
                  : undefined;
              candidates.push({ ...entry, vector: embedded.vector });
            }
            candidates.sort(
              (a, b) =>
                cosine(b.vector!, embedding.vector) - cosine(a.vector!, embedding.vector) ||
                b.createdAt - a.createdAt ||
                a.id.localeCompare(b.id),
            );
            candidates = candidates.slice(0, this.policy.topK);
          }
          const beforeNumericGate = candidates.length;
          if (this.policy.rejectNumericChanges) {
            const signature = numericSignature(normalizedRequest);
            candidates = candidates.filter(
              (candidate) => numericSignature(candidate.request) === signature,
            );
          }
          const numericGateRejectedAll = beforeNumericGate > 0 && candidates.length === 0;
          const beforeOutputGate = candidates.length;
          candidates = candidates.filter(
            (candidate) =>
              this.policy.minSemanticCompletionTokens === 0 ||
              (validUsage(candidate.response.usage)?.completion_tokens ?? -1) >=
                this.policy.minSemanticCompletionTokens,
          );
          const gatedAllCandidates = beforeOutputGate > 0 && candidates.length === 0;
          const stateBytes = (entries: CacheEntry[]) =>
            Buffer.byteLength(
              JSON.stringify({
                incoming_request: normalizedRequest,
                candidates: entries.map((c) => ({
                  request: c.request,
                  response: c.response.choices[0].message,
                })),
              }),
            );
          for (const candidate of candidates)
            if (
              (await this.valid(candidate, local)) &&
              stateBytes([candidate]) <= this.policy.maxSemanticBytes
            )
              local.candidates.push(candidate);
          // Bound the whole verifier payload as well as each individual comparison, without truncation.
          while (
            local.candidates.length &&
            stateBytes(local.candidates) > this.policy.maxSemanticBytes
          )
            local.candidates.pop();
          if (!local.candidates.length) {
            local.reason = numericGateRejectedAll
              ? 'numeric-change'
              : gatedAllCandidates
                ? 'semantic-output-budget'
                : 'no-candidates';

            return local;
          }
          signal.throwIfAborted();
          const decisionKey = hash({
            exactKey: local.exactKey,
            partition: local.partition,
            model: this.options.verifier.model,
            candidates: local.candidates.map((c) => ({
              id: c.id,
              request: c.request,
              response: c.response,
            })),
          });
          const remembered = this.decisions.get(decisionKey);
          if (remembered && remembered.until <= this.now()) this.decisions.delete(decisionKey);
          const memo = remembered && remembered.until > this.now() ? remembered.value : undefined;
          if (!memo) local.verifierCalled = tx.verifierCalled = true;
          const result = memo
            ? {
                ...memo,
                inputTokens: 0,
                outputTokens: 0,
              }
            : await this.options.verifier.evaluate(
                { request: normalizedRequest, candidates: local.candidates },
                signal,
              );
          signal.throwIfAborted();
          const ids = new Set(local.candidates.map((c) => c.id));
          if (
            result.decisions.length !== ids.size ||
            new Set(result.decisions.map((d) => d.candidateId)).size !== ids.size ||
            result.decisions.some(
              (d) =>
                !ids.has(d.candidateId) ||
                !Number.isFinite(d.reuseProbability) ||
                d.reuseProbability < 0 ||
                d.reuseProbability > 1,
            )
          )
            throw new Error('invalid-verifier-result');
          if (!memo && this.policy.decisionCacheSize > 0) {
            while (this.decisions.size >= this.policy.decisionCacheSize)
              this.decisions.delete(this.decisions.keys().next().value!);
            this.decisions.set(decisionKey, {
              until: Math.min(...local.candidates.map((c) => c.expiresAt)),
              value: structuredClone(result),
            });
          }
          local.decisions = result.decisions;
          local.verifierTokens = result.inputTokens;
          local.verifierOutputTokens = result.outputTokens;
          const scores = new Map(result.decisions.map((d) => [d.candidateId, d.reuseProbability]));
          const passing = local.candidates
            .filter((c) => scores.get(c.id)! >= this.policy.threshold)
            .sort(
              (a, b) =>
                scores.get(b.id)! - scores.get(a.id)! ||
                b.createdAt - a.createdAt ||
                a.id.localeCompare(b.id),
            );
          for (const candidate of passing)
            if (await this.valid(candidate, local)) {
              local.selected = candidate;
              break;
            }
          if (local.selected && this.policy.decisionCacheSize > 0) {
            while (this.positiveDecisions.size >= this.policy.decisionCacheSize)
              this.positiveDecisions.delete(this.positiveDecisions.keys().next().value!);
            this.positiveDecisions.set(positiveKey, {
              candidateId: local.selected.id,
              fingerprint: hash({
                request: local.selected.request,
                response: local.selected.response,
              }),
              probability: scores.get(local.selected.id)!,
              until: local.selected.expiresAt,
            });
          }
          local.status = local.selected
            ? this.policy.mode === 'shadow'
              ? 'shadow-hit'
              : 'semantic-hit'
            : 'miss';
          local.reason = local.selected ? undefined : 'below-threshold';

          return local;
        },
        this.policy.lookupTimeoutMs,
        options.signal,
      );
      Object.assign(tx, result);
    } catch {
      options.signal?.throwIfAborted();
      tx.status = 'error-fallback';
      tx.reason = 'lookup-failed';
      tx.cacheable = false;
    }
    tx.lookupMs = this.now() - start;

    return tx;
  }

  private async valid(entry: CacheEntry, tx: Transaction): Promise<boolean> {
    if (
      entry.namespace !== tx.namespace ||
      entry.partition !== tx.partition ||
      entry.expiresAt <= this.now()
    )
      return false;
    const current = await this.options.store.version(entry.namespace, entry.exactKey);

    return (
      current.generation === entry.version.generation &&
      current.revision === entry.version.revision &&
      !!(await this.options.store.get(entry.id))
    );
  }

  async cached(tx: Transaction): Promise<ChatResponse | null> {
    if (this.policy.mode !== 'serve' || !tx.selected) return null;
    try {
      if (await bounded(() => this.valid(tx.selected!, tx), this.policy.lookupTimeoutMs, tx.signal))
        return replayResponse(tx.selected.response);
      tx.selected = undefined;
      tx.status = 'miss';
      tx.reason = 'invalidated-before-serve';
    } catch {
      tx.signal?.throwIfAborted();
      tx.selected = undefined;
      tx.status = 'error-fallback';
      tx.reason = 'recheck-failed';
    }

    return null;
  }

  async complete(
    tx: Transaction,
    response?: ChatResponse,
    options: { upstreamCalled: boolean; error?: string } = { upstreamCalled: true },
  ): Promise<void> {
    let error = options.error;
    if (
      options.upstreamCalled &&
      !error &&
      !tx.signal?.aborted &&
      response &&
      tx.cacheable &&
      tx.version &&
      admissible(response, this.policy.maxResponseBytes)
    ) {
      try {
        await bounded(
          async (signal) => {
            signal.throwIfAborted();
            await this.options.store.put({
              id: randomUUID(),
              namespace: tx.namespace,
              partition: tx.partition,
              exactKey: tx.exactKey,
              version: tx.version!,
              request: tx.request,
              response: structuredClone(response),
              createdAt: this.now(),
              expiresAt: this.now() + this.policy.ttlMs,
              vector: tx.vector,
            });
          },
          this.policy.lookupTimeoutMs,
          tx.signal,
        );
      } catch {
        error = 'cache-write-failed';
      }
    }
    const selectedUsage = validUsage(tx.selected?.response.usage);
    try {
      await bounded(
        async () =>
          this.options.audit?.record({
            id: tx.id,
            at: tx.startedAt,
            application: tx.scope.application,
            namespace: tx.namespace,
            model: tx.request.model,
            mode: this.policy.mode,
            status: tx.status,
            reason: tx.reason,
            policyVersion: this.policy.version,
            verifierModel: this.options.verifier.model,
            threshold: this.policy.threshold,
            candidateId: tx.selected?.id,
            probability: tx.decisions.find((d) => d.candidateId === tx.selected?.id)
              ?.reuseProbability,
            candidates: tx.candidates.map((c) => ({
              id: c.id,
              probability: tx.decisions.find((d) => d.candidateId === c.id)?.reuseProbability,
              ageMs: Math.max(0, tx.startedAt - c.createdAt),
            })),
            lookupMs: tx.lookupMs,
            durationMs: this.now() - tx.startedAt,
            upstreamCalled: options.upstreamCalled,
            upstreamUsage: options.upstreamCalled ? validUsage(response?.usage) : undefined,
            avoidedUsage: !options.upstreamCalled ? selectedUsage : undefined,
            hypotheticalUsage: tx.status === 'shadow-hit' ? selectedUsage : undefined,
            embeddingTokens: tx.embeddingTokens,
            verifierTokens: tx.verifierTokens,
            verifierOutputTokens: tx.verifierOutputTokens,
            embeddingCalled: tx.embeddingCalled,
            verifierCalled: tx.verifierCalled,
            error,
            payload: this.policy.retainPayloads
              ? {
                  request: tx.request,
                  candidates: tx.candidates.map((c) => ({
                    id: c.id,
                    request: c.request,
                    response: c.response,
                  })),
                }
              : undefined,
          }),
        this.policy.lookupTimeoutMs,
      );
    } catch {
      /* Observability must not interrupt inference. */
    }
  }

  async getOrCompute(input: {
    request: ChatRequest;
    scope: Scope;
    signal?: AbortSignal;
    bypass?: boolean;
    compute: (signal?: AbortSignal) => Promise<ChatResponse>;
  }): Promise<{ response: ChatResponse; cache: Transaction }> {
    const tx = await this.lookup(input.request, input.scope, input);
    const hit = await this.cached(tx);
    if (hit) {
      await this.complete(tx, hit, { upstreamCalled: false });

      return { response: hit, cache: tx };
    }
    try {
      const response = await input.compute(input.signal);
      await this.complete(tx, response);

      return { response, cache: tx };
    } catch (error) {
      await this.complete(tx, undefined, { upstreamCalled: true, error: 'upstream-failed' });
      throw error;
    }
  }
}
