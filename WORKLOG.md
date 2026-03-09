# WORKLOG

Development history and feature changes for 402ai.

## 2026-03-09

### Payment and Settlement
- Changed API settlement flow so every paid endpoint accepts either prepaid token balance or `L402`
- Added dynamic payment preference: funded token first, otherwise `L402`
- Bound `L402` API invoices to accounts so usage-based requests can reconcile after the response returns
- Added post-settlement extra-charge handling with account debt instead of assuming estimates are always high

### Pricing Correctness
- Fixed flat-priced endpoint model validation so invalid models fail before payment or invoice issuance
- Normalized usage accounting for both chat-style and responses-style usage payloads
- Marked audio transcription as variable-settlement to reflect heuristic duration pricing
- Enriched `/api/v1/catalog` to expose real pricing strategy metadata instead of flattening non-flat endpoints into generic usage pricing

### Ledger
- Added account debt tracking fields to the topup ledger
- Updated account credits to pay down debt before restoring available balance
- Reused the same account ledger for token-funded and `L402`-funded post-settlement adjustments

### Frontend and Docs
- Updated docs and catalog copy to reflect that all endpoints accept token or `L402`
- Updated catalog rendering to show endpoint-specific pricing bases beyond token input/output pricing
- Added `ARCHITECTURE.md` and documented the new settlement model
- Fixed `/openapi.json` to serve the custom generated contract instead of FastAPI's default schema
- Added live-wallet beta validation for topup, `L402`, and catalog-driven end-to-end payment flows
- Added checked-in audio/image e2e fixtures and aligned catalog multipart examples to them
- Removed OpenAI image variations from the advertised beta surface because the upstream request currently returns unauthorized with a valid key
- Removed OpenAI and xAI video generation endpoints from the advertised beta surface because both upstream routes currently return not found
- Refreshed Fireworks and Together catalog examples to use model IDs that are actually live upstream
- Corrected the xAI image-generation example payload to remove an unsupported `size` argument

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
