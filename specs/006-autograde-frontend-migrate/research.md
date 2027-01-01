# Research: Autograde Frontend Migration

## Decision 1: Reuse existing FastAPI web panel stack
- **Decision**: Keep the current `web_panel` FastAPI app as the host for the migrated UI.
- **Rationale**: Matches the existing deployment model, avoids introducing new runtimes or build pipelines, and preserves current auth/task infrastructure.
- **Alternatives considered**: Standalone frontend app with its own build system and deployment.

## Decision 2: Migrate UI assets into `web_panel/templates` and `web_panel/static`
- **Decision**: Place autograde templates under `web_panel/templates/autograde` and static assets under `web_panel/static/autograde`.
- **Rationale**: Keeps assets co-located with the existing UI and ensures the FastAPI server can serve them without extra tooling.
- **Alternatives considered**: New top-level `frontend/` directory or embedding assets under `src/` with a separate build step.

## Decision 3: Align UI coverage with union of specs + doc interface list
- **Decision**: Use the combined feature list from specs and the documented API interface list as the completeness checklist.
- **Rationale**: Prevents missing controls and ensures the migrated UI covers all required workflows.
- **Alternatives considered**: Limiting scope to the current autograde-pro UI features only.
