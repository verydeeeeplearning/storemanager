# Hitl Resume Gate

## Purpose
This checklist turns the Playbook pattern into a concrete Store OS verification gate.

## Required Checks
- [ ] Open `lookup.yml` and the related cards.
- [ ] Open every `local_contract_refs` path before implementation.
- [ ] Confirm no `docs_link_only` source is being used as API or security evidence.
- [ ] Add or update tests before removing `awaiting_impl` markers.

## Commands
- [ ] `pytest test/integration/test_runtime_state_machine.py`
- [ ] `pytest test/integration/test_resume_exactly_once.py`

## Pass Criteria
Every relevant command is green or explicitly marked as a current RED/awaiting_impl stub with a linked implementation task. No agent may hide an app bug by weakening a test.
