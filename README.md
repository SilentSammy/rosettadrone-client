# RosettaDrone Android bridge and Python client

This package contains an Android RosettaDrone build and small Python ground-station examples for MAVLink telemetry, keyboard/gamepad teleoperation, and RTP/H.264 video reception.

## Contents

- `apk/releases/RosettaDrone-5.2.0-debug-TRANSCODE-IDR.apk` — installable Android application.
- `mavlink_probe.py` — safe telemetry connectivity test.
- `video_probe.py` — checks for incoming RTP packets without decoding video.
- `virtual_joystick.py` — keyboard/gamepad teleoperation without video.
- `teleop_video.py` — teleoperation with an RTP/H.264 camera window.
- `gcs/` — reusable MAVLink, input, and video helpers.

## Safety

Test with the aircraft unarmed and propellers removed until telemetry, control directions, deadman behavior, and command limits have been verified. Keep the manufacturer's controller available and use a clear operating area. Network control can be delayed or interrupted.

`virtual_joystick.py` and `teleop_video.py` do not transmit motion commands unless `--live` is supplied. A deadman control must also be held before motion, takeoff, or landing commands are sent.

## Android setup

1. Install `apk/releases/RosettaDrone-5.2.0-debug-TRANSCODE-IDR.apk` on the Android device.
2. Connect the Android device to a supported DJI controller and open RosettaDrone.
3. Put the Android device and ground-station computer on the same network.
4. In RosettaDrone Settings, enable **Use external device for GCS**.
5. Set **Host 1** to the ground-station computer's network address and **Port 1** to `14550`.
6. For video, enable **Video feed** and use UDP port `5600`. If using a separate video address, set it to the same ground-station address.
7. Return to RosettaDrone's main flight screen after changing settings.

The Android device normally requires internet access the first time the DJI SDK registers after installation.

## Python setup

### Windows (PowerShell)

Open PowerShell in this directory:

```powershell
py -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### Linux

Open a terminal in this directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Connectivity tests

Test MAVLink telemetry:

```powershell
python .\mavlink_probe.py --duration 30
```

```bash
python mavlink_probe.py --duration 30
```

Test for RTP traffic on UDP port 5600:

```powershell
python .\video_probe.py --duration 15
```

```bash
python video_probe.py --duration 15
```

Only one program can listen on a given UDP port at a time. Close `video_probe.py` before starting the video client.

## Teleoperation

Preview controls without transmitting motion commands:

```powershell
python .\virtual_joystick.py
```

```bash
python virtual_joystick.py
```

Enable live control:

```powershell
python .\virtual_joystick.py --live
```

```bash
python virtual_joystick.py --live
```

Enable live control with video:

```powershell
python .\teleop_video.py --live
```

```bash
python teleop_video.py --live
```

Keyboard controls:

- Hold `Space` as the deadman control.
- `W/S`: forward/backward.
- `A/D`: left/right.
- `R/F`: up/down.
- `Q/E`: yaw left/right.
- Hold the deadman and press `T` to arm and take off.
- Hold the deadman and press `L` to land.
- `Esc`: exit and send neutral velocity.

Default gamepad controls:

- Hold `RB` as the deadman control.
- Left stick: horizontal translation.
- Right stick: yaw and elevation.
- Hold the deadman and press `A` to arm and take off.
- Hold the deadman and press `B` to land.

Use `--help` to list configurable ports, speeds, deadzone, buttons, and takeoff altitude.

## Licensing and source

RosettaDrone is distributed under the BSD 3-Clause License; see `LICENSE-ROSETTADRONE` in this package. Upstream source is available from the [RosettaDrone repository](https://github.com/RosettaDrone/rosettadrone).

The Python client files in this package are examples and should be reviewed and tested before real flight.
