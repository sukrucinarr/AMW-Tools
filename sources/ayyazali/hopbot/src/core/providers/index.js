// Which company runs a model. Claude models keep their plain ids
// ("claude-opus-5-5"); others are written "openai:<model>",
// "openrouter:<model>" (OpenRouter's ids already contain a slash, e.g.
// "openrouter:google/gemini-3-pro") or "custom:<model>": any server that speaks
// OpenAI's chat API, like Ollama or LM Studio running local models, at the
// address set in Settings. Each provider has its own API key (optional for custom).
import Anthropic from '@anthropic-ai/sdk';
import { OpenAICompatible } from './openai-compatible.js';

export const PROVIDERS = {
  anthropic: { label: 'Anthropic', env: 'ANTHROPIC_API_KEY', keyUrl: 'https://console.anthropic.com/settings/keys', keyHint: 'sk-ant-…' },
  openai: { label: 'OpenAI', env: 'OPENAI_API_KEY', keyUrl: 'https://platform.openai.com/api-keys', keyHint: 'sk-…', baseURL: 'https://api.openai.com/v1' },
  openrouter: { label: 'OpenRouter', env: 'OPENROUTER_API_KEY', keyUrl: 'https://openrouter.ai/settings/keys', keyHint: 'sk-or-…', baseURL: 'https://openrouter.ai/api/v1' },
  custom: { label: 'Local or custom', errorName: 'your model server', env: 'HOPBOT_CUSTOM_API_KEY', keyHint: 'Optional', keyOptional: true },
};

/** Well-known local servers, offered as shortcuts for the custom endpoint. */
export const LOCAL_SERVERS = [
  { name: 'Ollama', url: 'http://localhost:11434/v1' },
  { name: 'LM Studio', url: 'http://localhost:1234/v1' },
  { name: 'vLLM', url: 'http://localhost:8000/v1' },
];

/** A usable endpoint address ("http(s)://…", no trailing slash), or null. */
export function endpointURL(url) {
  const text = String(url ?? '').trim().replace(/\/+$/, '');
  if (!text || text.length > 300) return null;
  try {
    const parsed = new URL(text);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? text : null;
  } catch {
    return null;
  }
}
export const PROVIDER_IDS = Object.keys(PROVIDERS);

const MODEL_ID = /^[A-Za-z0-9][\w.:/@+-]{0,127}$/;

/** { provider, id } for a stored model id. */
export function parseModel(model) {
  const m = /^(openai|openrouter|custom):(.+)$/.exec(String(model ?? ''));
  return m ? { provider: m[1], id: m[2] } : { provider: 'anthropic', id: String(model ?? '') };
}

/** Whether `model` can be used: one of the Claude models, or any well-formed OpenAI or OpenRouter id. */
export function isModelId(model, claudeIds) {
  const { provider, id } = parseModel(model);
  return provider === 'anthropic' ? claudeIds.includes(id) : MODEL_ID.test(id);
}

export class MissingKeyError extends Anthropic.APIError {
  constructor(provider) {
    super(undefined, undefined, provider === 'custom' ? 'Set the address of your local or custom model server in Settings to use this model.' : `Add your ${PROVIDERS[provider]?.label ?? provider} API key in Settings to use this model.`, undefined);
    this.provider = provider;
  }
}

/** A stream that fails as soon as it's read (the agent loop expects errors there, not when starting). */
function failedStream(error) {
  return {
    async *[Symbol.asyncIterator]() {
      throw error;
    },
    finalMessage: () => Promise.reject(error),
  };
}

/**
 * A client with the Anthropic SDK's `beta.messages.stream()`, sending each
 * request to the provider its model belongs to.
 * @param {(provider: string) => string|null} getKey
 * @param {object} [options]
 * @param {() => string|null} [options.getEndpoint]  the custom endpoint's address
 */
