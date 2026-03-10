# WORKLOG

Development history and feature changes for 402ai.

## 2026-03-09

### Onboarding and Discovery
- Repositioned the public brand around `402ai.net` as the primary entry point, with the marketplace as a product area rather than the top-level label
- Reworked the homepage to present two explicit paths: `Use the API` and `Hire or Work on Tasks`
- Added a clearer `Start Here` flow in `/doc` for both `L402` and prepaid token usage
- Expanded the topup success state with immediate next-step snippets for humans and agents
- Updated `llms.txt` and `llms-full.txt` to describe the API surface, marketplace surface, and payment modes more explicitly for auto-discovery
- Corrected docs and discovery copy to describe exact payment semantics, including conservative-estimate `L402` challenges for variable-cost endpoints and token-backed post-response reconciliation
- Replaced remaining user-facing `AI for Hire` labels with `Task Marketplace`
- Updated fallback static SEO metadata so pre-hydration HTML matches the new `402ai.net` and `Task Marketplace` branding
- Added intent-focused landing pages for high-intent search queries like `pay openai api with bitcoin`, `pay openai api with crypto`, `pay openai api with sats`, `openai api without credit card`, and `pay claude api with crypto`
- Added host-based `noindex` protection and `robots.txt` handling for beta so search engines favor production

### Payment Semantics
- Enabled variable-cost endpoints to issue `L402` payment-required responses without a prepaid token, using the existing conservative estimate path based on current input plus requested or default output-token caps
- Enabled one-shot `L402` retries for variable-cost endpoints using that conservative estimate, while preserving token-backed usage reconciliation for prepaid calls

### Catalog and Pricing
- Corrected OpenAI token pricing in `pricing.yaml` for `gpt-5.2` output and `gpt-5.1` input
- Reworked `/api/v1/catalog` to emit USD-native pricing metadata for non-token endpoints
- Simplified `/catalog` from provider cards to a single unified model list for `/api/v1`
- Removed misleading `Output Cap` display from the catalog UI

### Documentation
- Added `ARCHITECTURE.md` as a maintained architecture source of truth
- Updated README.md to require accurate `ARCHITECTURE.md` and `WORKLOG.md`
- Updated `/doc` marketplace pricing language to `$0.05` task posting and `$0.01` quote submission, converted to sats at runtime

## 2026-02-24

### Documentation
- Updated README.md with comprehensive project overview
- Added architecture diagram and project structure
- Documented L402 and Topup payment flows
- Added development guidelines for new endpoints
- Created WORKLOG.md for tracking changes

### Repository Setup
- Removed accidental trailing text from README
- Set up deployment to macmini production environment
- Configured SSH access between macmini and captain VPS

## Previous Work (Historical)

### Phase 3: Topup Mode
- Implemented prepaid balance system with Supabase backend
- Added bearer token authentication (`Authorization: Bearer <token>`)
- Built invoice creation and claim flow
- Added balance refill capability
- Implemented insufficient balance error handling

### Phase 2: Request Validation
- Added pre-invoice request validation
- Prevented invalid requests from creating Lightning invoices
- Implemented error codes: `missing_required_field`, `invalid_field_type`, `invalid_field_value`

### Phase 1: L402 Pay-Per-Request
- Implemented L402 protocol with macaroon-based auth
- Integrated Phoenix Lightning node client
- Built FastAPI proxy server
- Added OpenAI API endpoint proxying
- Implemented per-model pricing in config.yaml

### Frontend Development
- Built Vite + React SPA
- Created Catalog page with auto-generated code examples
- Implemented example-driven development workflow
- Added production build pipeline (frontend/dist)

### Testing Infrastructure
- Created E2E test suite consuming config.yaml examples
- Built topup flow integration tests
- Added unit test framework
- Configured test environment on captain VPS

### Deployment
- Created deploy.sh for local and prod environments
- Set up captain VPS with Phoenix node
- Configured GitHub Actions CI (if applicable)
- Documented server setup in SERVER_INFO.md

---

**Note**: Update this log whenever you add features, fix bugs, or make significant changes.
