# 2026-12-27 - One private message through Games and Chicken Farm

> **Status:** `complete`
> **Run type:** owner-directed

- **🤖 Model:** GPT · GPT-6 · implementation
- **📍 Venue:** Windows, Discord Desktop in SuperBot Harbor QA and GitHub

## Evidence

Before #2743, /games → Chicken Farm showed two independent private message footers. Games on the farm changed the second message into a second hub. The privacy work in cc8b6c36a kept privileged replies off shared cards but private_response always sent a fresh message. BaseView, the navigation helpers and the replacement tracker still exist.

Keep the public-to-private boundary. Inside private menus use private_response, defer_private_panel for slow opens, safe_edit for same-audience redraws and carry_back on rebuilds. Preserve separate shared game invitations, exports, error notices and prompts that refresh a still-live parent. Check Games → Farm → Shop → Back → Games → Fishing with a fresh slash command after deployment. An old extra message does not disappear retroactively.

## Context delta

- **🔍 Previous-session review:** traced the private delivery change and the later old-timeout guard. Reuse both.
- Needed but not pointed to — the distinction between an update defer and a thinking reply.
- Pointed to but unused — database migration procedures.
- Discovered by hand — Self-Roles retained a launcher interaction when it needed the private response.
- Decisions made alone — retain independent prompts, avoid a second view registry.
- Flagged for maintainer — other legacy pickers need individual review before replacing parents.
- **🛠 Friction → guard** — regression tests walk actual Games and Farm controls with Discord I/O mocked and assert the message is reused. Check shared, unknown and private origins separately.
- **Candidate rule:** none.

## 📋 Run report

- **Did:** routed private menu changes through the shared edit and replacement path. **Outcome:** partial pending live verification
- **Shipped:** #2743 for review
- **Run type:** manual
- **🔴 Owner decisions needed:** none
- **🟡 Owner manual steps:** none
- **💡 Self-initiated:** none
- **➡ Next:** verify the fresh private navigation loop after deployment.
