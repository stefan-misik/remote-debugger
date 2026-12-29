#!/usr/bin/env bash
set -euo pipefail

usage() {
    cat <<'EOF'
Usage:
  bash scripts/package.sh build
  sudo bash scripts/package.sh install WHEEL {1.44|1.3}

build   Build a wheel and source archive in dist/ (set PYTHON to select a venv).
install Install a trusted local wheel on 32-bit Raspberry Pi OS and enable
        the service for next boot. Does not enable SPI or start the service.
EOF
}

die() {
    printf 'package: %s\n' "$*" >&2
    exit 1
}

case "${1:-}" in
    build)
        [[ $# == 1 ]] || die 'build takes no arguments'
        root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
        "${PYTHON:-python3}" -m build --outdir "$root/dist" "$root"
        ;;
    install)
        [[ $# == 3 ]] || die 'install requires a wheel and a HAT size (1.44 or 1.3)'
        [[ $3 == 1.44 || $3 == 1.3 ]] || die 'HAT size must be 1.44 or 1.3'
        [[ -f $2 && ${2##*/} == remote_debugger-*-py3-none-any.whl ]] || die 'provide the local remote-debugger wheel from the build step'
        wheel=$(realpath -- "$2")
        [[ $EUID == 0 ]] || die 'install must be run with sudo on the Pi'
        if [[ ! -r /proc/device-tree/model ]] || ! grep -aq '^Raspberry Pi' /proc/device-tree/model; then
            die 'install requires a Raspberry Pi'
        fi
        [[ $(dpkg --print-architecture) == armhf ]] || die 'install requires 32-bit Raspberry Pi OS'

        apt-get update
        apt-get install -y python3-venv python3-pil python3-lgpio python3-spidev \
            python3-smbus2 python3-cbor2

        prefix=/opt/remote-debugger
        /usr/bin/python3 -m venv --system-site-packages "$prefix/venv"
        "$prefix/venv/bin/python" -m pip install --upgrade "${wheel}[pi]"

        if ! getent group spi >/dev/null || ! getent group gpio >/dev/null; then
            die 'the Raspberry Pi OS spi and gpio groups are required'
        fi
        if ! getent passwd remote-debugger >/dev/null; then
            useradd --system --user-group --no-create-home --shell /usr/sbin/nologin remote-debugger
        fi

        script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
        install -D -m 0644 "$script_dir/../deploy/remote-debugger.service" \
            /etc/systemd/system/remote-debugger.service
        install -d -m 0755 /etc/remote-debugger
        printf 'REMOTE_DEBUGGER_HAT=%s\n' "$3" > /etc/remote-debugger/display.conf
        systemctl daemon-reload
        systemctl enable remote-debugger.service
        printf 'Installed and enabled. Make sure SPI is enabled before booting or starting the service.\n'
        ;;
    -h|--help)
        usage
        ;;
    *)
        usage >&2
        exit 2
        ;;
esac