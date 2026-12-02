"""RosettaDrone teleoperation example with an H.264/RTP camera window."""

from __future__ import annotations

import virtual_joystick

from gcs.video import RtpCameraFeed


def parse_args():
    parser = virtual_joystick.build_parser(__doc__)
    parser.add_argument("--video-port", type=int, default=5600, help="RTP/H.264 video UDP port")
    parser.add_argument(
        "--video-window",
        default="RosettaDrone Camera",
        help="camera window title",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not 1 <= args.video_port <= 65535:
        raise SystemExit("--video-port must be between 1 and 65535")

    video = RtpCameraFeed(args.video_port, args.video_window)
    video.start()
    print(f"Camera: waiting for RosettaDrone RTP/H.264 on UDP {args.video_port}")
    return virtual_joystick.run(args, display=video)


if __name__ == "__main__":
    raise SystemExit(main())
