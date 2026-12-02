"""Check whether RosettaDrone is sending RTP packets to the ground station."""

from __future__ import annotations

import argparse
import socket
import time


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5600, help="video UDP port")
    parser.add_argument("--duration", type=float, default=10.0, help="seconds to listen")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not 1 <= args.port <= 65535:
        raise SystemExit("--port must be between 1 and 65535")
    if args.duration <= 0:
        raise SystemExit("--duration must be greater than zero")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2_000_000)
    try:
        sock.bind(("0.0.0.0", args.port))
    except OSError as exc:
        sock.close()
        print(
            f"Cannot listen on UDP {args.port}: {exc}\n"
            "Close teleop_video.py or any other video receiver, then retry."
        )
        return 1

    sock.settimeout(0.25)
    deadline = time.monotonic() + args.duration
    next_report = time.monotonic() + 1.0
    packets = 0
    rtp_packets = 0
    byte_count = 0
    sources: set[tuple[str, int]] = set()
    payload_types: set[int] = set()

    print(f"Listening on UDP {args.port} for {args.duration:g} seconds...")
    try:
        while time.monotonic() < deadline:
            try:
                data, source = sock.recvfrom(65535)
            except socket.timeout:
                data = b""
            if data:
                packets += 1
                byte_count += len(data)
                sources.add(source)
                if len(data) >= 12 and data[0] >> 6 == 2:
                    rtp_packets += 1
                    payload_types.add(data[1] & 0x7F)
            if time.monotonic() >= next_report:
                print(f"  packets={packets} RTP={rtp_packets} bytes={byte_count}")
                next_report += 1.0
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()

    if packets == 0:
        print(
            "NO VIDEO TRAFFIC: no UDP packets arrived. Check RosettaDrone's video "
            "address/port, enable Video feed, return to its main screen, and restart "
            "the app after changing video settings."
        )
        return 2

    print(
        f"VIDEO TRAFFIC FOUND: packets={packets}, RTP={rtp_packets}, bytes={byte_count}, "
        f"payload_types={sorted(payload_types)}, sources={sorted(sources)}"
    )
    if rtp_packets == 0 or 96 not in payload_types:
        print("Traffic arrived, but it was not RosettaDrone's expected RTP payload type 96.")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
