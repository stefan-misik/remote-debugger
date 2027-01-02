"""Stand-in for OpenOCD. It follows our command line and prints 0.12.0's messages.

FAKE_MODE selects a failure. With FAKE_GDB=host:port, clients of the GDB port
are connected to another GDB server, such as QEMU's. FAKE_DEVICE names a file
to keep open.
"""

import os
import re
import signal
import socket
import sys
import threading
import time


def say(line):
    print(line, file=sys.stderr, flush=True)


def fail(*lines):
    for line in lines:
        say(line)
    sys.exit(1)


def copy(source, sink):
    try:
        while data := source.recv(65536):
            sink.sendall(data)
    except OSError:
        pass
    for end in (source, sink):
        try:
            end.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def serve(port):
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind(("127.0.0.1", port))
    except OSError:
        fail(f"Error: couldn't bind gdb to socket on port {port}: Address already in use")
    listener.listen()
    say(f"Info : Listening on port {port} for gdb connections")
    return listener


def accept(listener, port):
    busy = threading.Lock()

    def session(client):
        say(f"Info : accepting 'gdb' connection on tcp/{port}")
        backend = os.environ.get("FAKE_GDB")
        if backend:
            host, _, number = backend.rpartition(":")
            server = socket.create_connection((host, int(number)))
            threading.Thread(target=copy, args=(server, client), daemon=True).start()
            copy(client, server)
        else:
            while client.recv(4096):
                pass
        client.close()
        say("Info : dropped 'gdb' connection")
        busy.release()

    while True:
        client, _ = listener.accept()
        if not busy.acquire(blocking=False):
            say("Error: rejected 'gdb' connection, no more connections allowed")
            client.close()
            continue
        threading.Thread(target=session, args=(client,), daemon=True).start()


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    args, mode = sys.argv[1:], os.environ.get("FAKE_MODE", "")
    if "--version" in args:
        say("Open On-Chip Debugger 0.12.0")
        return
    if log := os.environ.get("FAKE_LOG"):
        with open(log, "a") as file:
            file.write("\x1f".join(args) + "\n")
    commands = [args[i + 1] for i, arg in enumerate(args) if arg == "-c"]
    say("Open On-Chip Debugger 0.12.0")
    if mode == "no-probe":
        fail("Error: open failed")
    if mode == "hang":
        time.sleep(600)
    voltage = "0.01" if mode == "no-voltage" else "3.24"
    say(f"Info : Target voltage: {voltage}")
    if mode == "no-voltage":
        fail("Error: target voltage may be too low for reliable debugging",
             "Error: init mode failed (unable to connect to the target)")
    listener = port = None
    for command in commands:
        if match := re.fullmatch(r"gdb_port (\d+)", command):
            port = int(match[1])
        elif command == "init" and port is not None:
            listener = serve(port)
        elif command.startswith("echo "):
            say(command.removeprefix("echo "))
            time.sleep(float(os.environ.get("FAKE_DELAY", "0")))
        elif command.startswith("flash write_image") and mode == "protected":
            fail("Error: stm32x device protected", "Error: failed erasing sectors 0 to 3")
        elif command.startswith("verify_image") and mode == "mismatch":
            fail("Error: checksum mismatch - attempting binary compare")
        elif command == "shutdown":
            return
    if mode == "unplugged":
        # The real one keeps polling a lost probe, so never exit here.
        while True:
            say("Error: libusb_bulk_write error: LIBUSB_ERROR_NO_DEVICE")
            time.sleep(0.05)
    if device := os.environ.get("FAKE_DEVICE"):
        held = open(device)  # As OpenOCD holds the USB device of its probe.
    if mode == "crash":
        fail("Error: something unexpected")
    accept(listener, port)


if __name__ == "__main__":
    main()
