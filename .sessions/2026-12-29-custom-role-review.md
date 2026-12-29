# 29 December 2026 — Custom role confirmation

> **Status:** `complete`

## Evidence and scope

Screen-free review on aabdb0f1 found that the final per-role colour
selection called the service without checking the actor again. Repeating
a previous selection could apply a colour to the next name. Custom bulk
creation now shares the catalogue confirmation and receipt in the private
message. A superseded chooser cannot submit another batch.

Tests cover the interaction callbacks with a mocked service. Codex review
reported no findings on 983fa710. See #2861 for final CI. No live result or READY verdict.
After deployment, try two custom names in the QA server. Compare different
colours in review, go Back and check neither exists. Repeat with Manage
Roles withdrawn before Confirm, then confirm as owner, verify reuse and
remove only newly created disposable roles.

## Context delta

- **📊 Model:** GPT-6
- **🛠 Friction → guard:** Catalogue tests missed the parallel custom
  picker. Test the final selection and confirmation separately.

## 📤 Run report

- **Did:** Protect bulk role creation after permission loss. **Outcome:** partial
- **Shipped:** #2861 prepared for coordinator review and release.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Check CI, review, worker revision and the supervised cases above.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 1 before card close |
| Repo-rule trips | 0 at submission |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
