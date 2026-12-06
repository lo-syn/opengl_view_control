"""Print OSC messages from handlers.osc (strings, integers, floats, or no args).

Run: python helpers\\osc_monitor.py
Stop any other receiver using the handler's port before starting this monitor.
Press Ctrl+C to stop.
"""

import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from handlers.osc import OSC_HOST, OSC_PORT, decode_message


def main() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        try:
            receiver.bind((OSC_HOST, OSC_PORT))
        except OSError as error:
            raise SystemExit(
                f"Cannot listen on {OSC_HOST}:{OSC_PORT}: {error}"
            ) from error
        receiver.settimeout(0.5)
        print(f"Listening for OSC on {OSC_HOST}:{OSC_PORT} (Ctrl+C to stop)",
              flush=True)
        try:
            while True:
                try:
                    packet, sender = receiver.recvfrom(65535)
                except socket.timeout:
                    continue
                try:
                    address, arguments = decode_message(packet)
                except ValueError as error:
                    print(f"{sender[0]}:{sender[1]} Invalid OSC: {error}",
                          file=sys.stderr, flush=True)
                    continue
                print(address, *(repr(value) for value in arguments), flush=True)
        except KeyboardInterrupt:
            print("\nOSC monitor stopped.", flush=True)


if __name__ == "__main__":
    main()