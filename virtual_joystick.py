"""Keyboard virtual joystick for RosettaDrone.

Control packets are disabled unless --live is supplied, and all motion,
arming, takeoff, and landing require holding the Space deadman key.
"""

from __future__ import annotations

import argparse
import time

from pymavlink import mavutil

from gcs import input as controls
from gcs.rosetta_link import RosettaLink


def build_parser(description: str = __doc__) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--port", type=int, default=14550, help="UDP listen port")
    parser.add_argument("--rate", type=float, default=10.0, help="command rate in Hz")
    parser.add_argument("--horizontal", type=float, default=0.5, help="horizontal speed in m/s")
    parser.add_argument("--vertical", type=float, default=0.3, help="vertical speed in m/s")
    parser.add_argument("--yaw", type=float, default=45.0, help="yaw rate in degrees/s")
    parser.add_argument(
        "--gamepad-deadzone",
        type=float,
        default=0.15,
        help="ignore normalized gamepad input below this magnitude",
    )
    parser.add_argument(
        "--deadman-button",
        default="RB",
        help="gamepad button used as the deadman switch",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="enable velocity transmission; otherwise keyboard input is display-only",
    )
    parser.add_argument(
        "--takeoff-altitude",
        type=float,
        default=0.5,
        help="relative altitude target in meters for the takeoff key",
    )
    parser.add_argument(
        "--takeoff-key",
        default="t",
        help="key that arms and commands takeoff (requires holding the deadman)",
    )
    parser.add_argument(
        "--takeoff-button",
        default="A",
        help="gamepad button that arms and commands takeoff (requires holding the deadman)",
    )
    parser.add_argument(
        "--land-key",
        default="l",
        help="key that commands landing (requires holding the deadman)",
    )
    parser.add_argument(
        "--land-button",
        default="B",
        help="gamepad button that commands landing (requires holding the deadman)",
    )
    return parser


def parse_args() -> argparse.Namespace:
    return build_parser().parse_args()


def apply_deadzone(value: float, deadzone: float) -> float:
    """Remove stick drift while retaining the full normalized output range."""
    magnitude = abs(value)
    if magnitude <= deadzone:
        return 0.0
    return (magnitude - deadzone) / (1.0 - deadzone) * (1.0 if value > 0 else -1.0)


def combined_input(
    high_key: str,
    low_key: str,
    deadzone: float,
    *,
    high_game: str | None = None,
    low_game: str | None = None,
) -> float:
    """Combine digital keyboard input with deadzone-filtered gamepad input."""
    keyboard_value = controls.get_bipolar_ctrl(high_key, low_key)
    gamepad_value = controls.get_bipolar_ctrl(high_game=high_game, low_game=low_game)
    return max(-1.0, min(1.0, keyboard_value + apply_deadzone(gamepad_value, deadzone)))


def motion_inputs(deadzone: float) -> tuple[float, float, float, float]:
    """Return normalized forward, right, up, and clockwise-yaw inputs.

    Keyboard and gamepad values are combined and clamped by get_bipolar_ctrl.
    LY, RX, and RY are mapped to the observed controller orientation. Keyboard
    directions remain independent of the gamepad axis directions.
    """
    forward = combined_input("w", "s", deadzone, high_game="LY")
    right = combined_input("d", "a", deadzone, high_game="LX")
    up = combined_input("r", "f", deadzone, high_game="RY")
    yaw = combined_input("e", "q", deadzone, high_game="RX")
    return forward, right, up, yaw


def send_neutral_burst(link: RosettaLink, count: int = 6) -> None:
    for _ in range(count):
        link.send_neutral()
        time.sleep(0.05)


