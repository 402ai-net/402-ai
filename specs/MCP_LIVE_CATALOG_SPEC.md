# MCP Live Catalog Spec

**Status:** Draft
**Date:** 2026-03-09
**Author:** AI
**Codebase ref:** `402AI_MCP_IMPLEMENTATION_SPEC.md`, `server.py:654-740` (`_build_catalog()`), `config.yaml`

---

## 1. Overview

The existing `402ai-mcp` package (see `402AI_MCP_IMPLEMENTATION_SPEC.md`) uses a hardcoded toolbox approach where tools are statically defined. This spec describes auto-generating MCP tools from the live `/api/v1/catalog` endpoint, handling 350+ models without overwhelming agents, and emitting `notifications/tools/list_changed` when the catalog evolves.

The 402ai gateway currently exposes 11 endpoint types across 5 providers (OpenAI direct, Anthropic, xAI, OpenRouter, ElevenLabs) with 350+ models total. The MCP server needs to present this surface as a usable toolset that adapts automatically as models are added or removed.

---

## 2. Architecture

```
┌──────────────────────────────────────────────────┐
│  402ai-mcp (TypeScript MCP Server)               │
│                                                   │
│  ┌──────────────┐   ┌──────────────────────┐     │
│  │ CatalogSync  │──►│ ToolGenerator        │     │
│  │              │   │                      │     │
│  │ Fetches      │   │ compact: 9 tools     │     │
│  │ /api/v1/     │   │ full:    12+ tools   │     │
│  │ catalog      │   │                      │     │
│  │ every 5min   │   │ Dedup + merge logic  │     │
│  └──────┬───────┘   └──────────┬───────────┘     │
│         │                      │                  │
│         │  catalog changed?    │  tools changed?  │
│         │                      ▼                  │
│         │           ┌──────────────────┐          │
│         │           │ MCP Server Core  │          │
│         └──────────►│                  │          │
│                     │ notifications/   │          │
│                     │ tools/           │          │
│                     │ list_changed     │──► Agent │
│                     └──────────────────┘          │
└──────────────────────────────────────────────────┘
         │
         ▼
┌──────────────────┐
│ 402ai.net        │
│ /api/v1/catalog  │
│ /api/v1/openai/* │
│ /api/v1/xai/*    │
│ etc.             │
└──────────────────┘
```

### Key Design Decisions

1. **Two profiles** (from existing spec §3): `compact` (9 tools, agent-friendly) and `full` (1 tool per endpoint).
2. **Catalog as source of truth**: Tool schemas derived entirely from catalog response. No hardcoded model lists.
3. **Smart model handling**: Rather than exposing 350+ models as separate tools, embed model names in tool `enum` schemas and group by endpoint type.
4. **Polling, not push**: Catalog fetched on startup + every `ALBOM_CATALOG_TTL_MS` (default 5 min). MCP spec has no server-push for catalog changes.

---

## 3. Catalog Structure (Current)

The `/api/v1/catalog` endpoint (`server.py:654-740`, `_build_catalog()`) returns:

```json
{
  "btc_usd": 100000,
  "btc_usd_updated_at": "2026-03-09T...",
  "markup_percent": 10,
  "apis": {
    "openai": {
      "name": "OpenAI",
      "endpoints": [
        {
          "path": "/v1/chat/completions",
          "method": "POST",
          "price_type": "token_usage",
          "settlement_mode": "variable",
          "description": "Chat completions (text, vision, structured output)",
          "models": {
            "gpt-4o-mini": { "max_output_tokens": 4000, "input_usd_per_mtok": 0.15, "output_usd_per_mtok": 0.60 },
            ...
          },
          "example": { ... }
        },
        ...
      ]
    },
    "xai": { ... },
    "openrouter": { ... }
  }
}
```

Each API can have multiple endpoints. Each endpoint has a `path`, `price_type`, optional `models` dict, and optional `example`.

---

## 4. Tool Generation Logic

### 4.1 Compact Profile (Default) — 9 Tools

The compact profile maps capability types to consolidated tools, regardless of how many providers expose that capability:

