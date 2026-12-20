#!/bin/sh
set -eu

umask 077

fail() {
    printf '%s\n' "ACL_RENDER=FAIL" >&2
    exit 1
}

if [ "$#" -ne 7 ]; then
    printf '%s\n' \
        "Usage: render-acl.sh OUTPUT ADMIN CHANNELS CONTACTS HEALTH MESSAGING MONITOR" \
        >&2
    exit 64
fi

output=$1
admin_file=$2
channels_file=$3
contacts_file=$4
health_file=$5
messaging_file=$6
monitor_file=$7

runtime_uid=${REDIS_RUNTIME_UID:-999}
runtime_gid=${REDIS_RUNTIME_GID:-1000}

digest_file() {
    secret_file=$1

    [ -f "$secret_file" ] || fail
    [ ! -L "$secret_file" ] || fail

    mode=$(stat -c '%a' "$secret_file")

    case "$mode" in
        400|600)
            ;;
        *)
            fail
            ;;
    esac

    size=$(wc -c < "$secret_file" | tr -d ' ')

    case "$size" in
        64|65)
            ;;
        *)
            fail
            ;;
    esac

    secret=$(sed -n '1p' "$secret_file")

    [ "${#secret}" -eq 64 ] || fail

    printf '%s' "$secret" |
        LC_ALL=C grep -Eq '^[0-9A-Fa-f]{64}$' ||
        fail

    if [ "$size" -eq 65 ]; then
        final_byte=$(
            tail -c 1 "$secret_file" |
                od -An -t u1 |
                tr -d ' '
        )
        [ "$final_byte" = "10" ] || fail
    fi

    printf '%s' "$secret" |
        sha256sum |
        awk '{print $1}'
}

admin_digest=$(digest_file "$admin_file")
channels_digest=$(digest_file "$channels_file")
contacts_digest=$(digest_file "$contacts_file")
health_digest=$(digest_file "$health_file")
messaging_digest=$(digest_file "$messaging_file")
monitor_digest=$(digest_file "$monitor_file")

output_directory=$(dirname "$output")
[ -d "$output_directory" ] || fail

temporary=$(mktemp "$output_directory/.users.acl.XXXXXX")

cleanup() {
    rm -f "$temporary"
}
trap cleanup EXIT HUP INT TERM

{
    printf '%s\n' \
        'user default reset off'

    printf '%s\n' \
        "user heykids_admin reset on ~* &* +@all resetpass #$admin_digest"

    printf '%s\n' \
        "user heykids_channels reset on +ping +hello +client|setinfo +info|server +multi +exec +discard (~heykids:channels:v1* +eval +del +expire +zadd +zcount +zrange +zrem +zremrangebyscore +bzpopmin +zpopmin) (~heykids:messaging:ws-continuity:v1:epoch +get +set) resetpass #$channels_digest"

    printf '%s\n' \
        "user heykids_contacts reset on +ping +hello +client|setinfo +select|1 (~heykids:contacts:rl:v1:* +eval +get +set +time) resetpass #$contacts_digest"

    printf '%s\n' \
        "user heykids_redis_health reset on +ping +hello +client|setinfo resetpass #$health_digest"

    printf '%s\n' \
        "user heykids_messaging reset on +ping +hello +client|setinfo +select|1 (~heykids:messaging:rl:v1:* +eval +get +set +time) (~heykids:messaging:ws-ticket:v1:* +set +getdel) (~heykids:messaging:ws-lease:v1:* +eval +del +pexpireat +time +zadd +zcard +zrem +zremrangebyscore +zscore) resetpass #$messaging_digest"

    printf '%s\n' \
        "user heykids_monitor on resetkeys resetchannels -@all +ping +hello +client|setinfo +info +latency|latest resetpass #$monitor_digest"
} > "$temporary"

chmod 0400 "$temporary"
chown "$runtime_uid:$runtime_gid" "$temporary"
mv -f "$temporary" "$output"

trap - EXIT HUP INT TERM

printf '%s\n' 'ACL_RENDER=PASS'
printf '%s\n' 'ACL_SECRET_VALUES_PRINTED=NO'
