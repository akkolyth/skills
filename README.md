# Skills

A declarative skill manager. Keep sources and namespace selectors in Git; discover
upstream skills automatically and install exactly the locked selection. No copied
upstream skill contents belong in this repository.

Requires Python 3.10+, Git, and a POSIX filesystem supporting symlinks and `flock`.
The manager itself needs no Python packages. Runtime-enabled sources may require
additional tools and explicitly declared preparation commands.

## Quick start

```sh
./skill update                 # Resolve upstream refs and write skills.lock
./skill list                   # Browse selected names, identities, descriptions
./skill list -n wr              # Filter by writing (short or full namespace)
./skill plan                   # Preview additions, changes, and removals
./skill refresh                # Reconcile the entire selected set
```

Commit `skills.json` and `skills.lock` together. `refresh` uses locked commits;
only `update` accepts upstream changes. Review the lockfile diff before refreshing.
The included manifest installs into this checkout's `.agents/skills`, never your
global agent configuration. Run commands from the repository root, or pass
`--manifest /absolute/path/skills.json` before the command.

The default selection includes this repository's own init skill through the
`personal` source. This repository is private; configure Git authentication
before resolving it on another machine. If you use GitHub CLI, run
`gh auth setup-git` once. Git credentials are never stored in the manifest or lock.

## Interactive viewer

The interactive viewer uses Python's standard curses terminal support. Install
`nvim` to open selected skill files, then run:

```sh
./skill                         # Interactive browser in a terminal
./skill list                    # Same browser in a terminal
./skill browse --query review    # Open with an initial fuzzy query
./skill browse --namespace review
./skill list --plain             # Stable tab-separated output
./skill list | less              # Piped output stays plain
```

The viewer uses a black background, subtle gray borders, a cyan prompt, and a
yellow selection, with a monochrome fallback for terminals without color.

Navigation is the default: use Up/Down, j/k, or Ctrl-J/Ctrl-K to move. Press `/`
to enter fuzzy search across namespaces, installed names, source identities, and descriptions.
Esc clears search and returns to navigation; Esc in navigation or Ctrl-C closes
the viewer. `--query` starts directly in search mode. Use Ctrl-D/Ctrl-U to scroll
the preview and F2 to toggle it. Enter on a skill opens its installed `SKILL.md`
in `nvim -R`; quit with `:q` to return to the same position in the viewer.
The preview shows the description, pinned provenance, recorded installation
status, and installed `SKILL.md` when available (up to 64 KiB). Narrow terminals
place the preview below the list. Ordinary browsing works offline from the
lockfile and does not change the installation or hold the installation lock.
Press `r` in navigation mode to refresh and reload; this may fetch missing pinned
sources and run explicitly declared preparation commands for changed runtimes.
Tree navigation, search, and mode changes update one persistent terminal screen.
The viewer temporarily suspends its screen only while the external editor runs.

## Tree view

Two tree modes show the same selected skills:

- **Use case** (default): namespace → repository → skill.
- **Provider**: publisher → repository → namespace → skill. GitHub publishers
  are repository owners, such as `anthropics` or `mattpocock`. For other Git
  hosts and local repositories, the repository label is the provider fallback.

```sh
./skill tree --group-by use-case
./skill tree --group-by provider
./skill --group-by provider
./skill tree --group-by provider --namespace business
```

Namespace filtering works in both modes. Multiple source aliases from the same
repository share one repository branch; leaf labels retain their source aliases
so similarly named skills stay distinguishable.

The interactive browser initially shows only top-level use cases or providers;
all branches start collapsed. Press **a** to expand or collapse the whole current
tree. Press **Tab** while navigating
to switch between use case and provider modes. Each mode retains its own collapsed
branches. Enter on a group collapses or expands it; Right expands, and Left
collapses or moves to the parent. Enter on a skill opens it in `nvim`.
Press `/` to search skills by namespace, repository, source identity, or full
description. Search results are flat; Esc returns to the tree and retains collapsed
branches. Tree changes preserve the current selection without restarting the
terminal screen. The printable `tree` command still includes all skill leaves.

## Desired state

### Categories follow the task

Namespaces describe what you want to do, independent of the skill's author.
The tree keeps the repository below the namespace as provenance, so writing
skills from different publishers appear together under `writing`.