| Tool Name | Catalog Path(s) | Selection Logic |
|-----------|-----------------|-----------------|
| `albom_catalog_get` | `/api/v1/catalog` | Direct fetch, read-only |
| `albom_text_generate` | `*/v1/responses`, `*/v1/chat/completions` | Merge all models across providers. Prefer `responses` path when available. |
| `albom_image_generate` | `*/v1/images/generations` | Merge all image gen models |
| `albom_image_edit` | `*/v1/images/edits` | Merge all image edit models |
| `albom_audio_transcribe` | `*/v1/audio/transcriptions`, `*/v1/audio/translations` | Merge. Boolean `translate_to_english` switches path. |
| `albom_audio_speech` | `*/v1/audio/speech` | Merge TTS models across providers |
| `albom_video_generate` | `*/v1/video/generations` | Merge video gen models |
| `albom_safety_moderate` | `*/v1/moderations` | Optional (off by default in compact) |
| `albom_embedding_create` | `*/v1/embeddings` | Optional (off by default in compact) |

### 4.2 Full Profile — 1 Tool Per Provider/Endpoint

Generate tool names deterministically:

```
albom_{api_name}_{path_slug}
```

Examples:
- `albom_openai_chat_completions`
- `albom_openai_responses`
- `albom_openrouter_chat_completions`
- `albom_xai_chat_completions`
- `albom_openai_images_generations`
- `albom_openai_video_generations`

Plus `albom_catalog_get` and optionally `albom_raw_call`.

### 4.3 Model Enum Generation

For each tool, the `model` parameter uses a JSON Schema `enum` derived from catalog models:

```typescript
interface ToolModelParam {
  type: "string";
  enum: string[];        // e.g., ["gpt-4o-mini", "gpt-4o", "gpt-5", ...]
  description: string;   // Includes pricing hints for top models
  default?: string;      // Cheapest model as default
}
```

**Handling 350+ models without overwhelming agents:**

1. **Compact profile**: The `model` enum includes only the top 20 models per tool, sorted by estimated cost (cheapest first). A `model_hint` in the tool description says: "Use `albom_catalog_get` to see all available models."

2. **Full profile**: Each tool only lists models for its specific provider/endpoint — typically 5–30 models, which is manageable.

3. **Model description enrichment**: For each model in the enum, add a one-line annotation:
   ```
   "gpt-4o-mini — $0.15/Mtok input, $0.60/Mtok output (cheapest)"
   "gpt-5 — $1.25/Mtok input, $10.00/Mtok output"
   ```

### 4.4 Tool Schema Generation

For `albom_text_generate` (compact), generated from catalog:

```json
{
  "name": "albom_text_generate",
  "description": "Generate text using AI models via 402ai. Supports chat, reasoning, and structured output. Use albom_catalog_get to see all models and pricing.",
  "annotations": {
    "title": "402ai Text Generation",
    "readOnlyHint": false,
    "idempotentHint": false
  },
  "inputSchema": {
    "type": "object",
    "properties": {
      "model": {
        "type": "string",
        "enum": ["gpt-4o-mini", "gpt-5-nano", "gpt-5-mini", "...top 20..."],
        "description": "Model to use. See albom_catalog_get for full list with pricing.",
        "default": "gpt-4o-mini"
      },
      "input": {
        "oneOf": [
          { "type": "string" },
          { "type": "array", "items": { "type": "object" } }
        ],
        "description": "Text prompt or array of message objects"
      },
      "instructions": { "type": "string", "description": "System instructions" },
      "max_output_tokens": { "type": "integer", "description": "Maximum tokens in response" },
      "temperature": { "type": "number", "minimum": 0, "maximum": 2 }
    },
    "required": ["model", "input"]
  }
}
```

### 4.5 Dedup Rules (from existing spec §3.3)

When building compact tools from catalog:

1. **Text generation**: `chat/completions` and `responses` are merged. Route to `responses` path (canonical). Models are unioned.
2. **Audio transcription/translation**: Merged into single tool with boolean switch.
3. **Image gen vs edit**: Kept separate (different payloads and intent).
4. **Cross-provider merge**: If OpenAI and OpenRouter both expose `/v1/chat/completions`, merge model lists. Prefix OpenRouter models with provider path (e.g., `deepseek/deepseek-chat`) which is already their naming convention.

Dedup is deterministic: compute endpoint signature (method + content_type + sorted model-set hash). Merge when Jaccard similarity >= 0.95 within the same capability family.

---

## 5. Catalog Sync + Change Detection

### 5.1 `CatalogSync` Module (`src/catalog.ts`)

```typescript
class CatalogSync {
  private state: CatalogState | null = null;
  private lastFetchedAt: number = 0;

  async initialize(): Promise<CatalogState> {
    this.state = await this.fetch();
    return this.state;
  }

  async refresh(): Promise<{ changed: boolean; state: CatalogState }> {
    const newState = await this.fetch();
    const changed = this.hasChanged(this.state, newState);
    this.state = newState;
    return { changed, state: newState };
  }

  private hasChanged(old: CatalogState | null, next: CatalogState): boolean {
    if (!old) return true;
    // Compare: number of endpoints, model sets per endpoint, pricing changes
    return old.fingerprint !== next.fingerprint;
  }

  private async fetch(): Promise<CatalogState> {
    const resp = await httpClient.get(`${baseUrl}/api/v1/catalog`);
    return normalizeCatalog(resp.data);
  }
}
```

