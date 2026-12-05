import { createClient } from 'redis';
import type {
  AuditStore,
  CacheEntry,
  CacheStore,
  DecisionRecord,
  LabelRecord,
  Version,
} from '@chaqchase/jev-cache-core';

export class RedisStore implements CacheStore, AuditStore {
  private readonly client;
  private connectedOnce = false;
  constructor(
    url: string,
    private dimensions: number,
    private prefix = 'jev',
    private maxDecisions = 1000,
  ) {
    if (!/^[a-zA-Z0-9_]+$/.test(prefix)) throw new Error('Invalid Redis key prefix');
    this.client = createClient({
      url,
      socket: {
        connectTimeout: 2000,
        reconnectStrategy: (retries) =>
          !this.connectedOnce && retries > 3 ? false : Math.min(100 * retries, 2000),
      },
      disableOfflineQueue: true,
    });
    this.client.on('error', () => {});
    this.client.on('ready', () => {
      this.connectedOnce = true;
    });
  }

  private key(kind: string, value = '') {
    return `${this.prefix}:${kind}:${value}`;
  }

  get isOpen() {
    return this.client.isOpen;
  }

  async connect() {
    await this.client.connect();
    try {
      await this.client.sendCommand([
        'FT.CREATE',
        this.key('index'),
        'ON',
        'HASH',
        'PREFIX',
        '1',
        this.key('entry'),
        'SCHEMA',
        'partition',
        'TAG',
        'vector',
        'VECTOR',
        'HNSW',
        '6',
        'TYPE',
        'FLOAT32',
        'DIM',
        String(this.dimensions),
        'DISTANCE_METRIC',
        'COSINE',
      ]);
    } catch (error) {
      if (!String(error).includes('Index already exists')) throw error;
    }
    const asObject = (value: unknown): Record<string, unknown> =>
      Array.isArray(value)
        ? Object.fromEntries(
            Array.from({ length: value.length / 2 }, (_, i) => [
              String(value[i * 2]),
              value[i * 2 + 1],
            ]),
          )
        : (value as Record<string, unknown>);
    const info = asObject(await this.client.sendCommand(['FT.INFO', this.key('index')]));
    const vector = (info.attributes as unknown[])
      .map(asObject)
      .find((attribute) => attribute.attribute === 'vector');
    if (
      !vector ||
      Number(vector.dim) !== this.dimensions ||
      vector.distance_metric !== 'COSINE' ||
      vector.data_type !== 'FLOAT32'
    ) {
      await this.close();
      throw new Error(
        'Redis vector index configuration differs; use a new store.prefix for this embedding configuration',
      );
    }
  }

  async close() {
    if (this.client.isOpen) this.client.destroy();
  }

  async version(namespace: string, key: string): Promise<Version> {
    const [g, r] = await this.client.mGet([
      this.key('generation', namespace),
      this.key('revision', key),
    ]);

    return { generation: Number(g ?? 0), revision: Number(r ?? 0) };
  }

  async get(id: string): Promise<CacheEntry | null> {
    const json = await this.client.hGet(this.key('entry', id), 'json');
    if (!json) return null;
    const e = JSON.parse(json) as CacheEntry;
    const v = await this.version(e.namespace, e.exactKey);

    return e.expiresAt > Date.now() &&
      v.generation === e.version.generation &&
      v.revision === e.version.revision
      ? e
      : null;
  }

  async getExact(key: string) {
    const id = await this.client.get(this.key('exact', key));

    return id ? this.get(id) : null;
  }

  async put(entry: CacheEntry): Promise<boolean> {
    const vector = entry.vector
      ? Buffer.from(new Float32Array(entry.vector).buffer)
      : Buffer.alloc(0);
    const result = await this.client.sendCommand([
      'EVAL',
      `
      if tonumber(redis.call('GET',KEYS[1]) or '0') ~= tonumber(ARGV[1]) or tonumber(redis.call('GET',KEYS[2]) or '0') ~= tonumber(ARGV[2]) then return 0 end
      local now=redis.call('TIME'); if tonumber(ARGV[5]) <= tonumber(now[1])*1000+math.floor(tonumber(now[2])/1000) then return 0 end
      local old=redis.call('GET',KEYS[3]); if old then redis.call('DEL',ARGV[8]..old) end
      redis.call('HSET',KEYS[4],'json',ARGV[3],'partition',ARGV[4])
      if string.len(ARGV[7]) > 0 then redis.call('HSET',KEYS[4],'vector',ARGV[7]) end
      redis.call('PEXPIREAT',KEYS[4],ARGV[5]); redis.call('SET',KEYS[3],ARGV[6],'PXAT',ARGV[5]); return 1
    `,
      '4',
      this.key('generation', entry.namespace),
      this.key('revision', entry.exactKey),
      this.key('exact', entry.exactKey),
      this.key('entry', entry.id),
      String(entry.version.generation),
      String(entry.version.revision),
      JSON.stringify(entry),
      entry.partition,
      String(entry.expiresAt),
      entry.id,
      vector,
      this.key('entry'),
    ]);

    return Number(result) === 1;
  }