export function createRouterClient(getKey, { fetch: fetchImpl = globalThis.fetch, getEndpoint = () => null } = {}) {
  return {
    beta: {
      messages: {
        stream(params, options = {}) {
          const { provider, id } = parseModel(params.model);
          if (provider === 'custom') {
            const baseURL = endpointURL(getEndpoint());
            if (!baseURL) return failedStream(new MissingKeyError('custom'));
            // Local servers ignore the key; some hosted ones need one.
            return new OpenAICompatible({ provider, label: PROVIDERS.custom.errorName, apiKey: getKey('custom') || 'none', baseURL, fetch: fetchImpl }).stream({ ...params, model: id }, { ...options, model: params.model });
          }
          const apiKey = getKey(provider);
          if (!apiKey) return failedStream(new MissingKeyError(provider));
          if (provider === 'anthropic') return new Anthropic({ apiKey }).beta.messages.stream(params, options);
          const p = PROVIDERS[provider];
          const headers = provider === 'openrouter' ? { 'x-title': 'HopBot', 'http-referer': 'https://hopbot.ai' } : {};
          return new OpenAICompatible({ provider, label: p.label, apiKey, baseURL: p.baseURL, headers, fetch: fetchImpl }).stream({ ...params, model: id }, { ...options, model: params.model });
        },
      },
    },
  };
}

// OpenAI lists every model the key can use; these are the ones that chat with tools.
const OPENAI_CHAT = /^(gpt-|o\d|chatgpt-)/;
const OPENAI_NOT_CHAT = /(audio|realtime|transcribe|tts|image|search|instruct|embedding|moderation|dall-e|whisper)/;

/**
 * The models a provider offers that can use tools, newest first:
 * [{ id, label, context? }] with ids in HopBot's form ("openai:gpt-5.1").
 */
export async function listModels(provider, apiKey, { fetch: fetchImpl = globalThis.fetch, signal, baseURL = null } = {}) {
  if (provider === 'custom') {
    const base = endpointURL(baseURL);
    if (!base) throw new MissingKeyError('custom');
    let res;
    try {
      res = await fetchImpl(`${base}/models`, { headers: apiKey ? { authorization: `Bearer ${apiKey}` } : {}, signal: signal ?? AbortSignal.timeout(8000) });
    } catch (cause) {
      throw Object.assign(new Anthropic.APIConnectionError({ message: `Couldn't reach ${base}`, cause }), { provider });
    }
    if (!res.ok) throw Object.assign(Anthropic.APIError.generate(res.status, (await res.json().catch(() => null))?.error, `HTTP ${res.status}`, res.headers), { provider });
    const { data = [] } = await res.json();
    // Local servers list only what's installed; there's no way to ask which can use tools.
    return data.filter((m) => typeof m?.id === 'string').map((m) => ({ id: `custom:${m.id}`, label: m.id }));
  }
  if (provider === 'openai') {
    if (!apiKey) throw new MissingKeyError('openai');
    const res = await fetchImpl(`${PROVIDERS.openai.baseURL}/models`, { headers: { authorization: `Bearer ${apiKey}` }, signal });
    if (!res.ok) throw Object.assign(Anthropic.APIError.generate(res.status, (await res.json().catch(() => null))?.error, `HTTP ${res.status}`, res.headers), { provider });
    const { data = [] } = await res.json();
    return data
      .filter((m) => OPENAI_CHAT.test(m.id) && !OPENAI_NOT_CHAT.test(m.id))
      .sort((a, b) => (b.created ?? 0) - (a.created ?? 0))
      .map((m) => ({ id: `openai:${m.id}`, label: m.id }));
  }
  if (provider === 'openrouter') {
    // The model list is public; the key is only needed to chat.
    const res = await fetchImpl(`${PROVIDERS.openrouter.baseURL}/models`, { headers: apiKey ? { authorization: `Bearer ${apiKey}` } : {}, signal });
    if (!res.ok) throw Object.assign(Anthropic.APIError.generate(res.status, null, `HTTP ${res.status}`, res.headers), { provider });
    const { data = [] } = await res.json();
    return data
      .filter((m) => Array.isArray(m.supported_parameters) && m.supported_parameters.includes('tools'))
      .sort((a, b) => (b.created ?? 0) - (a.created ?? 0))
      .map((m) => ({ id: `openrouter:${m.id}`, label: m.name ?? m.id, context: m.context_length ?? null }));
  }
  throw new Error(`no model list for ${provider}`);
}
