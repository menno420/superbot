# 2026-12-26 - Setup advice consent after #2715

> **Status:** `complete`
> **Run type:** manual

- **📊 Model:** gpt-6
- **Venue:** Windows, Python 3.10.21, independent runtime mirror at 93bd8d9b. Verified every edited source/test against GitHub. Refreshed setup code and tests through #2716.

## Result

Three red fake-client cases on #2715. English and Dutch descriptions reached the client and no selection still sent once. Setup now discards the legacy argument, requires selected public text channels, checks the actor and button version, and expires the preview after five minutes. Gateway checks run after policy reads. Setup gets one attempt without SDK or second-provider retries. The unused setup explanation route stays closed. No changes to draft writes, review or apply.

## Evidence

328 focused tests passed including setup, read-only review, both providers, gateway and #2716 panels. Registered-schema cases cover welcome/welkom, mixed valid and unoffered labels, timeout, policy-off, revocation during policy read and six draft write spies. Mypy passed 1,140 files. Strict architecture 0 errors, 35 known warnings. Initial session gate failed as intended. Local full quality was not green on the reconstructed workspace (167 failed, 17,543 passed, 154 skipped, 2 xfailed and 10 errors in a mixed local snapshot with stale tests and missing modules, plus docs, artifact and consistency findings). First full CI found three failures. Switched to the shared guild resource resolver, refreshed environment source locations, and aligned only the two setup command entries with the exporter. Both matched fresh stable fields. Check final GitHub jobs on #2717. No live Discord, paid provider, credentials, deployment or merge.

## Context delta

- **Needed but not pointed to:** #2715 superseded the privacy baseline in the pending #2713 audit.
- **Pointed to but didn't need:** historical migration work.
- **Discovered by hand:** client overrides skip normal AI gates and both SDKs may retry separately. The setup regressions now cover override denial and one-shot dispatch.
- **Decisions made alone:** ignore free text entirely. The existing command stays available. A future language-aware goal picker can offer registered choices.
- **Flagged for maintainer:** cache freshness and real Discord interaction routing remain unverified. Only names made of word characters and hyphens are eligible. No translated UI was added.
- **Recovery:** invalidate open previews by restarting only under normal release approval. If reverting the PR, keep external setup disabled first because the previous version forwards text.

## 📬 Run report

- **Did:** guarded setup advice and added regression tests. **Outcome:** review pending
- **Shipped:** #2717, unmerged
- **Run type:** manual
- **❓ Owner decisions needed:** none
- **🛠 Owner manual steps:** none
- **💡 Self-initiated:** none
- **➡ Next:** verify the preview privately on a test guild with separate permission before rollout.
