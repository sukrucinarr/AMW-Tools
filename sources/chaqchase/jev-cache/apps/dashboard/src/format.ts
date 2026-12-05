export const number = (n: number | null | undefined) =>
  n == null ? '—' : n.toLocaleString(undefined, { maximumFractionDigits: 1 });

export const dollars = (n: number | null | undefined) =>
  n == null
    ? '—'
    : new Intl.NumberFormat('en-US', {
        style: 'currency',
        currency: 'USD',
        maximumFractionDigits: 4,
      }).format(n);

export const ms = (n: number | null | undefined) => (n == null ? '—' : `${number(n)} ms`);

export const percent = (n: number) => `${(n * 100).toFixed(1)}%`;

export const short = (s: string) => s.slice(0, 8);

export const probability = (p: number | null | undefined) =>
  p == null ? 'Exact' : `${(p * 100).toFixed(2)}%`;

export const age = (ms: number) =>
  ms < 1000
    ? `${ms} ms`
    : ms < 60_000
      ? `${Math.round(ms / 1000)}s`
      : `${Math.round(ms / 60_000)}m`;

export const stamp = (at: number) => new Date(at).toLocaleString();

export const time = (at: number) => new Date(at).toLocaleTimeString();

export const chipColor = (status: string) =>
  status === 'shadow-hit'
    ? 'warning'
    : status.includes('hit')
      ? 'success'
      : status === 'error-fallback'
        ? 'danger'
        : 'default';
