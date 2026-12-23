#!/bin/sh

set -e

YAMTRACK_INTERNAL_PORT=${YAMTRACK_INTERNAL_PORT:-8000}
# Must match src/config/gunicorn.py and the nginx upstream.
GUNICORN_PORT=23847

case "$YAMTRACK_INTERNAL_PORT" in
    *[!0-9]*)
        echo "Invalid YAMTRACK_INTERNAL_PORT: '$YAMTRACK_INTERNAL_PORT' (must be a number)" >&2
        exit 1
        ;;
esac
if [ "$YAMTRACK_INTERNAL_PORT" -lt 1 ] || [ "$YAMTRACK_INTERNAL_PORT" -gt 65535 ]; then
    echo "Invalid YAMTRACK_INTERNAL_PORT: '$YAMTRACK_INTERNAL_PORT' (must be between 1 and 65535)" >&2
    exit 1
fi
# nginx would become its own upstream and loop requests forever.
if [ "$YAMTRACK_INTERNAL_PORT" -eq "$GUNICORN_PORT" ]; then
    echo "Invalid YAMTRACK_INTERNAL_PORT: '$YAMTRACK_INTERNAL_PORT' is reserved for gunicorn inside the container" >&2
    exit 1
fi

# A fresh install with no SECRET gets its own, kept next to the database. An
# existing database keeps whatever it was started with, so nothing breaks.
if [ -z "${SECRET:-}" ] && [ -z "${SECRET_FILE:-}" ]; then
    if [ ! -f db/secret_key ] && [ ! -f db/db.sqlite3 ]; then
        (umask 077 && python -c "import secrets; print(secrets.token_urlsafe(50), end='')" > db/secret_key)
    fi
    [ ! -f db/secret_key ] || export SECRET_FILE="$PWD/db/secret_key"
fi

python manage.py migrate --noinput

PUID=${PUID:-1000}
PGID=${PGID:-1000}

# Only rewrite /etc/passwd when the ids differ, so a read-only root works with
# the image's own ids.
if [ -w /etc/passwd ]; then
    [ "$(id -g abc)" = "$PGID" ] || groupmod -o -g "$PGID" abc
    [ "$(id -u abc)" = "$PUID" ] || usermod -o -u "$PUID" abc
elif [ "$(id -u abc)" != "$PUID" ] || [ "$(id -g abc)" != "$PGID" ]; then
    echo "Read-only root: PUID and PGID stay at the image's own ids" >&2
fi

# The port is written into copies under /tmp; /etc may be read-only.
for conf in nginx.conf nginx.ipv6.conf; do
    sed \
        -e "s/listen [0-9]\{1,5\};/listen ${YAMTRACK_INTERNAL_PORT};/" \
        -e "s/listen \[::\]:[0-9]\{1,5\};/listen [::]:${YAMTRACK_INTERNAL_PORT};/" \
        "/etc/nginx/$conf" > "/tmp/$conf"
done

[ ! -w /medialedger ] || chown abc:abc /medialedger
chown -R abc:abc db
[ ! -w staticfiles ] || chown -R abc:abc staticfiles
[ ! -w /var/log/nginx ] || chown -R abc:abc /var/log/nginx
[ ! -w /var/lib/nginx ] || chown -R abc:abc /var/lib/nginx

exec supervisord -c /etc/supervisord.conf
