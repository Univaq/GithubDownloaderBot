# Database retention policy

The SQLite database keeps user-owned and active data according to these rules:

| Data | Retention |
| --- | --- |
| Queued and running jobs | Never removed by retention cleanup |
| Completed and failed jobs | 30 days after the last status update |
| Pending selections | 24 hours |
| Search history | Latest 20 entries per user |
| Search rate-limit events | Removed after their 60-second window during search requests |
| Favorites | Kept until the user removes them |

Expired selections are pruned during database initialization and whenever a new
selection is created. Terminal jobs are pruned during database initialization
and after worker completion/failure transitions. Cleanup is performed in the
same SQLite transaction as the relevant operation where applicable.

The retention cleanup does not remove queued jobs, running jobs, favorites, or
search history. A running job interrupted by a process restart is first marked
failed with a fresh update timestamp, preserving its diagnostic record for the
full retention period.

This policy bounds normal operational growth without treating completed-job
records as a permanent user-visible download history. If a future feature
exposes job history to users, revisit the 30-day policy before changing it.
