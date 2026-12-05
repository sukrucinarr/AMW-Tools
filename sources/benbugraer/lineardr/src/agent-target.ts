/** A repository on a local or remote Herdr machine. */
export type Repository = { readonly cwd: string; readonly on: string | null };
/** Repository options from Linear's optional per-team mapping. */
export type RepositorySettings = {
  readonly repos: Readonly<Record<string, string>>;
  readonly repoChoices: ReadonlyArray<string>;
};

const expandHome = (path: string, home: string) => path.startsWith("~/") ? `${home}${path.slice(1)}` : path;

/** Parse optional, untrusted Linear repository settings without copying credentials. */
export function repositorySettings(input: unknown, home: string): RepositorySettings {
  if (typeof input !== "object" || input === null || Array.isArray(input)) return { repos: {}, repoChoices: [] };
  // SAFETY: the object shape has been checked; each property is still treated as unknown below.
  const config = input as Record<string, unknown>;
  const repos: Record<string, string> = {};
  if (typeof config.repos === "object" && config.repos !== null && !Array.isArray(config.repos)) {
    for (const [key, path] of Object.entries(config.repos)) {
      if (typeof path === "string" && path.trim()) repos[key.toUpperCase()] = expandHome(path.trim(), home);
    }
  }
  const repoChoices = Array.isArray(config.repoChoices) ? config.repoChoices.filter((path): path is string => typeof path === "string" && !!path.trim()).map((path) => expandHome(path.trim(), home)) : [];
  return { repos, repoChoices };
}

/** Build the exact repository choices accepted by the existing Herdr linear-agent dialog. */
export function agentRepositories(teamKey: string, location: Repository | null, settings: RepositorySettings, workspaceFolders: ReadonlyArray<Repository> = []): ReadonlyArray<Repository> {
  const mapped = settings.repos[teamKey.toUpperCase()];
  const primary = mapped ? { cwd: mapped, on: null } : location;
  const choices: Repository[] = primary ? [primary] : [];
  for (const candidate of [...workspaceFolders, ...settings.repoChoices.map((cwd) => ({ cwd, on: null }))]) {
    if (!choices.some((choice) => choice.cwd === candidate.cwd && choice.on === candidate.on)) choices.push(candidate);
  }
  return choices;
}
