# Capability: Cost Tracking (Phase 2)

## What It Does
Records the token usage and estimated price of every LLM call, shows the cost of each
generation and each refinement, and shows a running total across all usage.

## Inputs
| Input | Type | Source | Required |
|---|---|---|---|
| per-call usage (prompt tokens, completion tokens, model, purpose, generation/refinement id, variation id) | numbers + ids | every LLM response | yes |
| price table (USD per 1M input / output tokens per model) | configuration | env, with defaults | yes |

## Outputs
| Output | Type | Destination |
|---|---|---|
| per-generation usage totals `{cost_usd, prompt_tokens, completion_tokens, calls}` | structured data | `generation.completed` event, Studio cost line |
| per-variation usage totals | structured data | `variation.ready` event |
| per-refinement usage totals | structured data | `refinement.completed` event |
| running total `{total_usd, prompt_tokens, completion_tokens, calls}` | structured data | header pill (summary endpoint) |

## External Calls
| System | Operation | On Failure |
|---|---|---|
| Database | insert one usage row per LLM call; sum queries | logged as a warning. The generation continues and cost shows "—" for that run. |

## Business Rules
- Every successful LLM call (one that returned a response with usage) is recorded,
  whether or not the result is ever saved. Failed calls are only logged, because they
  return no usage to record.
- Cost = prompt_tokens × input price / 1e6 + completion_tokens × output price / 1e6, using the
  model's entry in the price table. A model missing from the table costs 0 and is marked
  `unpriced = true`.
> **Assumed:** default list prices are `claude-sonnet-5-5` $3.00 input / $15.00 output and `claude-haiku-5-5` $1.00 input / $5.00 output per 1M tokens. These are placeholders, overridable via `ANIMSTUDIO_PRICING`.
- Only numbers and identifiers are stored. Prompt text and generated documents are not.
- Costs are shown in USD with 4 decimals.
- The running total covers all recorded calls since the database was created.

## Success Criteria
- [ ] After one generation, the usage summary `calls` increased by at least 3 (1 plan + 2
      code) and `total_usd` increased by a positive amount.
- [ ] `generation.completed.usage.cost_usd` equals the sum of that generation's usage rows
      within 1e-9, and is > 0.
- [ ] Unit: 1,000,000 prompt tokens + 1,000,000 completion tokens on `claude-sonnet-5-5`
      with default prices cost exactly 18.0. An unknown model costs 0 with `unpriced`.
- [ ] A dirty `ANIMSTUDIO_PRICING` value with a trailing inline `# comment` still parses.
