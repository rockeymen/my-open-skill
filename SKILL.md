---
name: my-open-skill
description: Find MIT-licensed open-source game repositories on GitHub for a specific game type, engine, genre, or mechanic, then organize the results into a polished static HTML report. Use this skill when the user asks for GitHub project discovery such as "find MIT Godot deckbuilder repos", "look for MIT-licensed tower defense templates", or "collect open-source game frameworks and output them as an HTML reference page".
---

# My Open Skill

## Overview

Discover GitHub repositories that match a target game direction while staying restricted to MIT-licensed projects. Generate a local static HTML page with a curated card layout modeled on the warm visual style used in the user's reference file.

## Workflow

1. Identify the target precisely.

- Extract the engine, genre, camera style, core mechanic, and whether the user wants templates, frameworks, demos, or complete games.
- If the request is broad, narrow it into 2 to 5 GitHub search angles before running anything.

2. Build focused search queries.

- Read [references/search-patterns.md](references/search-patterns.md) when you need help translating a game concept into GitHub keywords.
- Prefer short query variants such as `godot deckbuilder`, `godot card game framework`, and `godot roguelike tutorial` over one long sentence.
- Keep the search MIT-only. The bundled script adds `license:mit archived:false fork:false` automatically.

3. Run the search script.

Use the bundled script:

```powershell
python scripts/find_mit_game_repos.py `
  --query "godot deckbuilder" `
  --query "godot card game framework" `
  --query "godot roguelike tutorial" `
  --title "Godot Deckbuilder MIT Projects" `
  --intro "This page collects MIT-licensed Godot repositories related to deckbuilders, card systems, and combat prototypes." `
  --output "output/godot-deckbuilder-report.html"
```

Optional flags:

- `--limit 12` to cap the final report size
- `--per-query 10` to widen or narrow discovery per search angle
- `--min-stars 20` to avoid low-signal experiments
- `--sort updated` when freshness matters more than popularity

4. Review the results before presenting them.

- Open the generated HTML or inspect the repository list from the script output.
- Sanity-check the top matches. GitHub search alone can surface repos that are MIT but not actually good fits.
- If the genre fit is weak, rerun with narrower keywords.

5. State license caveats clearly.

- Treat GitHub's repository license as a code-license signal, not a full asset audit.
- Explicitly warn that art, music, fonts, submodules, and third-party files may have separate terms.
- Do not describe a repository as safe for commercial use without that caveat.

## Output Expectations

The generated HTML should:

- Use a warm editorial style similar to the user's reference file.
- Include a hero section, featured projects, a larger grid of additional matches, and practical usage notes.
- Show the first public README screenshot, GIF, or cover image on a repository card when one is available.
- Show repository badges such as MIT, language, stars, and a few topics.
- Include clickable GitHub links.
- Include the exact search angles used for traceability.

## Scripts

- `scripts/find_mit_game_repos.py`
  Search GitHub's repository API with MIT-only filters, de-duplicate matches across multiple queries, extract the first usable README image when available, and render a static HTML report.

## References

- `references/search-patterns.md`
  Use when you need reusable GitHub query patterns, genre keywords, or a review checklist before finalizing recommendations.
