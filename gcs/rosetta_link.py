"""Small, reusable MAVLink link for RosettaDrone ground-station scripts."""

from __future__ import annotations

import time

from pymavlink import mavutil


class RosettaLink:
    """Receive RosettaDrone telemetry and send bounded velocity setpoints."""

    def __init__(self, port: int = 14550) -> None:
        self.connection = mavutil.mavlink_connection(
            f"udpin:0.0.0.0:{port}",
            source_system=255,
            source_component=mavutil.mavlink.MAV_COMP_ID_MISSIONPLANNER,
        )
        self.target_system = 1
        self.target_component = 1
        self._started_at = time.monotonic()

    def close(self) -> None:
        self.connection.close()

    def receive(self, timeout: float = 0.0):
        return self.connection.recv_match(blocking=timeout > 0, timeout=timeout or None)

    def wait_for_vehicle(self, timeout: float = 10.0):
        heartbeat = self.connection.wait_heartbeat(timeout=timeout)
        if heartbeat is None:
            raise TimeoutError(f"No RosettaDrone heartbeat received within {timeout:g} seconds")
        self.target_system = heartbeat.get_srcSystem()
        self.target_component = heartbeat.get_srcComponent()
        return heartbeat

    def send_heartbeat(self) -> None:
        self.connection.mav.heartbeat_send(
            mavutil.mavlink.MAV_TYPE_GCS,
            mavutil.mavlink.MAV_AUTOPILOT_INVALID,
            0,
            0,
            mavutil.mavlink.MAV_STATE_ACTIVE,
            3,
        )

    def send_body_velocity(
        self,
        forward: float,
        right: float,
        up: float,
        yaw_rate_deg: float,
    ) -> None:
        """Send body-frame velocity in m/s and yaw rate in degrees/second.

        RosettaDrone's velocity bridge treats positive Z as upward, despite the
        MAV_FRAME_BODY_NED name, so ``up`` is passed through as positive here.
        """
        mask = (
            mavutil.mavlink.POSITION_TARGET_TYPEMASK_X_IGNORE
            | mavutil.mavlink.POSITION_TARGET_TYPEMASK_Y_IGNORE
            | mavutil.mavlink.POSITION_TARGET_TYPEMASK_Z_IGNORE
            | mavutil.mavlink.POSITION_TARGET_TYPEMASK_AX_IGNORE
            | mavutil.mavlink.POSITION_TARGET_TYPEMASK_AY_IGNORE
            | mavutil.mavlink.POSITION_TARGET_TYPEMASK_AZ_IGNORE
            | mavutil.mavlink.POSITION_TARGET_TYPEMASK_YAW_IGNORE
        )
        elapsed_ms = int((time.monotonic() - self._started_at) * 1000) & 0xFFFFFFFF
        self.connection.mav.set_position_target_local_ned_send(
            elapsed_ms,
            self.target_system,
            self.target_component,
            mavutil.mavlink.MAV_FRAME_BODY_NED,
            mask,
            0.0,
            0.0,
            0.0,
            float(forward),
            float(right),
            float(up),
            0.0,
            0.0,
            0.0,
            0.0,
            float(yaw_rate_deg) * 3.141592653589793 / 180.0,
        )

    def send_neutral(self) -> None:
        self.send_body_velocity(0.0, 0.0, 0.0, 0.0)

    def arm(self) -> None:
        """Send MAV_CMD_COMPONENT_ARM_DISARM with param1=1 (arm)."""
        self.connection.mav.command_long_send(
            self.target_system,
            self.target_component,
            mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
            0,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
        )

    def takeoff(self, altitude_m: float) -> None:
        """Send MAV_CMD_NAV_TAKEOFF to the given relative altitude in meters."""
        self.connection.mav.command_long_send(
            self.target_system,
            self.target_component,
            mavutil.mavlink.MAV_CMD_NAV_TAKEOFF,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            float(altitude_m),
        )

    def land(self) -> None:
        """Send MAV_CMD_NAV_LAND at the current position."""
        self.connection.mav.command_long_send(
            self.target_system,
            self.target_component,
            mavutil.mavlink.MAV_CMD_NAV_LAND,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
        )
