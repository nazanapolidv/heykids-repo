#!/bin/sh

# HeyKids! - Redis Healthcheck
# R09.3-A-R01 candidate
#
# Dedicated ACL identity.
# Direct client timeout compatible with BusyBox.
# Docker outer timeout: 3 seconds.

set +x
exec 2>/dev/null

PATH=/usr/local/bin:/usr/bin:/bin
LC_ALL=C

export PATH LC_ALL

unset REDISCLI_AUTH REDISCLI_HISTFILE

umask 077

SECRET_FILE=/run/secrets/redis-health-password
HEALTH_USER='heykids_redis_health'

fail() {
    printf '%s\n' 'REDIS_HEALTHCHECK=FAIL'
    exit 1
}

# Reject missing, unreadable or non-regular credentials.

[ ! -L "$SECRET_FILE" ] &&
[ -f "$SECRET_FILE" ] &&
[ -r "$SECRET_FILE" ] || fail

# Accept exactly 64 hex characters, with an optional LF.

size=$(wc -c < "$SECRET_FILE") || fail

case "$size" in
    64|65) ;;
    *) fail ;;
esac

password=$(cat "$SECRET_FILE") || fail

[ "${#password}" -eq 64 ] || fail

case "$password" in
    *[!0123456789abcdefABCDEF]*) fail ;;
esac

# Reject unexpected bytes, embedded NULs and extra newlines.

if printf '%s' "$password" | cmp -s "$SECRET_FILE" -; then
    :
elif printf '%s\n' "$password" | cmp -s "$SECRET_FILE" -; then
    :
else
    fail
fi

# Apply the timeout directly to the network client.
#
# Capture stdout and stderr together.
# Append a byte describing the exit status.
#
# Success requires:
#   PONG + LF + success marker
#
# Any authentication diagnostic, unexpected response or
# nonzero exit status causes the healthcheck to fail.

encoded=$(
    set -o pipefail || exit 1
    {
        diagnostics=$(
            set -o pipefail || exit 1
            REDISCLI_AUTH="$password" timeout -s KILL 1.8s redis-cli \
                -e --raw -h 127.0.0.1 -p 6379 --user "$HEALTH_USER" PING \
                2>&1 1>&3 3>&- | od -An -v -tx1
        ) || exit 1

        [ -z "$diagnostics" ] || exit 1
    } 3>&1 | od -An -v -tx1
) || fail

unset password REDISCLI_AUTH

encoded=$(printf '%s' "$encoded" | tr -d ' \n\t') || fail

[ "$encoded" = '504f4e470a' ] || fail

printf '%s\n' 'REDIS_HEALTHCHECK=PASS'

exit 0