def run(args: argparse.Namespace, display=None) -> int:
    if args.rate < 5 or args.rate > 20:
        raise SystemExit("--rate must be between 5 and 20 Hz")
    if not 0 < args.horizontal <= 1.0:
        raise SystemExit("--horizontal must be greater than 0 and no more than 1.0 m/s")
    if not 0 < args.vertical <= 0.5:
        raise SystemExit("--vertical must be greater than 0 and no more than 0.5 m/s")
    if not 0 < args.yaw <= 75:
        raise SystemExit("--yaw must be greater than 0 and no more than 75 degrees/s")
    if not 0 <= args.gamepad_deadzone < 1:
        raise SystemExit("--gamepad-deadzone must be at least 0 and less than 1")
    if not 0 < args.takeoff_altitude <= 3.0:
        raise SystemExit("--takeoff-altitude must be greater than 0 and no more than 3.0 m")

    print("Waiting for RosettaDrone telemetry on UDP", args.port, "...")
    link = RosettaLink(args.port)
    try:
        heartbeat = link.wait_for_vehicle(15.0)
    except TimeoutError as exc:
        if display is not None:
            display.close()
        link.close()
        print(f"NO LINK: {exc}")
        return 1

    print(
        "LINK UP: system",
        heartbeat.get_srcSystem(),
        "component",
        heartbeat.get_srcComponent(),
    )
    print("Keyboard: hold SPACE; W/S forward/back, A/D left/right,")
    print("          R/F up/down, Q/E yaw left/right, ESC exits.")
    print(
        f"Gamepad: hold {args.deadman_button}; left stick translates, "
        "right stick controls yaw/elevation."
    )
    print(
        f"          Hold a deadman + keyboard {args.takeoff_key.upper()} or gamepad "
        f"{args.takeoff_button} to ARM+TAKEOFF to {args.takeoff_altitude:.2f} m."
    )
    print(
        f"          Hold a deadman + keyboard {args.land_key.upper()} or gamepad "
        f"{args.land_button} to LAND."
    )
    print("Mode:", "LIVE bounded velocity control" if args.live else "DRY RUN (no velocity packets)")

    period = 1.0 / args.rate
    next_tick = time.monotonic()
    last_heartbeat = 0.0
    was_active = False
    ever_active = False
    pending_takeoff_at: float | None = None

    try:
        while not controls.is_pressed("Key.esc"):
            now = time.monotonic()
            incoming = link.receive()
            if incoming is not None and incoming.get_type() == "COMMAND_ACK":
                result_entry = mavutil.mavlink.enums["MAV_RESULT"].get(incoming.result)
                result_name = result_entry.name if result_entry else incoming.result
                command_entry = mavutil.mavlink.enums["MAV_CMD"].get(incoming.command)
                command_name = command_entry.name if command_entry else incoming.command
                print(f"\nCOMMAND_ACK: command={command_name} result={result_name}")
            if now - last_heartbeat >= 1.0:
                link.send_heartbeat()
                last_heartbeat = now

            deadman = controls.is_pressed("Key.space") or controls.is_pressed(args.deadman_button)
            forward_input, right_input, up_input, yaw_input = motion_inputs(args.gamepad_deadzone)
            forward = forward_input * args.horizontal
            right = right_input * args.horizontal
            up = up_input * args.vertical
            yaw = yaw_input * args.yaw
            active = args.live and deadman
            # Always drain these edges so a press while inactive cannot fire
            # once the deadman key is held on a later loop iteration.
            takeoff_key_pressed = controls.rising_edge(args.takeoff_key)
            takeoff_button_pressed = controls.rising_edge(args.takeoff_button)
            takeoff_pressed = takeoff_key_pressed or takeoff_button_pressed
            land_key_pressed = controls.rising_edge(args.land_key)
            land_button_pressed = controls.rising_edge(args.land_button)
            land_pressed = land_key_pressed or land_button_pressed

            if active and takeoff_pressed:
                print(f"\nARM + TAKEOFF commanded (target {args.takeoff_altitude:.2f} m)")
                link.arm()
                pending_takeoff_at = now + 1.0
            if active and land_pressed:
                print("\nLAND commanded")
                link.land()
                pending_takeoff_at = None

            if pending_takeoff_at is not None and now >= pending_takeoff_at:
                link.takeoff(args.takeoff_altitude)
                pending_takeoff_at = None

            if active:
                link.send_body_velocity(forward, right, up, yaw)
                ever_active = True
            elif was_active:
                send_neutral_burst(link)

            state = "ACTIVE" if active else ("ARMED BY --live; HOLD DEADMAN" if args.live else "DRY RUN")
            control_status = (
                f"{state}  F:{forward:+.2f} R:{right:+.2f} "
                f"U:{up:+.2f} Y:{yaw:+.1f}"
            )
            print(
                f"\r{state:<26} fwd={forward:+.2f} right={right:+.2f} "
                f"up={up:+.2f} yaw={yaw:+.1f}   ",
                end="",
                flush=True,
            )
            if display is not None and not display.show(control_status):
                break
            was_active = active
            next_tick += period
            time.sleep(max(0.0, next_tick - time.monotonic()))
    except KeyboardInterrupt:
        pass
    finally:
        if ever_active:
            send_neutral_burst(link)
        if display is not None:
            display.close()
        link.close()
        print("\nStopped; neutral velocity sent." if ever_active else "\nStopped; no motion was transmitted.")
    return 0


def main() -> int:
    return run(parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
