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
./skill list --namespace code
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
./skill browse --namespace code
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

`./skill tree` prints namespace → repository → skill, including the `business`
category. Use `./skill tree --namespace business` to narrow it down. Multiple
source aliases from the same repository share one repository branch; leaf labels
retain their source aliases so similarly named skills stay distinguishable.

The interactive browser opens as an expanded tree. Enter on a namespace or
repository collapses or expands that branch; Enter on a skill shows its details.
Press `/` to search skills by namespace, repository, source identity, or full
description. Search results are flat; Esc returns to the tree and retains collapsed
branches. Navigation restarts at the top when the tree changes.

## Desired state

### Business selection

The `business` namespace starts with five skills from the publishers' own
repositories:

| Publisher | Skill | Purpose |
| --- | --- | --- |
| Anthropic | [Product brainstorming](https://github.com/anthropics/knowledge-work-plugins/tree/main/product-management/skills/product-brainstorming) | Explore opportunities, challenge assumptions, and compare product directions. |
| Anthropic | [Content creation](https://github.com/anthropics/knowledge-work-plugins/tree/main/marketing/skills/content-creation) | Draft marketing content for different channels. |
| Anthropic | [Internal communications](https://github.com/anthropics/skills/tree/main/skills/internal-comms) | Write leadership updates, newsletters, FAQs, and team reports. |
| Garry Tan | [Office Hours](https://github.com/garrytan/gstack/tree/main/openclaw/skills/gstack-openclaw-office-hours) | Diagnose customer demand, test a startup idea, and find a narrow first product. |
| Garry Tan | [CEO Review](https://github.com/garrytan/gstack/tree/main/openclaw/skills/gstack-openclaw-ceo-review) | Challenge a plan's premises, scope, and strategic direction. |

Browse them with `./skill --namespace business`. The two Garry Tan skills are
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

### Matt Pocock collection

The `matt` namespace selects every skill discovered under
[`mattpocock/skills`](https://github.com/mattpocock/skills), using one
`skills/**/SKILL.md` source glob and the selector `matt/*`. The pinned collection
currently contains 39 skills: 20 engineering, 7 productivity, 4 miscellaneous,
and 8 from the upstream `in-progress` directory. The experimental skills are
included deliberately; this is the complete collection rather than a reviewed
curation. New matching skills are discovered by the next `update`.

Use `./skill --namespace matt` or `./skill tree --namespace matt` to browse it.
Bundled resources and scripts are installed, but no setup script or skill runs
during import. Direct sibling links in root Markdown files, such as
`chief-of-staff`'s `../retro/SKILL.md`, are rewritten to the selected namespaced
folders. Upstream slash-command names, plugin metadata, and external dependencies
still follow upstream conventions; separate agent plugins are not installed.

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
selected in multiple namespaces.

Installed names are `namespace-source-skill`, for example
`code-vercel-react-best-practices`. Both the installed folder and frontmatter
`name` use that name. Names exceeding 64 characters and ambiguous concatenations
fail rather than silently collide. Other frontmatter, resources, and scripts are
preserved; repository-root license/notice files accompany nested skills.

Direct `../skill-name/` links in root Markdown files are rewritten for selected
siblings from the same source and namespace. Ancestor paths and nested resource
files remain unchanged.

**Naming limitation:** slash commands, tool metadata, and other cross-skill
references are not rewritten. Skills depending on their original invocation
name or unselected sibling skills may need adaptation. The manager installs data;
it does not guarantee that every upstream workflow is compatible with your agent.

## Refresh and removals

Change namespace selectors or sources, then run `update`, review `plan`, and run
`refresh`. Removing a selector removes its managed installation. Empty
`namespaces` installs an empty set. A changed manifest requires a new lockfile.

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
