#!/bin/sh
set -eu

install_homelab_ca() {
    if [ "$(id -u)" -eq 0 ]; then
        printf '%s\n' 'Run this as your desktop user. The installer uses sudo for system trust.' >&2
        return 1
    fi

    temp_dir=$(mktemp -d)
    trap 'rm -rf "$temp_dir"' EXIT
    trap 'exit 1' HUP INT TERM
    certificate="$temp_dir/homelab-root-ca.crt"
    curl --proto '=https' --proto-redir '=https' -fsSL __CERT_URL__ -o "$certificate"
    openssl x509 -in "$certificate" -checkend 0 -noout
    openssl x509 -in "$certificate" -outform DER -out "$temp_dir/ca.der"
    fingerprint=$(openssl dgst -sha256 "$temp_dir/ca.der" | awk '{ print $NF }')
    if [ "$fingerprint" != '__CERT_SHA256__' ]; then
        printf '%s\n' 'The downloaded CA certificate did not match the installer fingerprint.' >&2
        return 1
    fi

    printf 'Installing the Homelab Root CA for website trust (SHA-256 %s).\n' "$fingerprint"
    case "$(uname -s)" in
        Darwin)
            sudo security add-trusted-cert -d -r trustRoot -p ssl \
                -k /Library/Keychains/System.keychain "$certificate"
            printf '%s\n' 'Installed in the System keychain. Restart your browsers.'
            ;;
        Linux)
            install_linux_ca "$certificate" "$fingerprint"
            ;;
        *)
            printf '%s\n' 'This installer supports macOS and Linux.' >&2
            return 1
            ;;
    esac
}

install_linux_ca() {
    certificate=$1
    fingerprint=$2
    if command -v update-ca-certificates >/dev/null 2>&1; then
        system_ca=/usr/local/share/ca-certificates/homelab-root-ca.crt
        sudo install -D -m 0644 "$certificate" "$system_ca"
        sudo update-ca-certificates
    elif command -v update-ca-trust >/dev/null 2>&1; then
        system_ca=/etc/pki/ca-trust/source/anchors/homelab-root-ca.crt
        sudo install -D -m 0644 "$certificate" "$system_ca"
        sudo update-ca-trust extract
    else
        printf '%s\n' 'This Linux distribution has no supported system CA update command.' >&2
        return 1
    fi

    if ! command -v certutil >/dev/null 2>&1; then
        if command -v apt-get >/dev/null 2>&1; then
            sudo apt-get install -y libnss3-tools
        elif command -v dnf >/dev/null 2>&1; then
            sudo dnf install -y nss-tools
        else
            printf '%s\n' 'System CA installed. Install your distribution’s NSS tools and rerun for Chromium.' >&2
            return 1
        fi
    fi

    nss_db="$HOME/.pki/nssdb"
    if [ ! -f "$nss_db/cert9.db" ] && [ -f "$HOME/.local/share/pki/nssdb/cert9.db" ]; then
        nss_db="$HOME/.local/share/pki/nssdb"
    fi
    mkdir -p "$nss_db"
    if [ ! -f "$nss_db/cert9.db" ]; then
        certutil -N -d "sql:$nss_db" --empty-password
    fi
    nickname="Homelab Root CA ($fingerprint)"
    if ! certutil -L -d "sql:$nss_db" -n "$nickname" >/dev/null 2>&1; then
        certutil -A -d "sql:$nss_db" -n "$nickname" -t 'C,,' -i "$certificate"
    fi

    sudo python3 - "$system_ca" <<'PY'
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile

path = Path("/etc/firefox/policies/policies.json")
path.parent.mkdir(parents=True, exist_ok=True)
with (path.parent / ".homelab-ca.lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    config = json.loads(path.read_text()) if path.exists() else {}
    certificates = config.setdefault("policies", {}).setdefault("Certificates", {})
    installs = certificates.setdefault("Install", [])
    if sys.argv[1] not in installs:
        installs.append(sys.argv[1])
        fd, temp_path = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "w") as output:
                json.dump(config, output, indent=2)
                output.write("\n")
                os.fchmod(output.fileno(), path.stat().st_mode & 0o777 if path.exists() else 0o644)
            os.replace(temp_path, path)
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)
PY
    printf '%s\n' 'Installed system, Chromium and Firefox trust. Restart your browsers.'
    printf '%s\n' 'Sandboxed browser packages may need a separate certificate import.'
}

install_homelab_ca "$@"
