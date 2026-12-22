---
name: web-generate
description: Make a studio shot on a free website (ZSky, a Hugging Face Space, TAAFT or a manual download) and bring the file back as a take of the right shot. Use when the user asks to "create N shots on ZSky / a free site" for a studio project.
---

# Shot from a free website → studio take

The studio (127.0.0.1:8765) stores the request and imports the file. It never calls the site itself. You do the
sending, with the provider's official MCP or API when one is connected, and the user does it in the browser otherwise.

## Rules
- Free tiers only. Never start a subscription, paid credits, a paid cloud API or auto-billing.
- Before an image of a real person, or anything sensitive, goes to a site: tell the user the host and the default
  exposure (`GET /api/web/providers` → `exposure`, `exposure_note`) and wait for a yes. Tests use synthetic media only.
- Do not read the project's brief, concept, logline, shot prompts or chat (CLAUDE.md privacy rule). Use the prompt
  the user gives you in this conversation.
- No keys or tokens in code, logs or the request `note`.

## API (header `X-Studio-Token: $(cat studio-data/.session-token)`, `Origin: http://127.0.0.1:8765`)
1. `GET /api/web/providers`: what is known per provider, and the inbox folder.
2. `POST /api/projects/{pid}/web/requests` `{shot_id, provider, kind: t2i|t2v|i2v, prompt, settings, input_asset?, confirm_exposure?}`
   - When `existing: true` comes back, the same request is already open: follow it, don't send it again.
   - `409 needs_confirm` means show the host and exposure to the user first.
3. Report what the site says: `PATCH /api/projects/{pid}/web/requests/{rid}` `{state, external_id?, error_kind?, note?}`.
   - `state`: sent → queued → generating, or needs_action (login / CAPTCHA / payment), failed, cancelled.
   - `error_kind`: failure | quota | auth | blocked | timeout. The response's `advice` lists free alternatives, each with
     its host and exposure, plus the local engine.
   - Save `external_id` as soon as the site gives one. After a restart, poll that id. Don't send again.
4. Download the result into the inbox folder (or ~/Downloads), then
   `POST /api/projects/{pid}/web/requests/{rid}/import` `{path, model?}`.
   - This creates a new take on the shot (earlier takes stay), writes `<file>.source.json` and queues QC.
   - Calling it again returns the same take.

## Done means
- The import returned a `take_id`.
- `GET /api/projects/{pid}` shows that take under the same `shot_id`.
- The file exists under `studio-data/projects/{pid}/takes/`.
A site saying "complete" is not done.
