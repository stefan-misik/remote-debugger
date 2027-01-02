#!/usr/bin/env bash
set -euo pipefail

usage() {
    cat <<'EOF'
Usage:
  bash scripts/package.sh build
  sudo bash scripts/package.sh install WHEEL [1.44|1.3]

build   Build a wheel and source archive in dist/ (set PYTHON to select a venv).
install Install or update from a trusted local wheel on 32-bit Raspberry Pi
        OS (Trixie) and enable the service for next boot. The first install
        needs the HAT size. An update keeps the configuration and settings.
        Does not enable SPI. Restarts the service only if it is running.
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
        [[ $# == 2 || $# == 3 ]] || die 'install requires a wheel and, the first time, a HAT size (1.44 or 1.3)'
        [[ $# == 2 || $3 == 1.44 || $3 == 1.3 ]] || die 'HAT size must be 1.44 or 1.3'
        [[ -f $2 && ${2##*/} == remote_debugger-*-py3-none-any.whl ]] || die 'provide the local remote-debugger wheel from the build step'
        hat=${3:-}
        config=/etc/remote-debugger/config.yaml
        old_config=/etc/remote-debugger/display.conf
        if [[ ! -e $config && -z $hat && -r $old_config ]]; then
            hat=$(sed -n 's/^REMOTE_DEBUGGER_HAT=//p' "$old_config")
        fi
        [[ -e $config || $hat == 1.44 || $hat == 1.3 ]] || die 'the first install requires a HAT size (1.44 or 1.3)'
        wheel=$(realpath -- "$2")
        [[ $EUID == 0 ]] || die 'install must be run with sudo on the Pi'
        if [[ ! -r /proc/device-tree/model ]] || ! grep -aq '^Raspberry Pi' /proc/device-tree/model; then
            die 'install requires a Raspberry Pi'
        fi
        [[ $(dpkg --print-architecture) == armhf ]] || die 'install requires 32-bit Raspberry Pi OS'

        # shellcheck source=/dev/null
        . /etc/os-release
        [[ ${VERSION_CODENAME:-} == trixie ]] || die 'install requires Raspberry Pi OS based on Debian Trixie'

        apt-get update
        apt-get install -y python3-venv python3-pil python3-lgpio python3-spidev \
            python3-smbus2 python3-cbor2 python3-yaml openocd network-manager polkitd

        prefix=/opt/remote-debugger
        /usr/bin/python3 -m venv --system-site-packages "$prefix/venv"
        "$prefix/venv/bin/python" -m pip install "${wheel}[pi]"
        # pip skips a rebuilt wheel whose version did not change.
        "$prefix/venv/bin/python" -m pip install --force-reinstall --no-deps "$wheel"

        for group in spi gpio plugdev; do
            getent group "$group" >/dev/null || die "the Raspberry Pi OS $group group is required"
        done
        if ! getent passwd remote-debugger >/dev/null; then
            useradd --system --user-group --no-create-home --shell /usr/sbin/nologin remote-debugger
        fi

        deploy=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../deploy" && pwd)
        install -D -m 0644 "$deploy/remote-debugger.service" /etc/systemd/system/remote-debugger.service
        install -D -m 0644 "$deploy/50-remote-debugger.rules" /etc/polkit-1/rules.d/50-remote-debugger.rules
        install -d -m 0755 /etc/remote-debugger
        if [[ ! -e $config ]]; then
            sed "s/@HAT@/$hat/" "$deploy/config.yaml" > "$config"
        elif [[ -n $hat ]]; then
            printf 'Keeping %s. Edit it to change the HAT size.\n' "$config"
        fi
        rm -f -- "$old_config"
        # Visible from any PC, so users know where to put firmware.
        mkdir -p /boot/firmware/remote-debugger
        systemctl daemon-reload
        systemctl enable remote-debugger.service
        systemctl try-restart remote-debugger.service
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