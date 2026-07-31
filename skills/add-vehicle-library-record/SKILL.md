---
name: add-vehicle-library-record
description: Verify and directly add or correct AutoMarket vehicle-library records outside the application's normal import flow. Use when the user asks Codex to新增车型、直接导入车型、修正品牌/车型归属、同步车型适配关系，或明确调用 $add-vehicle-library-record。Covers company-library matching, web verification, production backup, transactional writes, alias maintenance, and post-write validation.
---

# Directly Add Vehicle Library Records

Handle direct database additions and corrections without changing the application's import or vehicle-creation workflow.

## Resolve the target database

1. Read `.env.production` and `.env.test`; use the environment explicitly requested by the user.
2. For a request about the live/current library, default to the production `DB_PATH`. Do not write to similarly named legacy or canonical-copy databases unless configuration identifies them as active.
3. Inspect the target database schema before writing. At minimum, confirm `vehicles`, `vehicle_alias`, `vehicle_parc_reference`, and `asin_fitments` exist.

## Determine the canonical vehicle

1. Search existing `vehicles`, `vehicle_alias`, and `vehicle_parc_reference` using normalized compact variants. Ignore case, spaces, and punctuation when comparing names; for example, compare `Ram1500`, `Ram 1500`, and `RAM-1500` together.
2. Never infer the make from the first token. Treat make, model, generation, year range, chassis, and engine as separate facts.
3. Use this precedence:
   - the user's explicit business-taxonomy instruction;
   - the company's `vehicle_parc_reference`, existing curated aliases, and established library structure;
   - official manufacturer or other reliable current web sources;
   - trusted secondary sources only when primary sources are unavailable.
4. Browse the web for a new, missing, ambiguous, or disputed vehicle. Validate the exact model and year range; do not rely only on search-result snippets.
5. If company taxonomy and public naming differ, preserve the user's/company's requested taxonomy and report the distinction. Do not silently override it.
6. Apply the established Ram 1500 year rule from the company reference library:
   - model years through 2010: make `Dodge`, model `Ram 1500`;
   - model years from 2011 onward: make `Ram`, model `1500`.
   Split a range that crosses this boundary instead of forcing it under one make. When no year is supplied, treat `Ram 1500`/`Ram1500` as the current `Ram` make; reserve explicit `Dodge Ram 1500` aliases for the legacy vehicle.

## Preview and protect production data

1. Query the exact vehicle rows, linked `asin_fitments`, and aliases that will change.
2. If the match is ambiguous or the change would merge/delete records, stop and ask for confirmation. Do not guess.
3. Before any production write, create a timestamped, transactionally consistent SQLite snapshot in the configured database-backup directory. Prefer SQLite's backup API over a raw file copy while the app may be running.
4. Preserve vehicle IDs and existing relationships whenever a field correction is sufficient.

## Write atomically

Use one `BEGIN IMMEDIATE` transaction and roll back on any error.

For a new record:

1. Recheck for duplicates using normalized make, model, generation, chassis, years, and engine.
2. Insert the canonical vehicle with timestamps.
3. Add useful spelling aliases with canonical make/model and a note identifying the direct-import rule.
4. Add requested ASIN fitments only after resolving the new vehicle ID.

For a correction:

1. Update the existing `vehicles` row rather than creating a replacement.
2. Synchronize denormalized make/model and other corrected fields in every linked `asin_fitments` row.
3. Upsert affected `vehicle_alias` rows so future direct matching does not recreate the error.
4. Preserve unrelated notes, images, fitments, and timestamps except for `updated_at`.

Do not modify application code or import behavior unless the user separately asks for a system change.

## Verify before reporting completion

After committing, query and verify:

- the final vehicle rows and IDs;
- every linked ASIN fitment;
- normalized aliases;
- duplicate count for the canonical identity;
- existence and readability of the backup.

Report the canonical make/model, number of vehicle and fitment rows changed, aliases maintained, target environment, and backup path. Mention the web/company sources used when they materially affected the classification.
