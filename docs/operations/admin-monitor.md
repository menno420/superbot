# Private SuperBot monitor

> **Status:** `reference` · [Health and diagnostics](../subsystems/health-diagnostics.md)

Use a dedicated server you own. Keep the existing Railway deployment webhook
in its own channel. The worker cannot post if it is down or disconnected.

## Enable

1. Create a private text channel named `superbot-monitor`. Deny View Channel
   to @everyone and allow only the server owner and SuperBot. An administrator
   can bypass channel restrictions and counts as a viewer, even if offline.
2. In this channel, allow SuperBot View Channel, Read Message History,
   Send Messages, Embed Links and Manage Webhooks. Allow Attach Files for the
   illustrated [usage card](usage-meter.md). No server administrator grant is needed.
3. As the platform owner who also owns this server, run `/platform` in that channel
   and choose **Enable or refresh monitor**. This creates a dedicated webhook
   and posts the first report. The same button refreshes it on demand.

The bot checks again every ten minutes. It updates the latest dashboard in place
and posts a fresh one on a change of subsystem status, displayed configuration
or meter availability. Recovery appears the same way. No mentions. The latest
25 messages are searched for the last report by this webhook, so keep chat elsewhere.
If no matching report is found a fresh one is posted.

## Reading the dashboard

- **Service checks** use the same snapshot as Platform, including a database probe
  and a fresh consistency check. Unknown means the check could not confirm status.
  A failed consistency check is named, such as `Consistency (config arbitration)`.
  Open `/platform` → Runtime / status to investigate. No raw errors are sent.
- **Configuration** shows the worker AI switch, automatic slash sync and effective
  image limits. These are deployment settings. Use `/settings` in the relevant
  server for the local configuration.
- **Usage** reports recorded actions and provider attempts since UTC midnight.
  Calls can include retries. The image ledger counts reservations. Missing data
  stays labelled and a failed chart falls back to totals. Use `/ai usage` for detail.
- **Overdue** by a full interval? Check Railway and the worker logs, then the
  channel name, permissions, viewable members and webhook. The monitor pauses
  if privacy cannot be verified. Existing Discord history is still visible to
  anyone granted access, so keep this channel private.

## Stop or recover

Rename the channel to pause. Remove its SuperBot monitor webhook in Discord
Integrations to stop. A routine never recreates a missing webhook. Enabling
again explicitly will recreate it. No URL is needed in the database, Railway or
chat. The bot checks the webhook creator and channel on rediscovery. A name
collision with another creator blocks activation. Other webhooks are untouched.

## Daily report and history

The first refresh at or after 00:05 UTC archives the previous UTC day if
monitoring was already enabled before midnight. The delay allows pending writes
to flush. A new live board follows the archive. Keep the last 25 messages intact
for restart deduplication. A missed day during a longer outage is not backfilled.
The private **Daily preview** button in `/platform` shows today's data so far.

The graph shows recorded activity and provider calls in 15-minute intervals.
A difference against the previous day is a comparison of recorded counts only.
Coverage may differ between days. See [rate assumptions](usage-meter.md).
No provider calls are made to prepare a report.

**Change history** shows up to 12 recent changes from the settings mutation
audit across current servers and global defaults. The board also shows the
latest change. Both show the setting, scope, timestamp and actor type. The
database query omits values and actor IDs. Legacy writes outside the audit,
Discord permission changes and arbitrary environment variables are out of scope.

## Availability from the independent panel

The separate Railway panel service checks the worker's existing private
`/ready` endpoint once a minute when `WORKER_ALERT_WEBHOOK` is configured on the
panel. Give it a dedicated Discord incoming webhook for this channel and no bot
credentials. The panel only posts generic availability notices. It cannot
recheck Discord membership. Remove its webhook separately before sharing the
channel. Never paste the URL in chat, logs or source control.

Three consecutive failed checks open an incident. Two consecutive healthy
checks close it. A rejected notice retries at the next qualifying check.
Restarting the panel clears this in-memory state, so a continuing outage can
be reported again. Run one panel process. No alert is possible if the panel
is also down or Discord cannot receive messages. Keep Railway's existing
deployment notifications. Remove the panel variable to disable probes.

## Bloons refreshes

On startup the scheduler resumes the remaining interval of each successful
scheduled parent from existing ingestion history. Manual or failed runs do
not establish freshness. Interrupted dependency work is eligible for retry.
If history is unavailable the regular startup refresh remains the fallback.
Check worker logs for `BTD6 resumed` and compare the BTD6 provider breakdown
over equivalent windows before tuning source intervals.
