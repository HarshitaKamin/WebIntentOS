"""
services/__init__.py — Business logic and future IntentFlow engine layer.

Keeping business logic in `services/` decouples HTTP routing (`routes/`) from
core domain operations so future modules can be added cleanly:
- `auth_service.py`: Authentication, user lookup, and initial admin seeding
- (Planned) `intent_engine.py`: Natural-language intent & parameter extraction
- (Planned) `permission_service.py`: Role-based permission checks for intents
- (Planned) `workflow_planner.py`: Translates intents into structured workflow steps
- (Planned) `workflow_executor.py`: Executes, verifies, and audits workflow actions
"""
