"""Print OSC messages from handlers.osc (strings, integers, floats, or no args).

Run: python helpers\\osc_monitor.py
Stop any other receiver using the handler's port before starting this monitor.
Press Ctrl+C to stop.
"""

import socket
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from handlers.osc import OSC_HOST, OSC_PORT


def read_string(packet: bytes, offset: int) -> tuple[str, int]:
    end = packet.find(b"\0", offset)
    if end == -1:
        raise ValueError("Unterminated OSC string")
    next_offset = (end + 4) & ~3
    if next_offset > len(packet) or any(packet[end:next_offset]):
        raise ValueError("Invalid OSC string padding")
    return packet[offset:end].decode("utf-8"), next_offset


def decode_message(packet: bytes) -> tuple[str, list[str | int | float]]:
    address, offset = read_string(packet, 0)
    if not address.startswith("/"):
        raise ValueError("Expected an OSC message address starting with '/'")
    tags, offset = read_string(packet, offset)
    if not tags.startswith(","):
        raise ValueError("Missing OSC type tag prefix")

    arguments: list[str | int | float] = []
    for tag in tags[1:]:
        if tag == "s":
            value, offset = read_string(packet, offset)
            arguments.append(value)
        elif tag in ("i", "f"):
            if offset + 4 > len(packet):
                raise ValueError("Truncated OSC numeric argument")
            arguments.append(struct.unpack_from(">" + tag, packet, offset)[0])
            offset += 4
        else:
            raise ValueError(f"Unsupported OSC type tag: {tag!r}")
    if offset != len(packet):
        raise ValueError("Unexpected trailing OSC data")
    return address, arguments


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