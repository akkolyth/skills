# Skills

My collection of agent skills, with a small Python tool to manage them. I keep source repositories and selection rules in `skills.json`, pin their revisions in `skills.lock`, and install the selected skills into a local directory. Upstream skill contents stay in their own repositories.

Skills are grouped by the work they help with—writing, debugging, design, review, and other tasks—so related workflows appear together regardless of who published them. The collection also includes my [core workflow](skills/general-core/SKILL.md) and [catalog router](skills/general-init/SKILL.md).

## Get started

You need Python 3.10+, Git, and a POSIX filesystem with symlinks and `flock`. The manager uses the Python standard library. The terminal browser also needs Python's curses support; opening a skill from the browser requires Neovim.

```sh
git clone https://github.com/akkolyth/skills.git
cd skills
./skill list --plain          # Inspect the locked selection
./skill plan                  # Preview installation changes
./skill refresh               # Install the locked selection
```

The included manifest installs into this checkout's `.agents/skills`. It leaves global agent configuration alone. Configure Git authentication for any private sources before refreshing; if you use GitHub CLI, `gh auth setup-git` configures its credential helper.

Review the manifest before installing. Its Gstack source declares runtime preparation commands that install a private Bun runtime and build shared tools. Those commands run during `refresh` with your user permissions. Other skills may need additional tools when you use them.

Run commands from this repository's root. To use a manifest elsewhere, pass `--manifest /absolute/path/skills.json`.

## Everyday use

`update` accepts changes from upstream. `refresh` installs the revisions already in the lockfile. Keeping those steps separate lets you review an update before using it.

```sh
./skill update                # Resolve source refs and write skills.lock
git diff -- skills.lock      # Review new revisions and discovered skills
./skill plan                  # Inspect additions, changes, and removals
./skill refresh               # Apply the reviewed selection
```

Commit `skills.json` and `skills.lock` together when changing the selection. After editing the manifest, run `update` to produce a matching lockfile.

### Browse the collection

```sh
./skill                         # Open the terminal browser
./skill browse --query review    # Start with a fuzzy search
./skill list --namespace writing
./skill list --plain             # Print tab-separated output
./skill tree --group-by use-case
./skill tree --group-by provider
```

In a terminal, `./skill list` opens the browser too. Piped output stays plain. Browsing reads the lockfile and works offline; installed files provide the preview when available.

| Key | Action |
| --- | --- |
| Up/Down, `j`/`k`, Ctrl-J/Ctrl-K | Move through the tree |
| Enter | Expand a group or open a skill in `nvim -R` |
| Right / Left | Expand / collapse a group, or move to its parent |
| `a` | Expand or collapse the whole tree |
| Tab | Switch between use-case and provider grouping |
| `/` | Search names, namespaces, repositories, and descriptions |
| Esc | Clear search, then return to navigation; exit from navigation |
| Ctrl-D / Ctrl-U | Scroll the preview |
| F2 | Show or hide the preview |
| `r` | Refresh the locked installation and reload the browser |
| Ctrl-C | Exit |

Each tree mode remembers its collapsed branches. Search results are flat; leaving search restores the tree. Quit Neovim with `:q` to return to the browser. In search mode, `r` is ordinary text.

## The collection

The manifest draws from Anthropic, Vercel, Gstack, Matt Pocock, GitHub, Google style guides, anti-slop, and other sources. See [skills.json](skills.json) for the selection rules and use the browser for the current inventory.

The default grouping follows tasks such as `writing`, `review`, `implementation`, `planning`, `design`, `testing`, `documents`, and `coordination`. Provider grouping shows the same skills by publisher and repository. Source aliases remain part of each skill's identity.

### My core workflow

`general-personal-general-core` is the entry point for ordinary coding and writing tasks. It keeps the common defaults short and loads specialist guidance when needed: minimal changes, Python style, commit and PR writing, documentation, clear prose, and humanizer editing. `general-personal-general-init` helps find workflows outside that set.

The core records my preferences: preserve readable formatting without forced 80-column wrapping, use lowercase Conventional Commit subjects without bodies, and omit automatic AI attribution. User instructions and mandatory project rules take precedence. Installing the core makes it available to an agent; it does not add a session hook or change another project's instructions.

### Upstream workflows

Selected skills include their bundled references, scripts, and repository-root license and notice files. Experimental workflows retain their upstream status. A copied skill does not configure connector accounts, register an MCP server, install an agent plugin, or supply every external tool it might call.

For the anti-slop collection, references to `antislop.md` mean the installed `general-antislop-antislop/SKILL.md`. Its supplements use that shared core. Manage these skills through this manifest and lockfile rather than a separate upstream installer.

Some discovered workflows are deliberately unselected because they need context outside their skill folders, such as a parent `CONNECTORS.md`. Review an upstream workflow's assumptions before adding it.

## Configure your selection

A minimal manifest looks like this:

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
    "implementation": ["vercel/*"]
  }
}
```

Sources accept GitHub `owner/repo` names, HTTPS or SSH Git URLs, `file://` URLs, and local Git paths relative to the manifest. `ref` defaults to `HEAD`.

Discovery globs start at the repository root: `*` matches one path component and `**` matches zero or more. Use `SKILL.md` for a root-level skill. The manager discovers names, descriptions, paths, and commits from these files, so each skill needs no separate registry entry.

