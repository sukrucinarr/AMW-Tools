import {
  cosine,
  type AuditStore,
  type CacheEntry,
  type CacheStore,
  type DecisionRecord,
  type LabelRecord,
  type Version,
} from '@chaqchase/jev-cache-core';

export class MemoryStore implements CacheStore, AuditStore {
  private data = new Map<string, CacheEntry>();
  private exact = new Map<string, string>();
  private generations = new Map<string, number>();
  private revisions = new Map<string, number>();
  private events: DecisionRecord[] = [];
  private annotations = new Map<string, LabelRecord>();
  constructor(
    private maxEntries = 1000,
    private maxDecisions = 1000,
    private now = Date.now,
  ) {}

  async version(namespace: string, key: string): Promise<Version> {
    return {
      generation: this.generations.get(namespace) ?? 0,
      revision: this.revisions.get(key) ?? 0,
    };
  }

  async get(id: string) {
    const entry = this.data.get(id);
    if (!entry) return null;
    const v = await this.version(entry.namespace, entry.exactKey);
    if (
      entry.expiresAt <= this.now() ||
      v.generation !== entry.version.generation ||
      v.revision !== entry.version.revision
    ) {
      this.remove(id);

      return null;
    }

    return structuredClone(entry);
  }

  async getExact(key: string) {
    const id = this.exact.get(key);

    return id ? this.get(id) : null;
  }

  async put(entry: CacheEntry) {
    // No await between checking versions and publishing the entry.
    if (
      (this.generations.get(entry.namespace) ?? 0) !== entry.version.generation ||
      (this.revisions.get(entry.exactKey) ?? 0) !== entry.version.revision ||
      entry.expiresAt <= this.now()
    )
      return false;
    const old = this.exact.get(entry.exactKey);
    if (old) this.remove(old);
    this.data.set(entry.id, structuredClone(entry));
    this.exact.set(entry.exactKey, entry.id);
    while (this.data.size > this.maxEntries) this.remove(this.data.keys().next().value!);

    return true;
  }

  private remove(id: string) {
    const entry = this.data.get(id);
    if (entry && this.exact.get(entry.exactKey) === id) this.exact.delete(entry.exactKey);
    this.data.delete(id);
  }

  async delete(id: string) {
    const entry = this.data.get(id);
    if (entry) this.revisions.set(entry.exactKey, (this.revisions.get(entry.exactKey) ?? 0) + 1);
    this.remove(id);
  }

  async invalidate(namespace: string) {
    this.generations.set(namespace, (this.generations.get(namespace) ?? 0) + 1);
    for (const e of this.data.values()) if (e.namespace === namespace) this.remove(e.id);
  }

  async partitionEntries(partition: string, limit: number) {
    const found: CacheEntry[] = [];
    for (const id of [...this.data.keys()].reverse()) {
      const entry = await this.get(id);
      if (entry?.partition === partition) found.push(entry);
      if (found.length >= limit) break;
    }

    return found;
  }

  async search(partition: string, vector: number[], limit: number) {
    const all = await this.entries(this.maxEntries);

    return all
      .filter((e) => e.partition === partition && e.vector)
      .sort(
        (a, b) =>
          cosine(b.vector!, vector) - cosine(a.vector!, vector) || b.createdAt - a.createdAt,
      )
      .slice(0, limit);
  }

  async entries(limit = 100) {
    const found: CacheEntry[] = [];
    for (const id of [...this.data.keys()].reverse()) {
      const e = await this.get(id);
      if (e) found.push(e);
      if (found.length >= limit) break;
    }

    return found;
  }

  async record(event: DecisionRecord) {
    this.events.unshift(structuredClone(event));
    this.events.length = Math.min(this.events.length, this.maxDecisions);
  }

  async decisions(limit = 100) {
    return structuredClone(this.events.slice(0, limit));
  }

  async label(value: LabelRecord) {
    this.annotations.set(value.decisionId + ':' + value.candidateId, structuredClone(value));
  }

  async labels() {
    return structuredClone([...this.annotations.values()]);
  }
}
