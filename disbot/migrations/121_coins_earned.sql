-- Migration 121: the coins members earned before the scorebook counted them.
--
-- Migration 116 left coins out, so the total only knew what was earned since
-- 2026-12-23. The all-time coin board now ranks that total (it was the
-- balance), so it is filled here from economy_audit_log, where every change of
-- a balance is written down with its reason.
--
--   * What counts is what score_service.is_earned says (the same reasons).
--   * Coins held before the log began count as earned: nobody knows better.
--   * A staff reset wrote nothing in the log, but the balance starts again from
--     zero. Only what came after the last one counts.
--
-- GREATEST keeps what is already counted, so running it twice changes nothing.
-- Rollback: none needed, the older code does not read these totals.

WITH log AS (
    SELECT id, guild_id, user_id, delta, new_balance, reason,
           new_balance - delta AS before,
           LAG(new_balance) OVER (PARTITION BY guild_id, user_id ORDER BY id) AS previous
      FROM economy_audit_log
     WHERE guild_id <> 0
), counted AS (
    SELECT *,
           COUNT(*) FILTER (WHERE previous > 0 AND before = 0)
               OVER (PARTITION BY guild_id, user_id ORDER BY id) AS resets
      FROM log
), latest AS (
    SELECT *, MAX(resets) OVER (PARTITION BY guild_id, user_id) AS last_reset
      FROM counted
), earned AS (
    SELECT guild_id, user_id,
           COALESCE(SUM(delta) FILTER (
               WHERE delta > 0 AND (reason LIKE 'work:%' OR reason LIKE 'daily%'
                  OR reason LIKE 'mining:sell%' OR reason LIKE 'farm:collect%')
           ), 0)
           + COALESCE(SUM(GREATEST(before, 0)) FILTER (WHERE previous IS NULL), 0)
               AS amount,
           (ARRAY_AGG(new_balance ORDER BY id DESC))[1] AS balance
      FROM latest
     WHERE resets = last_reset
     GROUP BY guild_id, user_id
)
INSERT INTO score_totals (guild_id, stat, user_id, amount)
SELECT e.guild_id, 'coins', e.user_id, e.amount
  FROM earned e
  LEFT JOIN xp x ON x.guild_id = e.guild_id AND x.user_id = e.user_id
 WHERE e.amount > 0
   AND NOT (e.balance > 0 AND COALESCE(x.coins, 0) = 0)  -- reset, nothing since
UNION ALL
SELECT x.guild_id, 'coins', x.user_id, x.coins
  FROM xp x
 WHERE x.coins > 0 AND x.guild_id <> 0
   AND NOT EXISTS (SELECT 1 FROM economy_audit_log a
                    WHERE a.guild_id = x.guild_id AND a.user_id = x.user_id)
ON CONFLICT (guild_id, stat, detail, user_id) DO UPDATE
    SET amount = GREATEST(score_totals.amount, EXCLUDED.amount);
