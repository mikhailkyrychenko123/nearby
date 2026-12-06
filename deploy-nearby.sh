#!/bin/sh
set -eu

root=/opt/buyget-nearby
config=/etc/caddy/Caddyfile
release="$root/releases/$(date -u +%Y%m%d-%H%M%S)"
old_release=$(readlink "$root/current" || true)
backup=$(mktemp /etc/caddy/Caddyfile.nearby-backup.XXXXXX)
cp -p "$config" "$backup"

install -d -m 0755 "$release"
install -d -m 0750 -o buyget -g buyget "$root/data"
tar --no-same-owner -xzf "$1" -C "$release"
if [ ! -f "$root/service.env" ]; then
    printf 'Nearby settings file is missing; refusing to replace or generate settings.\n' >&2
    exit 1
fi
if ! grep -q '^NEARBY_RAKUTEN_POSTBACK_KEY=.' "$root/service.env"; then
    printf 'Nearby postback setting is missing; refusing to generate or replace it.\n' >&2
    exit 1
fi

cat > /etc/systemd/system/buyget-nearby.service <<'UNIT'
[Unit]
Description=BuyGet Nearby private trial
After=network.target

[Service]
Type=simple
User=buyget
Group=buyget
WorkingDirectory=/opt/buyget-nearby/current
Environment=NEARBY_PORT=8871
Environment=NEARBY_DATA_DIR=/opt/buyget-nearby/data
Environment=NEARBY_CATALOG_DB=/opt/buyget-intelligence/data/catalog.sqlite3
Environment=NEARBY_BUYGET_DIR=/opt/buyget-intelligence/current/buyget_intelligence
Environment=NEARBY_PUBLIC_ROOT=/buyget/nearby
Environment=NEARBY_PUBLIC_ORIGIN=https://basturma.kiev.ua
Environment=NEARBY_SECURE_COOKIE=1
EnvironmentFile=/opt/buyget-nearby/service.env
ExecStart=/usr/bin/python3 -B /opt/buyget-nearby/current/server.py
Restart=on-failure
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=/opt/buyget-nearby/data
InaccessiblePaths=/opt/buyget-intelligence/service.env
UMask=0077

[Install]
WantedBy=multi-user.target
UNIT

switch_release() {
    ln -s "$1" "$root/current.next"
    mv -Tf "$root/current.next" "$root/current"
}
rollback() {
    cp -p "$backup" "$config"
    systemctl reload caddy || true
    if [ -n "$old_release" ]; then
        switch_release "$old_release"
        systemctl restart buyget-nearby || true
    else
        systemctl disable --now buyget-nearby || true
    fi
}
trap rollback EXIT
switch_release "$release"
systemctl daemon-reload
systemctl enable buyget-nearby
systemctl restart buyget-nearby
curl --retry 5 --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:8871/app/manifest.json | grep -q 'BuyGet Nearby'

python3 - "$config" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
data = p.read_text()
start = "app.basturma.kiev.ua {\n"
if "handle_path /buyget/nearby/*" not in data:
    assert data.count(start) == 1
    p.write_text(data.replace(start, start + """    redir /buyget/nearby /buyget/nearby/ 308
    redir /buyget/nearby/app /buyget/nearby/app/ 308
    handle_path /buyget/nearby/* {
        reverse_proxy 127.0.0.1:8871
    }
"""))
PY
caddy validate --config "$config" --adapter caddyfile
systemctl reload caddy
curl -fsS https://basturma.kiev.ua/buyget/nearby/ | grep -q 'Open BuyGet Nearby'
curl -fsS https://basturma.kiev.ua/buyget/nearby/app/manifest.json | grep -q 'BuyGet Nearby'
trap - EXIT
printf 'Nearby service: '
systemctl is-active buyget-nearby
printf 'Trial invite and Rakuten callback keys: configured\n'
