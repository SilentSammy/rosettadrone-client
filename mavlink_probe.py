"""Safe RosettaDrone MAVLink connectivity probe.

Listens for RosettaDrone telemetry and sends only a standard GCS heartbeat.
It never sends arm, takeoff, mode-change, or motion commands.
"""

from __future__ import annotations

import argparse
import collections
import time

from pymavlink import mavutil


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=14550, help="UDP listen port")
    parser.add_argument("--duration", type=float, default=30.0, help="seconds to listen")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    link = mavutil.mavlink_connection(
        f"udpin:0.0.0.0:{args.port}",
        source_system=255,
        source_component=mavutil.mavlink.MAV_COMP_ID_MISSIONPLANNER,
    )

    print(f"Listening on UDP 0.0.0.0:{args.port} for {args.duration:g} seconds...")
    print("RosettaDrone should target this computer's Wi-Fi IP on the same port.")

    counts: collections.Counter[str] = collections.Counter()
    first_seen: set[str] = set()
    first_message_at: float | None = None
    last_heartbeat_sent = 0.0
    deadline = time.monotonic() + args.duration

    try:
        while time.monotonic() < deadline:
            now = time.monotonic()
            if first_message_at is not None and now - last_heartbeat_sent >= 1.0:
                link.mav.heartbeat_send(
                    mavutil.mavlink.MAV_TYPE_GCS,
                    mavutil.mavlink.MAV_AUTOPILOT_INVALID,
                    0,
                    0,
                    mavutil.mavlink.MAV_STATE_ACTIVE,
                    3,
                )
                last_heartbeat_sent = now

            message = link.recv_match(blocking=True, timeout=0.25)
            if message is None or message.get_type() == "BAD_DATA":
                continue

            if first_message_at is None:
                first_message_at = time.monotonic()
                print(
                    "LINK UP: received MAVLink "
                    f"from system {message.get_srcSystem()}, "
                    f"component {message.get_srcComponent()}"
                )

            message_type = message.get_type()
            counts[message_type] += 1
            if message_type not in first_seen:
                first_seen.add(message_type)
                print(f"  first {message_type}: {message}")
    except KeyboardInterrupt:
        print("\nStopped by user.")
    finally:
        link.close()

    if not counts:
        print("NO LINK: no valid MAVLink packets received.")
        return 1

    total = sum(counts.values())
    summary = ", ".join(f"{name}={count}" for name, count in counts.most_common())
    print(f"PASS: received {total} valid messages ({summary})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