  async delete(id: string) {
    await this.client.eval(
      `local data=redis.call('HGET',KEYS[1],'json'); if not data then return 0 end
      local e=cjson.decode(data); redis.call('INCR',ARGV[1]..e.exactKey)
      if redis.call('GET',ARGV[2]..e.exactKey)==e.id then redis.call('DEL',ARGV[2]..e.exactKey) end
      redis.call('DEL',KEYS[1]); return 1`,
      { keys: [this.key('entry', id)], arguments: [this.key('revision'), this.key('exact')] },
    );
  }

  async invalidate(namespace: string) {
    await this.client.incr(this.key('generation', namespace));
  }

  async partitionEntries(partition: string, limit: number): Promise<CacheEntry[]> {
    if (!/^[a-f0-9]{64}$/.test(partition)) throw new Error('Invalid partition');
    const result = (await this.client.sendCommand([
      'FT.SEARCH',
      this.key('index'),
      `@partition:{${partition}}`,
      'RETURN',
      '1',
      'json',
      'LIMIT',
      '0',
      String(limit),
      'DIALECT',
      '2',
    ])) as unknown[];
    const entries: CacheEntry[] = [];
    for (let i = 2; i < result.length; i += 2) {
      const fields = result[i] as string[];
      const index = fields.indexOf('json');
      if (index >= 0) {
        const entry = JSON.parse(fields[index + 1]) as CacheEntry;
        const fresh = await this.get(entry.id);
        if (fresh) entries.push(fresh);
      }
    }

    return entries;
  }

  async search(partition: string, vector: number[], limit: number): Promise<CacheEntry[]> {
    if (!/^[a-f0-9]{64}$/.test(partition)) throw new Error('Invalid partition');
    if (vector.length !== this.dimensions) throw new Error('Embedding dimension mismatch');
    const result = (await this.client.sendCommand([
      'FT.SEARCH',
      this.key('index'),
      `(@partition:{${partition}})=>[KNN ${limit} @vector $vec AS distance]`,
      'PARAMS',
      '2',
      'vec',
      Buffer.from(new Float32Array(vector).buffer),
      'SORTBY',
      'distance',
      'ASC',
      'RETURN',
      '1',
      'json',
      'LIMIT',
      '0',
      String(limit),
      'DIALECT',
      '2',
    ])) as unknown[];
    const entries: CacheEntry[] = [];
    for (let i = 2; i < result.length; i += 2) {
      const fields = result[i] as string[];
      const index = fields.indexOf('json');
      if (index >= 0) {
        const e = JSON.parse(fields[index + 1]) as CacheEntry;
        const fresh = await this.get(e.id);
        if (fresh) entries.push(fresh);
      }
    }

    return entries;
  }

  async entries(limit = 100): Promise<CacheEntry[]> {
    const entries: CacheEntry[] = [];
    for await (const keys of this.client.scanIterator({
      MATCH: this.key('entry', '*'),
      COUNT: 100,
    })) {
      for (const key of keys) {
        const e = await this.get(key.slice(this.key('entry').length));
        if (e) entries.push(e);
        if (entries.length >= limit) return entries;
      }
    }

    return entries;
  }

  async record(event: DecisionRecord) {
    await this.client
      .multi()
      .lPush(this.key('decisions'), JSON.stringify(event))
      .lTrim(this.key('decisions'), 0, this.maxDecisions - 1)
      .exec();
  }

  async decisions(limit = 100) {
    const rows = await this.client.lRange(this.key('decisions'), 0, limit - 1);

    return rows.map((row) => JSON.parse(row) as DecisionRecord);
  }

  async label(value: LabelRecord) {
    await this.client.hSet(
      this.key('labels'),
      value.decisionId + ':' + value.candidateId,
      JSON.stringify(value),
    );
  }

  async labels() {
    return Object.values(await this.client.hGetAll(this.key('labels'))).map(
      (v) => JSON.parse(v) as LabelRecord,
    );
  }
}
