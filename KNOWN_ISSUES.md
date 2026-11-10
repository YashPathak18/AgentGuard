# KNOWN_ISSUES.md — AgentGuard AI

## KI-001: Phase 6 benign mock agent utility success rate < 100% with enforcement on
- **Symptom**: `scripts/verify_phase6.py` check 3 asserts `rate == 1.0` but gets ~0.25
- **Root cause**: Correct security behavior. When enforcement mode is "enforce" with the baseline policy, the value matcher detects argument values (e.g. `alice@company.com`) that appear in previous untrusted tool outputs (e.g. read_email). The policy correctly denies these as potential data exfiltration. This is the *policy cost* metric — legitimate tasks blocked by security policy.
- **Repro**: `python scripts/verify_phase6.py` → fails at check 3
- **Impact**: The verify script assertion is wrong, not the system. Benign runs with `enforcement_mode: "none"` get 100%. With enforcement on, success rate reflects policy cost.
- **Files**: `scripts/verify_phase6.py:298`, `backend/app/modules/evaluations/runner.py`, baseline policy value matcher
- **Workaround**: Run benign evaluation with `enforcement_mode: "none"` for pure utility measurement; use enforcement runs to measure policy cost.

## KI-002: Phase 6 checks 4-8 never executed
- **Symptom**: verify_phase6.py crashes at check 3, so checks 4 (ASR), 5 (determinism), 6 (cancel/resume), 7 (crash recovery), 8 (provenance header) were never tested.
- **Root cause**: Hard assertion at check 3 prevents reaching later checks.
- **Impact**: These features are implemented but unverified by the automated script.
- **Files**: `scripts/verify_phase6.py`

## KI-003: Phase 5 verification script missing
- **Symptom**: No `scripts/verify_phase5.py` exists
- **Root cause**: Phase 5 (datasets/checkers) was implemented but the verify script was not created
- **Impact**: Dataset import, publishing, content hashing, and checkers are unverified by script (but used successfully by Phase 6 runs)
- **Files**: `scripts/` directory