A source identity such as `vercel/react-best-practices` uses the source alias and skill directory name. Root-level skills use their frontmatter name. Namespace selectors match these identities with shell-style wildcards. A selector that matches nothing fails; duplicate matches within one namespace are deduplicated. You can select the same skill in several namespaces.

Optional `fallbacks` map source aliases to a namespace for discoveries that match no explicit selector. The included manifest uses `general` as a fallback for the complete Anthropic, Gstack, and Matt collections. Newly discovered skills therefore remain available after `update` while awaiting a more specific category.

Installed names combine namespace, source, and skill: `implementation-vercel-react-best-practices`. The folder and frontmatter `name` both use that name. Ambiguous names and names longer than 64 characters fail rather than collide.

Direct sibling links such as `../other-skill/` in root Markdown files are rewritten to selected installed names. A sibling in the same namespace takes precedence; otherwise a uniquely selected sibling in another namespace is used. Ancestor paths and nested resources remain unchanged. Slash commands, tool metadata, and other references keep their upstream names and may need adaptation.

### Personal skills

Add personal skills under [`skills/`](skills/). The `personal` source discovers them from this repository's published revision. Commit and publish a new skill, then run `update` and `refresh` to include it in the installation.

The included manifest selects these skills with `"general": ["personal/*"]`. Their installed names include `general-personal-general-core` and `general-personal-general-init`. The init skill reads the generated `catalog.json` and loads relevant guidance; it does not install skills or override project instructions.

## Shared runtimes

Some skill collections depend on files or binaries outside an individual skill folder. A source can declare a `runtime` block to prepare those dependencies:

```json
"runtime": {
  "prepare": [["bun", "install", "--frozen-lockfile"]],
  "env": {"EXAMPLE_CACHE": "{runtime}/.cache"},
  "paths": ["~/.claude/skills/example"],
  "git": true,
  "timeout": 900
}
```

During `refresh`, the manager stages the pinned source tree under `.runtimes/<source>/` in the new generation and runs the declared commands there. `prepare` contains argument arrays, not shell strings. `{runtime}` and `{project}` expand to absolute paths; `env` can also reference incoming environment values such as `{PATH}`.

`paths` identifies runtime-root prefixes to rewrite in installed Markdown. `git` supplies independent pinned Git metadata. Optional `skill_path` selects generated skill folders using `{name}`; generated files overlay the original folder, retaining its bundled resources. If a generated folder is missing, the original is used.

Unchanged runtimes are reused. To rebuild them explicitly:

```sh
./skill refresh --rebuild-runtimes
```

Run a shared tool with its configured environment from your project directory:

```sh
/path/to/skills/skill --manifest /path/to/skills/skills.json runtime garry -- bin/gstack-skill-start --help
```

The launcher preserves your working directory and requires an installed runtime matching the current lockfile. When already in this repository, the shorter form is `./skill runtime garry -- bin/gstack-skill-start --help`.

The included Gstack runtime builds shared tools and renders Codex-native skill files. It keeps mutable state in `.skill-state/runtime-data/garry` across runtime upgrades. Chromium downloads are lazy; platform-specific workflows still need their platform tools. Preparation does not run Gstack's global setup or register agent hooks.

Runtime preparation has the same machine access as the manager. A failed build leaves the active installation unchanged, but switching a symlink cannot undo external side effects from a preparation command.

## Installation and removal

`refresh` validates the pinned inventory, prepares a complete generation, then atomically switches the target symlink. It also repairs missing or modified installed skill files, even when `plan` reports no metadata changes. Ordinary refresh does not audit every cached runtime artifact.

The target must be absent or already owned by this manifest. Ordinary directories and unrelated symlinks are refused, including empty directories. Use a dedicated managed target and keep other skills outside it. Operations on the same target use a file lock.

To remove a skill, edit its selectors, run `update`, review `plan`, then run `refresh`. A source fallback may keep it installed under another namespace. Empty `namespaces` and `fallbacks` install an empty set. Removing a runtime declaration removes that runtime from the next active generation.

Changing the target leaves the old installation in place. Remove its symlink explicitly after migrating. Previous generations remain available to existing readers; there is no automatic garbage collection. Keep `.skill-state` while a managed symlink points into it.

| Path | Contents |
| --- | --- |
| `skills.json` | Source repositories and selection rules; commit this |
| `skills.lock` | Exact revisions and discovered inventory; commit this |
| `.skill-cache/` | Cached bare repositories and shallow source snapshots; ignored |
| `.skill-state/` | Prepared generations, runtime state, and ownership metadata; ignored |
| `.agents/skills` | Default managed symlink; ignored |
| `catalog.json` inside the target | Generated routing catalog |

Skill-folder symlinks and submodules are rejected. Runtime snapshots may include safe relative symlinks within their source tree; escaping links are rejected.

## Development

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q src
```

Tests use temporary local Git repositories and isolated targets. They cover discovery, pinned installation, removals, naming, metadata and resource handling, runtimes, and recovery from failed staging.

Gas Town setup and operating instructions live in the [towns repository](https://github.com/akkolyth/towns/tree/main/projects/skills).
