import { defineConfig } from 'tsup';

export default defineConfig({
  entry: ['apps/proxy/src/cli.ts', 'apps/proxy/src/index.ts'],
  format: ['esm'],
  target: 'node22',
  outDir: 'dist',
  clean: true,
  splitting: false,
  noExternal: [/^@chaqchase\/jev-cache-/],
  sourcemap: true,
});
