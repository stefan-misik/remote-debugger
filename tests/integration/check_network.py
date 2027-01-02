"""Check NetworkManager control against simulated radios. Changes the host's Wi-Fi!

Run as root in a disposable Debian VM only. See docs/11-testing.md.
"""

import os
from pathlib import Path
import pwd
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from remote_debugger.errors import AppError
from remote_debugger.local_address import read_ipv4
from remote_debugger.network import AP_CONNECTION, NetworkManager, NetworkStatus

HOME, PASSWORD = "Home: net\\work", "correct horse: battery\\1"
USER = "remote-debugger"


def sh(*args, check=True):
    return subprocess.run(args, check=check, capture_output=True, text=True).stdout


def expect(condition, message):
    print(("ok   " if condition else "FAIL ") + message, flush=True)
    if not condition:
        sys.exit(1)


def rejected(call, message):
    try:
        call()
    except AppError as error:
        expect(message in str(error), f"rejected with: {error}")
    else:
        expect(False, f"expected an error: {message}")


def until(condition, seconds=40):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.5)
    return False


def prepare_radios():
    """wlan0: the Appliance. wlan1: a home router. wlan2: a laptop in its own namespace."""
    for name in ("hostapd", "wpa_supplicant -B", "dnsmasq --interface=wlan1"):
        sh("pkill", "-f", name, check=False)
    sh("ip", "netns", "delete", "laptop", check=False)
    sh("modprobe", "-r", "mac80211_hwsim", check=False)
    for line in sh("nmcli", "-t", "-f", "UUID,TYPE", "connection", "show").splitlines():
        if line.endswith(":802-11-wireless"):
            sh("nmcli", "connection", "delete", line.partition(":")[0])
    sh("modprobe", "mac80211_hwsim", "radios=3")
    for radio in ("wlan1", "wlan2"):
        until(lambda: subprocess.run(("nmcli", "device", "set", radio, "managed", "no"),
                                     capture_output=True).returncode == 0)
        until(lambda: sh("nmcli", "-g", "GENERAL.STATE", "device", "show", radio).startswith("10"))
    time.sleep(2)  # It still resets the radio shortly after letting go of it.
    sh("ip", "address", "add", "10.9.0.1/24", "dev", "wlan1")
    Path("/tmp/hostapd.conf").write_text(
        f"interface=wlan1\ndriver=nl80211\nssid2=P\"{HOME.replace(chr(92), chr(92) * 2)}\"\n"
        f"hw_mode=g\nchannel=6\nwpa=2\nwpa_key_mgmt=WPA-PSK\nrsn_pairwise=CCMP\nwpa_passphrase={PASSWORD}\n")
    sh("hostapd", "-B", "/tmp/hostapd.conf")
    sh("dnsmasq", "--interface=wlan1", "--bind-interfaces", "--except-interface=lo", "--port=0",
       "--dhcp-range=10.9.0.50,10.9.0.99", "--pid-file=/tmp/home-dnsmasq.pid")


def laptop_joins(name, password):
    phy = Path("/sys/class/net/wlan2/phy80211/name").read_text().strip()
    Path("/tmp/laptop.conf").write_text(subprocess.run(
        ("wpa_passphrase", name), input=password, capture_output=True, text=True, check=True).stdout)
    sh("ip", "netns", "add", "laptop")
    sh("ip", "netns", "exec", "laptop", "sleep", "0")
    holder = subprocess.Popen(("ip", "netns", "exec", "laptop", "sleep", "300"))
    time.sleep(0.5)
    try:
        sh("iw", "phy", phy, "set", "netns", str(holder.pid))
        run = ("ip", "netns", "exec", "laptop")
        sh(*run, "ip", "link", "set", "wlan2", "up")
        sh(*run, "wpa_supplicant", "-B", "-i", "wlan2", "-c", "/tmp/laptop.conf", "-P", "/tmp/laptop.pid")
        joined = until(lambda: "Connected to" in sh(*run, "iw", "dev", "wlan2", "link", check=False), 30)
        sh("pkill", "-F", "/tmp/laptop.pid", check=False)
        return joined
    finally:
        holder.kill()


def check():
    """Runs as the service user, so that the polkit rule is tested too."""
    network = NetworkManager()
    network.prepare()
    password = network.ap_password()
    expect(len(password) == 12 and network.ap_name() == "remote-debugger", "AP created with a random password")
    network.prepare()
    expect(network.ap_password() == password, "preparing again keeps the password")

    found = {item.ssid: item for item in network.scan()}
    expect(HOME in found and found[HOME].secured and not found[HOME].known, "scan finds the secured network")
    rejected(lambda: network.connect(HOME, "not the password"), "Wrong password")
    expect(network.known() == [], "a network that never worked is not remembered")
    rejected(lambda: network.connect("Missing", "password1"), "Network not found")
    network.connect(HOME, PASSWORD)
    expect(network.status() == NetworkStatus("wifi", HOME), "connected to Wi-Fi")
    expect(str(read_ipv4(preferred_interface="wlan0")).startswith("10.9.0."), "Wi-Fi address is shown")
    expect(network.known() == [HOME], "network is known")

    network.set_ap_name("Bench 7: east")
    network.set_ap_password("s3cret:#\"'$pass")
    expect(network.ap_password() == "s3cret:#\"'$pass", "AP password with symbols is stored exactly")
    network.start_ap()
    expect(network.status() == NetworkStatus("ap", "Bench 7: east"), "AP is running")
    expect(read_ipv4(preferred_interface="wlan0") is not None, "AP address is shown")
    rejected(network.scan, "Stop the access point")
    rejected(lambda: network.set_ap_name("x"), "Stop the access point")


def check_after():
    network = NetworkManager()
    network.stop_ap()
    expect(until(lambda: network.status() == NetworkStatus("wifi", HOME)), "known Wi-Fi returns by itself")
    network.connect(HOME, None)
    expect(network.status().mode == "wifi", "reconnect without a password")
    rejected(lambda: network.connect(HOME, "changed password"), "Wrong password")
    network.connect(HOME, PASSWORD)
    expect(network.known() == [HOME], "new password replaces the old one")
    network.forget(HOME)
    expect(network.known() == [] and network.status() == NetworkStatus(), "network is forgotten")


def as_user(name):
    sh("sync")
    result = subprocess.run(("runuser", "-u", USER, "--", sys.executable, "-I", __file__, name))
    if result.returncode:
        sys.exit(result.returncode)


def main():
    if len(sys.argv) > 1:
        {"check": check, "after": check_after}[sys.argv[1]]()
        return
    if os.geteuid() != 0 or subprocess.run(("systemd-detect-virt", "--quiet", "--vm")).returncode:
        sys.exit("Run this as root in a disposable VM")
    try:
        pwd.getpwnam(USER)
    except KeyError:
        sh("useradd", "--system", "--user-group", "--no-create-home", USER)
    rules = Path(__file__).resolve().parents[2] / "deploy" / "50-remote-debugger.rules"
    sh("install", "-m", "0644", str(rules), "/etc/polkit-1/rules.d/")
    time.sleep(1)
    prepare_radios()
    as_user("check")
    network = NetworkManager()
    expect(laptop_joins(network.ap_name(), network.ap_password()), "a laptop joins the AP")
    as_user("after")
    others = ("runuser", "-u", "nobody", "--", "nmcli", "connection", "up", AP_CONNECTION)
    expect(subprocess.run(others, capture_output=True).returncode != 0, "other users gain no rights")
    print("All network checks passed")


if __name__ == "__main__":
    main()
