# Runbooks

This directory is for operational procedures, incident steps, and controlled recovery instructions.

Runbooks must include:

- Target environment.
- Read-only prechecks.
- Expected data impact.
- Rollback plan.
- TEST validation procedure.
- Explicit approval requirements for production actions.

## Existing known risks

- The orchestrator, fact loader, and reprocessing workflow are TEST-oriented.
- Integration tests can write data and are disabled by default.
- Agents should not run the full pipeline against the real source workbook.
