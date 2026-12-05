import { JevCache } from '@chaqchase/jev-cache-core';
import { MemoryStore } from '@chaqchase/jev-cache-stores';
import { JevDecisionProvider, OpenAIEmbeddingProvider } from '@chaqchase/jev-cache-providers';

const store = new MemoryStore();

const cache = new JevCache({
  store,
  audit: store,
  embedding: new OpenAIEmbeddingProvider({
    apiKey: process.env.OPENAI_API_KEY!,
    model: 'text-embedding-3-small',
    dimensions: 1536,
  }),
  verifier: new JevDecisionProvider({ apiKey: process.env.TYPESAFE_API_KEY! }),
  policy: { mode: 'shadow' },
});

// Supply an explicit upstream model and your application's generation function.
export { cache };