### 5.2 Fingerprinting

Generate a catalog fingerprint for change detection:

```typescript
function catalogFingerprint(catalog: CatalogState): string {
  // Hash: sorted list of (api_name, endpoint_path, sorted_model_names)
  const parts: string[] = [];
  for (const [apiName, api] of Object.entries(catalog.apis)) {
    for (const ep of api.endpoints) {
      const models = Object.keys(ep.models || {}).sort().join(",");
      parts.push(`${apiName}:${ep.path}:${models}`);
    }
  }
  return sha256(parts.sort().join("|"));
}
```

Only structural changes (new/removed endpoints or models) trigger `list_changed`. Pricing changes (different `usd_per_mtok`) do NOT trigger tool changes — they only affect runtime behavior.

### 5.3 Polling Loop

```typescript
setInterval(async () => {
  try {
    const { changed, state } = await catalogSync.refresh();
    if (changed) {
      toolRegistry.rebuild(state);
      server.notification({ method: "notifications/tools/list_changed" });
      logger.info("catalog_changed", { tools: toolRegistry.count() });
    }
  } catch (err) {
    logger.warn("catalog_refresh_failed", { error: err.message });
    // Keep serving with stale catalog
  }
}, ALBOM_CATALOG_TTL_MS);
```

### 5.4 `notifications/tools/list_changed`

Per MCP spec (2025-11-25), the server declares `tools.listChanged` capability during initialization:

```typescript
const server = new McpServer({
  name: "402ai-mcp",
  version: "2.0.0",
  capabilities: {
    tools: { listChanged: true }
  }
});
```

When catalog changes are detected, emit the notification. The agent host will then call `tools/list` to get the updated tool set.

---

## 6. Handling 350+ Models

### Problem

The current catalog has ~350 models across all providers. Naive approach (one tool per model, or a single `model` enum with 350 entries) overwhelms agent context windows and tool-selection logic.

### Solution: Tiered Model Presentation

#### Tier 1: Tool-level enum (top N models)

Each compact tool's `model` enum contains only the most relevant models (max 20):

```typescript
function selectTopModels(models: ModelEntry[], maxCount: number = 20): string[] {
  // Sort by: (1) provider diversity, (2) cost tier coverage, (3) popularity heuristic
  const tiers = [
    models.filter(m => m.costPerMtok < 0.5),    // Budget
    models.filter(m => m.costPerMtok < 5.0),     // Standard
    models.filter(m => m.costPerMtok >= 5.0),    // Premium
  ];

  const selected: string[] = [];
  for (const tier of tiers) {
    // Pick top models per tier, ensuring provider diversity
    const perProvider = groupBy(tier, m => m.provider);
    for (const [, providerModels] of perProvider) {
      selected.push(...providerModels.slice(0, 3).map(m => m.name));
    }
  }
  return selected.slice(0, maxCount);
}
```

#### Tier 2: `albom_catalog_get` tool

The catalog tool returns the full model list with pricing. Agents that need a specific model can call this first, then pass the model name to the appropriate tool.

The tool accepts any valid model name — the enum is a hint, not a hard constraint. Unknown models are passed through and the gateway validates them.

#### Tier 3: Tool description hints

Each tool description includes:
```
Available models: gpt-4o-mini (cheapest), gpt-5, gpt-5-mini, claude-3-haiku, deepseek-chat, ...
For full list with pricing, call albom_catalog_get.
```

### Full Profile — No Problem

