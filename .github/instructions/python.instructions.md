---
applyTo: "**/*.py"
---

# Python instructions

- Read the target module and its direct tests before editing.
- Preserve existing public function signatures and return dictionary shapes.
- Prefer existing SQLAlchemy and logging patterns.
- Use `engine.begin()` for write transactions that must commit or roll back together.
- Validate UUID strings and environment values before database writes.
- Keep raw source values unchanged; do not add business cleaning during ingestion.
- Keep batch logic and file-level transaction behavior intact.
- Do not remove TEST-only guards in orchestrator, fact, or reprocessing modules.
- Do not hardcode production IDs or credentials.
- Add only focused tests that cover the behavior being changed.
