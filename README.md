# Skills

A declarative skill manager. Keep sources and namespace selectors in Git; discover
upstream skills automatically and install exactly the locked selection. No copied
upstream skill contents belong in this repository.

Requires Python 3.10+, Git, and a POSIX filesystem supporting symlinks and `flock`.
No Python packages or upstream installer scripts are required.

## Quick start

```sh
./skill update                 # Resolve upstream refs and write skills.lock
./skill list                   # Browse selected names, identities, descriptions
./skill list --namespace writing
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

Install `fzf` (for example `sudo apt install fzf` on Debian/Ubuntu), then run:

```sh
./skill                         # Interactive browser in a terminal
./skill list                    # Same browser in a terminal
./skill browse --query review    # Open with an initial fuzzy query
./skill browse --namespace review
./skill list --plain             # Stable tab-separated output
./skill list | less              # Piped output stays plain
```

Navigation is the default: use Up/Down, j/k, or Ctrl-J/Ctrl-K to move. Press `/`
to enter fuzzy search across namespaces, source identities, and descriptions.
Esc clears search and returns to navigation; Esc in navigation or Ctrl-C closes
the viewer. `--query` starts directly in search mode. Use Ctrl-D/Ctrl-U to scroll
the preview, F2 to toggle it, and Enter to print the selected skill's details.
The preview shows the description, pinned provenance, recorded installation
status, and installed `SKILL.md` when available (up to 64 KiB). Narrow terminals
place the preview below the list. Browse works offline from the lockfile and
never installs, updates, or holds the installation lock while you explore.
The browser uses its own fzf options so custom `FZF_DEFAULT_OPTS` cannot alter
selection or preview behavior. Plain listing does not require fzf.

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

The interactive browser opens as an expanded tree. Press **Tab** while navigating
to switch between use case and provider modes. Each mode retains its own collapsed
branches. Enter on a group collapses or expands it; Enter on a skill shows details.
Press `/` to search skills by namespace, repository, source identity, or full
description. Search results are flat; Esc returns to the tree and retains collapsed
branches. Navigation restarts at the top when the tree changes.

## Desired state

### Categories follow the task

Namespaces describe what you want to do, independent of the skill's author.
The tree keeps the repository below the namespace as provenance, so writing
skills from different publishers appear together under `writing`.

| Namespace | Use case |
| --- | --- |
| `writing` | Draft docs, articles, PR descriptions, marketing copy, and team communications; edit prose. |
| `review` | Review code or interfaces and reflect on completed work. |
| `git` | Stage related changes and create conventional Git commits with [GitHub’s git-commit skill](https://github.com/github/awesome-copilot/tree/main/skills/git-commit). |
| `design` | Design interfaces and explore visual prototypes. |
| `architecture` | Design module boundaries, component APIs, domain models, and software systems. |
| `debugging` | Diagnose bugs and regressions. |
| `planning` | Clarify requirements and turn ideas into specs, decisions, and tickets. |
| `implementation` | Implement specs and optimize application code. |
| `testing` | Develop test-first and improve test fixtures. |
| `setup` | Configure repositories, hooks, architecture tooling, and guided setup steps. |
| `learning` | Learn concepts, clarify explanations, and create exercises. |
| `research` | Investigate questions using primary sources. |
| `coordination` | Coordinate agents, hand off work, and triage incoming issues. |
| `business` | Validate demand and review product strategy and scope. |
| `general` | Select a workflow or route a task; retain newly discovered skills awaiting categorization. |

All 54 selected skills are assigned once. Source names such as `matt` remain
stable provenance IDs, not browsing categories.

### Business selection

The `business` namespace contains three product-strategy skills from the
publishers' own repositories:

| Publisher | Skill | Purpose |
| --- | --- | --- |
| Anthropic | [Product brainstorming](https://github.com/anthropics/knowledge-work-plugins/tree/main/product-management/skills/product-brainstorming) | Explore opportunities, challenge assumptions, and compare product directions. |
| Garry Tan | [Office Hours](https://github.com/garrytan/gstack/tree/main/openclaw/skills/gstack-openclaw-office-hours) | Diagnose customer demand, test a startup idea, and find a narrow first product. |
| Garry Tan | [CEO Review](https://github.com/garrytan/gstack/tree/main/openclaw/skills/gstack-openclaw-ceo-review) | Challenge a plan's premises, scope, and strategic direction. |

Content creation and internal communications are in `writing`, alongside the
other prose skills. Browse strategy skills with `./skill --namespace business`.
The two Garry Tan skills are
the OpenClaw variants published in his official `garrytan/gstack` repository;
they are not represented as a separate official YC skill collection. These
variants avoid the main gstack skills' required runtime binaries. Their upstream
workflow and `memory/` conventions remain unchanged, so project instructions
still determine where outputs belong; installation is not a guarantee of native
compatibility with every agent.

The source declarations also discover Anthropic's other product and marketing
skills. The initial selection deliberately excludes workflows whose
`../../CONNECTORS.md` context lives outside their skill folder, since this
manager currently installs each skill folder independently. Connector accounts,
plugin commands, and MCP configuration are not installed by copying a skill.

### Complete source collections

All 39 skills from [`mattpocock/skills`](https://github.com/mattpocock/skills) are
included, spread across their concrete use cases above. That includes the eight
upstream `in-progress` skills; categorizing them does not imply that experimental
workflows have been reviewed for every agent.

One `skills/**/SKILL.md` source glob discovers the entire collection. Namespace
selectors classify recognizable families, such as `matt/writing-*`, and specific
workflows. The manifest's `"fallbacks": {"matt": "general"}` keeps any newly
discovered Matt skill installed even if no category selector matches it yet.
It appears under `general` until a more specific selector is added; the source
and its description remain searchable. No new source or per-skill registry entry
is required to discover it.

Bundled resources and scripts are installed, but no setup script or skill runs
during import. Direct sibling links in root Markdown files, such as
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

Installed names are `namespace-source-skill`, for example
`implementation-vercel-react-best-practices`. Both the installed folder and frontmatter
`name` use that name. Names exceeding 64 characters and ambiguous concatenations
fail rather than silently collide. Other frontmatter, resources, and scripts are
preserved; repository-root license/notice files accompany nested skills.

Direct `../skill-name/` links in root Markdown files are rewritten for selected
siblings from the same source. A sibling in the same namespace takes precedence;
otherwise a uniquely selected sibling in another namespace is used. Ambiguous
cross-namespace references need explicit adaptation. Ancestor paths and nested
resource files remain unchanged.

**Naming limitation:** slash commands, tool metadata, and other cross-skill
references are not rewritten. Skills depending on their original invocation
name or unselected sibling skills may need adaptation. The manager installs data;
it does not guarantee that every upstream workflow is compatible with your agent.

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
managed symlink is in use. Neither update nor refresh executes upstream scripts;
selected symlinks and submodules are rejected rather than followed.

## Init skill

`skills/general-init/SKILL.md` is this project's catalog router. It reads the
active installation's generated `catalog.json` and loads only skills relevant to
the task. It does not install skills or bypass project instructions.

The included manifest selects it through `"general": ["personal/*"]`, and its
installed name is `general-personal-general-init`. It follows the same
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