In full profile, tools are per-provider-per-endpoint. Each tool has at most 30 models (OpenRouter's `/v1/chat/completions` is the largest). This is manageable without special handling.

---

## 7. Integration with Existing 402-ai-mcp Package

### 7.1 Current Package Structure (from `402AI_MCP_IMPLEMENTATION_SPEC.md` §6)

```
src/
  config.ts       — env parsing
  catalog.ts      — fetch + validate
  dedup.ts        — profile builder
  httpClient.ts   — outbound calls
  tools/*.ts      — tool implementations
  server.ts       — MCP bootstrap
  types.ts        — types
```

### 7.2 Changes Required

| File | Change |
|------|--------|
| `src/catalog.ts` | Add `CatalogSync` class with polling + fingerprinting. Currently one-shot fetch. |
| `src/dedup.ts` | Add cross-provider model merging for compact profile. Currently only handles single-API dedup. |
| `src/tools/index.ts` | New `ToolGenerator` class that builds tool definitions from `CatalogState`. Replace static tool definitions. |
| `src/tools/textGenerate.ts` | Make model enum dynamic. Currently hardcoded model list. |
| `src/tools/imageGenerate.ts` | Same — dynamic model enum. |
| `src/tools/*.ts` | All tools: derive schema from catalog, not static definitions. |
| `src/server.ts` | Add polling interval setup. Declare `tools.listChanged` capability. Wire `CatalogSync` → `ToolGenerator` → notification emission. |
| `src/config.ts` | Already has `ALBOM_CATALOG_TTL_MS`. No changes needed. |
| `src/types.ts` | Add `ToolGenerator` types, `CatalogFingerprint`. |

### 7.3 New Files

| File | Purpose |
|------|---------|
| `src/toolGenerator.ts` | Core logic: catalog → tool definitions. ~300 lines. |
| `src/modelSelector.ts` | Tiered model selection for compact profile. ~100 lines. |

### 7.4 Backward Compatibility

- Environment variables unchanged (same `ALBOM_*` vars from existing spec §4.1)
- Tool names unchanged (same `albom_*` prefix)
- Tool I/O contract unchanged (same `{ ok, status, data }` shape from existing spec §4.3)
- `compact` remains default profile

The only behavioral change: tools are now dynamically generated and may change over time. Agents that cache tool schemas need to handle `list_changed` notifications.

---

## 8. API Changes (402ai Server Side)

### 8.1 Catalog Endpoint Enhancement

No changes required to `_build_catalog()` (`server.py:654-740`). The existing catalog response contains all information needed for tool generation.

### 8.2 Optional: Catalog Versioning Header

Add a `ETag` header to `/api/v1/catalog` based on the catalog fingerprint:

```python
@app.get("/api/v1/catalog")
async def catalog(request: Request) -> Response:
    # ... existing logic ...
    fingerprint = _catalog_fingerprint(catalog_data)
    response = JSONResponse(catalog_data)
    response.headers["ETag"] = f'"{fingerprint}"'
    return response
```

The MCP server can then use `If-None-Match` to skip parsing unchanged catalogs:

```typescript
const resp = await httpClient.get("/api/v1/catalog", {
  headers: this.lastEtag ? { "If-None-Match": this.lastEtag } : {}
});
if (resp.status === 304) return { changed: false };
```

This is optional but reduces bandwidth for the 5-minute polling cycle.

---

## 9. Database Changes

None. This feature is entirely in the MCP server package (TypeScript) and optionally adds an `ETag` header to the Python server's catalog endpoint.

---

## 10. Implementation Steps

### Step 1: `src/toolGenerator.ts` — Core Tool Generation (~300 lines)

```typescript
class ToolGenerator {
  generate(catalog: CatalogState, profile: ToolProfile): ToolDefinition[] {
    if (profile === "compact") return this.generateCompact(catalog);
    return this.generateFull(catalog);
  }

  private generateCompact(catalog: CatalogState): ToolDefinition[] {
    // 1. Group endpoints by capability type
    // 2. Merge models across providers
    // 3. Apply dedup rules
    // 4. Select top N models for enum
    // 5. Build tool schemas
  }

  private generateFull(catalog: CatalogState): ToolDefinition[] {
    // 1. One tool per (api_name, endpoint_path)
    // 2. Include all models in enum
    // 3. Build tool schemas
  }
}
```

### Step 2: `src/modelSelector.ts` — Smart Model Selection (~100 lines)

Implements tiered selection logic from Section 6.

### Step 3: Update `src/catalog.ts` — Add Polling + Fingerprinting (~150 lines)

Add `CatalogSync` class, fingerprint computation, and `hasChanged` detection.

### Step 4: Update `src/server.ts` — Wire Polling + Notifications (~50 lines)

- Initialize `CatalogSync` on startup
- Set up polling interval
- On change: rebuild tools, emit `notifications/tools/list_changed`
- Declare `tools.listChanged` capability

### Step 5: Update All Tool Files — Dynamic Schemas (~200 lines total)

Each tool file (`textGenerate.ts`, `imageGenerate.ts`, etc.) switches from static schema to accepting a `ToolDefinition` generated by `ToolGenerator`.

### Step 6: (Optional) Add ETag to Server Catalog Endpoint (~20 lines)

Add `_catalog_fingerprint()` and `ETag` header to `server.py` catalog handler.

### Step 7: Tests

---

## 11. Test Plan

### 11.1 Unit Tests — Tool Generation (`tests/toolGenerator.test.ts`)

| Test | Description |
|------|-------------|
| `compact_generates_9_tools` | Compact profile produces exactly 9 tools (with optional moderation/embeddings off) |
| `compact_merges_chat_and_responses` | Models from both paths appear in `albom_text_generate` |
| `compact_dedupes_cross_provider_models` | Same model from OpenAI and OpenRouter not duplicated |
| `compact_limits_model_enum_to_20` | Model enum has ≤20 entries |
| `compact_model_enum_covers_cost_tiers` | Enum includes budget, standard, and premium models |
| `compact_audio_merges_transcribe_translate` | Single tool handles both paths |
| `full_generates_one_tool_per_endpoint` | Full profile has one tool per (api, endpoint) |
| `full_includes_all_models` | Full tool enum has all models for that endpoint |
| `tool_name_deterministic` | Same catalog always produces same tool names |
| `empty_catalog_produces_catalog_tool_only` | Graceful handling of empty APIs |

### 11.2 Unit Tests — Catalog Sync (`tests/catalogSync.test.ts`)

| Test | Description |
|------|-------------|
| `fingerprint_stable_for_same_catalog` | Same data → same hash |
| `fingerprint_changes_on_new_model` | Adding a model changes hash |
| `fingerprint_changes_on_removed_endpoint` | Removing endpoint changes hash |
| `fingerprint_stable_on_price_change` | Different pricing → same hash (no tool change) |
| `refresh_detects_change` | `hasChanged` returns true when fingerprint differs |
| `refresh_returns_false_when_unchanged` | `hasChanged` returns false for same catalog |

### 11.3 Unit Tests — Model Selector (`tests/modelSelector.test.ts`)

| Test | Description |
|------|-------------|
| `selects_across_cost_tiers` | Budget, standard, and premium models all represented |
| `ensures_provider_diversity` | Models from multiple providers included |
| `respects_max_count` | Never returns more than N models |
| `cheapest_model_is_default` | Default model is the lowest cost option |

### 11.4 Integration Tests — MCP Server (`tests/server.test.ts`)

| Test | Description |
|------|-------------|
| `startup_fetches_catalog` | Server calls `/api/v1/catalog` on init |
| `tools_list_returns_generated_tools` | `tools/list` response matches expected tool set |
| `catalog_change_triggers_notification` | Simulated catalog change → `notifications/tools/list_changed` emitted |
| `stale_catalog_keeps_serving` | Failed refresh → old tools still work |
| `tool_call_routes_to_correct_endpoint` | `albom_text_generate` calls correct upstream path |
| `unknown_model_passed_through` | Model not in enum but valid → gateway decides |

### 11.5 Live Smoke Tests (requires token)

| Test | Description |
|------|-------------|
| `catalog_get_returns_data` | `albom_catalog_get` returns real catalog |
| `text_generate_cheapest_model` | `albom_text_generate` with `gpt-4o-mini` succeeds |
| `tool_list_has_expected_count` | Compact profile returns ~9 tools |

---

## 12. Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| Catalog endpoint goes down | MCP server can't refresh tools | Serve from cached catalog. Log warning. First fetch on startup is blocking (fail fast). |
| Too many models in enum overwhelms agent | Agent picks wrong model or ignores tool | Tiered selection limits to 20. Description includes pricing hints. |
| Catalog response format changes | Tool generation breaks | Strict schema validation on catalog fetch. Reject malformed responses, keep serving stale. |
| Polling interval too aggressive | Unnecessary load on 402ai server | Default 5 min. ETag support avoids full re-parse. |
| `list_changed` not supported by agent host | Agent uses stale tools | Graceful: tools still work, just might not include new models. Agent can restart. |
| Cross-provider model name collisions | Wrong model selected | OpenRouter models already namespaced (`deepseek/deepseek-chat`). OpenAI models have unique names. No real collision risk. |

---

## 13. Estimated Effort

| Component | Estimate |
|-----------|----------|
| `src/toolGenerator.ts` — core generation | 2 days |
| `src/modelSelector.ts` — smart selection | 0.5 day |
| `src/catalog.ts` — polling + fingerprinting | 1 day |
| `src/server.ts` — wiring + notifications | 0.5 day |
| Update existing tool files | 1 day |
| Server-side ETag (optional) | 0.5 day |
| Unit tests | 2 days |
| Integration tests | 1 day |
| **Total** | **~8.5 days** |
