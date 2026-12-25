"""Settings keys owned by posts on a schedule (services.scheduled_posts)."""

# The server's time zone, an IANA name such as "Europe/Amsterdam". Empty = not chosen
# yet. Written only by AutomationMutationPipeline.set_zone, which moves the planned
# posts along in the same transaction.
SERVER_TIME_ZONE = "server_time_zone"
