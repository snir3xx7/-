---
name: web-generate
description: The studio's web agent ("סוכן אתרים"). Makes studio shots and images on free websites (ZSky through its official MCP, sites the user added) and brings each file back as a take of the right shot; adds a new site after checking its terms. Use when the user asks to create shots on ZSky / a free site, to work through the web agent's queue, or to add or check a site.
---

# The web agent

The studio (127.0.0.1:8765) keeps the requests, the site list and the takes. It never calls a site itself. You do
the sending from Claude Code on the Mac.

## Fixed rules
- **Free tiers only.** Never start a subscription, paid credits, a paid API or auto-billing. If a site asks for
  payment, stop: `state: needs_action`, and give the reason in `note`.
- **Follow the site's terms.**
  - Drive a browser only on a site whose entry says `automation: allowed`, with the quote from its terms.
  - Never get around a bot check, CAPTCHA or login wall. Mark the request `needs_action` and tell the user what is
    needed.
- **ZSky:** its terms (3.1) forbid bots, scripts and headless or automated browsers. Use only the official MCP
  (`zsky` in Claude Code, free account). If the MCP is not connected, tell the user the one-time setup:
  `claude mcp add --transport http --scope user zsky https://zsky.ai/mcp`, then `/mcp` and sign in.
- **TAAFT:** blocked to bots. It stays manual: the user makes the file on the site and presses "ייבא קובץ".
- **Before a file leaves the Mac:** before an image of a real person or anything sensitive goes to a site, name the
  host and the default exposure (`exposure`, `exposure_note`) and wait for a yes. Tests use synthetic media only.
- **Privacy:** don't read the project's brief, concept, logline, shot prompts or chat (CLAUDE.md). Use the prompt
  the user gives you in this conversation, or the request's own `prompt`.
- **No secrets:** no keys or tokens in code, logs or `note`.

## API
Every call needs two headers:
- `X-Studio-Token: $(cat studio-data/.session-token)`
- `Origin: http://127.0.0.1:8765`

**Sites**
- `GET /api/web/providers`: the site list, the inbox folder and the states.
- `POST /api/web/providers`: add or change a site. Fields:
  - `name`, `url`, `kinds` (any of t2i, t2v, i2v)
  - `connection`: mcp | api | browser | manual
  - `automation`: allowed | forbidden | blocked | unknown
  - `terms_quote`, `exposure`, `exposure_note`, `free`, `checked`, `verified`
  - Browser mode is refused unless `automation` is `allowed` and `terms_quote` holds the quote.

**Work**
- `GET /api/web/queue`: open requests you can work on now, across projects. Manual sites are not listed.
- `POST /api/projects/{pid}/web/requests`: create a request. Fields:
  - `shot_id`, `provider`, `kind`, `prompt`, `settings`, and optionally `input_asset` and `confirm_exposure`
  - `existing: true` in the answer means the same request is already open: follow it, don't send it again.
  - `409 needs_confirm` means show the host and exposure to the user first.
- `PATCH /api/projects/{pid}/web/requests/{rid}`: report what the site says. Fields: `state`, and optionally
  `external_id`, `error_kind`, `note`.
  - `state`: sent, queued, generating, needs_action, failed or cancelled.
  - `error_kind`: failure | quota | auth | blocked | timeout.
- `POST /api/projects/{pid}/web/requests/{rid}/import`: bring the file in. Fields: `path`, and optionally `model`.
  - `path` must be in the inbox folder or ~/Downloads.
  - The file becomes a new take of the shot. Earlier takes stay, a `.source.json` sidecar is written, and QC is queued.
  - Calling it again returns the same take.

## Working through the queue
1. `GET /api/web/queue`.
2. For each request, in order:
   1. If it already has an `external_id`, ask the site about that id. Never send it a second time.
   2. Otherwise send it, then `PATCH` `state: sent` with the site's job id as soon as you have it.
   3. While it waits or renders, `PATCH` `queued` or `generating`.
   4. On a stop, `PATCH` `failed` with the right `error_kind`. Read `advice`: it gives free alternatives with their
      hosts, and the local engine. Don't switch sites without the user's yes when a file would go to a new host.
   5. Download the result into the inbox folder, then `import`.
3. One at a time on the free ZSky plan: it makes one video at a time.

## Adding a site the user names
1. Read the site's terms of use and pricing with a normal fetch. Don't run a browser on the site for this.
2. Look for words about bots, scripts, automation, scraping or headless browsers, and for a free plan, quotas,
   watermark, commercial use and default public visibility.
3. Look for an official MCP or API, and whether it is free.
4. Save the site with `POST /api/web/providers`, with the exact quote and today's date in `checked`.
   - If the terms forbid automation, or say nothing clear: `connection: manual`, or `mcp` / `api` when the site
     offers one.
   - If a bot check blocks it: `automation: blocked`.
   - Write "unknown" for anything you did not find, never a guess.
5. Tell the user, in Hebrew, what the site allows and how the agent will use it.

## Done means
- The import returned a `take_id`.
- `GET /api/projects/{pid}` shows that take under the same `shot_id`.
- The file exists under `studio-data/projects/{pid}/takes/` (or `stills/`).

A site saying "complete" is not done.
