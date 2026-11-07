---
name: general-init
description: Inspect a project's instructions and the installed skill catalog to choose relevant skills when the user asks to initialize a skill-assisted workflow or find which installed skills fit a task.
---

# Initialize a skill-assisted workflow

Read the project's applicable instructions before choosing a workflow. Identify
the requested outcome and, when relevant, the project's language, framework,
existing conventions, and validation commands.

Read `../catalog.json` relative to this installed skill directory. The manager
generates this catalog from the active manifest and lockfile. Use each entry's
`installed_name`, `namespace`, and `description` to find the smallest relevant
set. Read the chosen siblings' `SKILL.md` files before applying their guidance;
load supporting references only as needed.

For writing, distinguish drafting a document from editing prose. For code,
distinguish implementation, review, and framework-specific optimization. For
interfaces, distinguish visual creation from usability and accessibility review.
Use the catalog's actual entries rather than assuming these capabilities are
installed. If no installed skill fits, continue using the project instructions
and explain the missing capability only when it matters.

Briefly state which skills apply and continue the requested work. Preserve the
project's existing issue tracking, coordination, and authorization requirements.
This skill does not install skills or change the manifest. If the catalog is
missing, use the agent's available skill descriptions and report that the managed
catalog was unavailable.
