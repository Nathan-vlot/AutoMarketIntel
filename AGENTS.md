# AutoMarket data-operation rules

## Local skills

When the user invokes `$add-vehicle-library-record` or asks to use the direct vehicle-add skill, read and follow `skills/add-vehicle-library-record/SKILL.md` completely before changing data.

## Direct vehicle additions

When adding or changing vehicle records directly (outside the application's import flow):

1. Query `vehicle_parc_reference`, existing `vehicles`, and `vehicle_alias` records before deciding how to split make and model. Never infer the make from the first token alone.
2. Treat the company's vehicle library as the canonical business taxonomy. Use current manufacturer or other reliable web sources to validate ambiguous names, model years, generations, and engines, or to fill gaps that the company library does not cover.
3. Normalize compact spellings such as `Ram1500` before matching. In this company's taxonomy, use `Dodge / Ram 1500` through model year 2010 and `Ram / 1500` from model year 2011 onward; split ranges that cross the boundary.
4. Before changing production data, create a database snapshot. Update the vehicle row, linked `asin_fitments`, and relevant aliases in one transaction, then query the saved records to verify the result.