| Namespace | Shortcut | Use case |
| --- | --- | --- |
| `writing` | `wr` | Draft docs, articles, PR descriptions, marketing copy, and team communications; edit prose. |
| `review` | `rv` | Review code or interfaces and reflect on completed work. |
| `git` | `gi` | Stage related changes and create conventional Git commits with [GitHub’s git-commit skill](https://github.com/github/awesome-copilot/tree/main/skills/git-commit). |
| `design` | `de` | Design interfaces and explore visual prototypes. |
| `architecture` | `ar` | Design module boundaries, component APIs, domain models, and software systems. |
| `debugging` | `db` | Diagnose bugs and regressions. |
| `planning` | `pl` | Clarify requirements and turn ideas into specs, decisions, and tickets. |
| `implementation` | `im` | Implement specs and optimize application code. |
| `style` | `st` | Apply language-specific coding conventions and formatting guides. |
| `testing` | `te` | Develop test-first and improve test fixtures. |
| `setup` | `su` | Configure repositories, hooks, architecture tooling, and guided setup steps. |
| `learning` | `le` | Learn concepts, clarify explanations, and create exercises. |
| `research` | `rs` | Investigate questions using primary sources. |
| `coordination` | `co` | Coordinate agents, hand off work, and triage incoming issues. |
| `business` | `bu` | Validate demand and review product strategy and scope. |
| `general` | `ge` | Select a workflow or route a task; retain newly discovered skills awaiting categorization. |
| `documents` | `do` | Create, edit, and convert Word, PDF, presentation, and spreadsheet files. |
| `browser` | `br` | Drive browser sessions, inspect pages, and extract web content. |
| `security` | `se` | Audit security and apply safeguards to agent editing sessions. |
| `deployment` | `dp` | Deploy changes and monitor a release after deployment. |

Use either column with `-n` / `--namespace`, for example `./skill tree -n ge`.
Shortcuts also become installed skill prefixes. In OpenCode, mention
`@ge-personal-general-core` to load the general core skill.

All 155 selected skills are assigned once. Source names such as `matt` remain
stable provenance IDs, not browsing categories.

### Compact core workflow

Start ordinary coding and writing tasks with `ge-personal-general-core`.
Its compact defaults route to Ponytail, Google Python style, GitHub's commit
workflow, Matt's PR writing, Anthropic doc coauthoring, clear writing, and the
humanizer only when needed. Keep
`ge-personal-general-init` for discovering workflows outside that set.
This keeps the entry context small instead of loading five complete skills.

The core overrides upstream defaults: no forced 80-column wrapping; lowercase
Conventional Commit subjects without bodies; no automatic AI attribution in PR
descriptions or commit trailers. Current user instructions and mandatory project
rules take precedence. PR descriptions follow repository templates with detail
scaled to the change; PRs are optional when the user and repository allow direct
pushes to `main` or `master`. Installing the core makes it discoverable; it does not
add an automatic session hook or change another project's instructions.

### Anti-slop collection

The six skills from [anti-slop](https://github.com/miqdadbadjuber/anti-slop)
include a shared core in `general`, comment hygiene in `review`, prose editing
in `writing`, and visual, responsive-layout, and accessibility guidance in
`design`. Each supplement requires the core. When upstream instructions say
to read `antislop.md`, read
`.agents/skills/ge-antislop-antislop/SKILL.md` from this checkout; upstream
skill contents retain their original filenames and wording.

The accessibility skill includes its contrast checker and reference documents.
Run the checker with
`python3 .agents/skills/de-antislop-antislop-human/contrast-check.py` followed
by foreground and background hex colors. This installation does not register
the optional MCP server or install agent hooks. Update or remove these skills
through this manager's manifest and lockfile, rather than the upstream installer.

### Business selection

The `business` namespace contains three product-strategy skills from the
publishers' own repositories:

| Publisher | Skill | Purpose |
| --- | --- | --- |
| Anthropic | [Product brainstorming](https://github.com/anthropics/knowledge-work-plugins/tree/main/product-management/skills/product-brainstorming) | Explore opportunities, challenge assumptions, and compare product directions. |
| Garry Tan | [Office Hours](https://github.com/garrytan/gstack/tree/main/office-hours) | Diagnose customer demand, test a startup idea, and find a narrow first product. |
| Garry Tan | [CEO Review](https://github.com/garrytan/gstack/tree/main/plan-ceo-review) | Challenge a plan's premises, scope, and strategic direction. |

Content creation and internal communications are in `writing`, alongside the
other prose skills. Browse strategy skills with `./skill --namespace business`.
The Garry Tan skills now use the primary Gstack collection with its shared
runtime, replacing the earlier two portable OpenClaw variants. These are
Garry's own skills, not a separate official YC skill collection. Project
instructions still determine how an upstream workflow applies to a project.

The source declarations also discover Anthropic's other product and marketing
skills. The initial selection deliberately excludes workflows whose
`../../CONNECTORS.md` context lives outside their skill folder, since this
manager currently installs each skill folder independently. Connector accounts,
plugin commands, and MCP configuration are not installed by copying a skill.

### Complete source collections

All 19 skills from [`anthropics/skills`](https://github.com/anthropics/skills/tree/main/skills)
and all 62 primary skills from [`garrytan/gstack`](https://github.com/garrytan/gstack)
are included. Gstack's host-specific copies and browser-skill examples are not
separate copies of these primary skills. Document skills can require their own
Python or system tools when used; including a skill does not install every
optional application dependency.

All 39 skills from [`mattpocock/skills`](https://github.com/mattpocock/skills) are
included, spread across their concrete use cases above. That includes the eight
upstream `in-progress` skills; categorizing them does not imply that experimental
workflows have been reviewed for every agent.

One `skills/**/SKILL.md` source glob discovers the entire collection. Namespace
selectors classify recognizable families, such as `matt/writing-*`, and specific
workflows. The manifest's `fallbacks` send unmatched discoveries from the full
Anthropic, Gstack, and Matt collections to `general`, so a newly discovered skill
remains included even if no category selector matches it yet.
It appears under `general` until a more specific selector is added; the source
and its description remain searchable. No new source or per-skill registry entry
is required to discover it.

Bundled resources and scripts are installed. Sources without a `runtime` block
remain data-only imports. Runtime preparation runs only the commands explicitly
declared in the manifest, during refresh. Direct sibling links in root Markdown files, such as
`chief-of-staff`'s `../retro/SKILL.md`, are rewritten to selected namespaced
folders, including uniquely selected siblings in another category. Upstream
slash-command names, plugin metadata, and external dependencies still follow
upstream conventions; separate agent plugins are not installed.

### Manifest format

```json
{
  "version": 1,
  "target": ".agents/skills",
  "sources": {
    "vercel": {
      "repo": "vercel-labs/agent-skills",
      "ref": "main",
      "discover": "skills/*/SKILL.md"
    }
  },
  "namespaces": {
    "code": ["vercel/*"]
  },
  "namespace_shortcuts": {
    "code": "co"
  }
}
```

Sources accept GitHub `owner/repo`, HTTPS/SSH Git URLs, `file://` URLs, and local
Git repository paths (relative to the manifest). `ref` defaults to `HEAD`.
Discovery globs are rooted at the repository: `*` matches one path component,
`**` matches zero or more. Set `discover` to `SKILL.md` for a root-level skill.
The manager discovers names, descriptions, paths, and commits; there is no
handwritten per-skill registry.

A discovered skill has a stable source identity such as
`vercel/react-best-practices`, using its directory name. Root skills use their
frontmatter name. Namespace selectors match these identities using shell-style
wildcards. New matching upstream skills appear when you next run `update`.
Explicit selectors give smaller curated sets; a typo matching nothing fails.
Duplicate matches within a namespace are deduplicated. The same skill may be
selected in multiple namespaces. Optional `fallbacks` map a source ID to the
namespace for skills from that source which match no explicit namespace selector.
Explicit matches take precedence, so a fallback does not duplicate a categorized
skill. Remove a source's fallback if you want only its explicitly selected skills.

Optional `namespace_shortcuts` maps full namespace names to unique identifiers
that cannot also be full namespace names. Installed names are
`prefix-source-skill`, where the prefix is the configured shortcut or the full
namespace. For example, `implementation` uses `im-vercel-react-best-practices`.
Both the installed folder and frontmatter `name` use that ID. Changing a shortcut
replaces the corresponding installed IDs on refresh. Names exceeding 64
characters and ambiguous concatenations fail rather than silently collide.
Other frontmatter, resources, and scripts are preserved; repository-root
license/notice files accompany nested skills.

Direct `../skill-name/` links in root Markdown files are rewritten for selected
siblings from the same source. A sibling in the same namespace takes precedence;
otherwise a uniquely selected sibling in another namespace is used. Ambiguous
cross-namespace references need explicit adaptation. Direct links using an
unabbreviated installed ID are also rewritten when the target is unambiguous.
Ancestor paths and nested resource files remain unchanged.

**Naming limitation:** slash commands, tool metadata, and other cross-skill
references are not rewritten. Skills depending on their original invocation
name or unselected sibling skills may need adaptation. The manager installs data;
it does not guarantee that every upstream workflow is compatible with your agent.

## Shared runtimes

A source can declare a `runtime` block when several of its skills depend on
shared files or binaries outside their individual folders. Refresh materializes
the full pinned source tree under the generation's `.runtimes/<source>/`, then
runs its declared preparation commands before activating the generation.
An unchanged runtime is reused by later generations, so refreshing the viewer
does not reinstall dependencies or rebuild shared binaries.
Use `./skill refresh --rebuild-runtimes` to rebuild shared tools explicitly, for
example after a generated runtime file was deleted or modified. Ordinary refresh
recreates installed skill files but does not audit every cached runtime artifact.

```json
"runtime": {
  "prepare": [["bun", "install", "--frozen-lockfile"]],
  "env": {"EXAMPLE_CACHE": "{runtime}/.cache"},
  "paths": ["~/.claude/skills/example"],
  "git": true,
  "timeout": 900
}
```

`prepare` is a list of argument arrays, not shell command strings. Commands run
with the runtime as their working directory; `{runtime}` and `{project}` in
arguments and environment values expand to their absolute paths. `git` enables
independent pinned Git metadata for helpers that inspect their own checkout.
`paths` lists original runtime-root prefixes to rewrite in installed Markdown.
Runtime-backed skills also receive their concrete runtime and source-skill paths.
Incoming environment placeholders such as `{PATH}` can be used in `env`.
`skill_path` optionally selects generated skill folders, with `{name}` replaced
by the discovered skill directory name. Generated files overlay the pinned
original skill folder, preserving bundled references, templates, and scripts.
Missing generated folders use the original skill folder.

Run a shared tool with its configured environment from your project directory:

```sh
./skill runtime garry -- bin/gstack-skill-start --help
./skill runtime garry -- browse/dist/browse --version
```

The launcher preserves the caller's working directory. It requires a current
lockfile and matching installed runtime. Installed skills include this invocation
guidance so managed Bun and other runtime dependencies are available on every run.

The Gstack runtime installs Bun 1.4.2 inside its own directory, uses its frozen
dependency lockfile, builds shared tools, and renders Codex-native skill files.
It does not run Gstack's global setup or register agent hooks. Chromium downloads
remain lazy, and platform-specific skills still require their platform tools.
Mutable Gstack state is kept separately in `.skill-state/runtime-data/garry`,
so it survives runtime upgrades and removal of binary snapshots.

Preparation is an explicit execution option, not a sandbox: commands can access
the same machine as the manager. Declare commands that build the staged runtime
without registering global agent plugins or starting persistent services. A build
failure leaves the active installation unchanged; external side effects of a
command cannot be rolled back by switching the managed symlink.

Removing a source or its runtime declaration removes its runtime from the next
active generation. Previous generations remain on disk for existing readers,
like previous skill installations. Shared runtime revisions follow `skills.lock`;
refresh does not independently upgrade them.

Press `r` in the viewer's navigation mode to refresh the locked installation and
reload its tree and previews. The view mode and namespace filter are preserved.
In search mode, `r` remains ordinary text. A failed refresh keeps the previous
installation and viewer snapshot. This action does not run `update`.

## Refresh and removals

Change namespace selectors or sources, then run `update`, review `plan`, and run
`refresh`. Removing a selector removes that categorized installation; if its
source has a fallback, the skill moves there instead. Empty `namespaces` and
`fallbacks` install an empty set. A changed manifest requires a new lockfile.

Refresh validates pinned source inventories, prepares a complete generation,
and atomically replaces the target symlink. A preparation failure leaves the
previous active generation untouched. Refresh also repairs modified or missing
installed files, even when the metadata plan reports no changes. `plan` compares
recorded installation metadata; it does not audit every installed file.

The target must be absent or an installation owned by this manifest. Existing
ordinary directories and unrelated symlinks are refused, including empty
directories. Choose a dedicated managed target instead of overwriting a personal
skills directory. Keep other skills outside that target. Changing target paths
leaves the previous installation in place; remove that old symlink explicitly
after migrating. Operations on the same target are serialized with a file lock.

Generated files:

- `skills.lock`: exact Git commits and discovered skill inventory; commit this.
- `.skill-cache/`: cached bare Git repositories with shallow revision fetches;
  ignored by Git. New installations fetch pinned snapshots rather than full history.
- `.skill-state/`: prepared generations and ownership/operation metadata; ignored.
- `.agents/skills`: default managed symlink; ignored.
- `catalog.json` inside the active target: generated routing catalog.

Old generations remain available so readers already using them are not broken.
There is no automatic garbage collection yet. Keep `.skill-state` while its
managed symlink is in use. Update never runs preparation commands; refresh runs
only explicitly declared runtime preparation. Skill-folder symlinks and submodules
are rejected. Runtime snapshots may contain safe relative symlinks within their
source tree; escaping links and submodules are rejected.

## Init skill

`skills/general-init/SKILL.md` is this project's catalog router. It reads the
active installation's generated `catalog.json` and loads only skills relevant to
the task. It does not install skills or bypass project instructions.

The included manifest selects it through `"general": ["personal/*"]`, and its
installed name is `ge-personal-general-init`. It follows the same
desired-state rules as every other skill: remove that selector and run update
and refresh to remove it. Add new personal skills under `skills/` and publish
them; the next update discovers them without per-skill registry edits.

## Development

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q src
```

Tests use temporary local Git repositories and isolated installation targets.
They cover pinned refresh, upstream discovery, removal, namespace collisions,
metadata rewriting, resources/licenses, stale locks, tampered inventories,
repair, unmanaged targets, and failed staging.

Gas Town setup and operating instructions live in the
[towns repository](https://github.com/akkolyth/towns/tree/main/projects/skills).
