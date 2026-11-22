# SourceROI architecture

SourceROI is a local, workspace-scoped evaluation application. The CLI initializes a project from a document folder. FastAPI serves the dashboard and API. SQLite stores historical runs and document-case revisions under the workspace. The staged authenticated service uses the separate identity store for sessions, roles, audit events and fenced offline jobs.

| Layer | Existing implementation | Sprint change |
|---|---|---|
| Source ingestion | `ingest.py`, `tables.py`, isolated parser/steward, bounded workspace paths | Case generation consumes versioned literal sentence and table passages |
| Case authoring | Registered JSONL benchmark and source evidence | `document_cases.py` creates development drafts, binds evidence and maintains immutable review revisions |
| Workspace UX | Local FastAPI, dashboard, CLI, identity and SQLite history | Case-generation, review and export routes and dashboard panel |
| Evaluation | Built-in RAG, OpenAI-compatible chat, HTTP v2 and callback bridges, grading and release policies | Versioned system-specific record contracts and a bounded document-specific native comparison |
| Change review | Source snapshots, Data CI, ablation and review-only recommendations | Reused for architecture, with no changes to recommendation or release authority |

Case generation runs without inference. Source file ownership, per-source authority, version digests, and literal passage offsets remain available during review. The revision ID covers the draft or review data. Approval and export recheck source versions and the exact evidence spans. The active benchmark file remains under the workspace owner's control.

Reproducibility and validation commands are in the [document evaluation report](DOCUMENT_AWARE_EVALUATION_REPORT.md). Workspace roles, parser isolation and runtime accounting are described in [production readiness gaps](PRODUCTION_READINESS_GAPS.md).
