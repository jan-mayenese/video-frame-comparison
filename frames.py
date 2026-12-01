from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import re

import av
from av.video.reformatter import Interpolation
from PIL import Image


@dataclass(frozen=True)
class Capture:
    title: str
    image: Image.Image | None = None
    error: str = ""


def parse_timestamp(value: str) -> int:
    """Parse a playback position as integer milliseconds."""
    match = re.fullmatch(r"([0-9]+):([0-5][0-9]):([0-5][0-9])(?:\.([0-9]{1,3}))?", value.strip())
    if not match:
        raise ValueError("Use HH:MM:SS.mmm, for example 00:01:14.883.")
    hours, minutes, seconds, milliseconds = match.groups()
    result = ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000
    return result + int((milliseconds or "").ljust(3, "0"))


def format_timestamp(milliseconds: int) -> str:
    seconds, milliseconds = divmod(milliseconds, 1000)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}.{milliseconds:03}"


def read_title(path: Path) -> str:
    try:
        with av.open(str(path)) as source:
            return video_title(source, path)
    except (av.FFmpegError, OSError):
        return path.stem


def video_title(source: av.container.InputContainer, path: Path) -> str:
    for key, value in source.metadata.items():
        if key.casefold() == "title" and value.strip():
            return " ".join(value.split())
    return path.stem


def frame_at(source: av.container.InputContainer, stream: av.video.stream.VideoStream,
             target: Fraction) -> av.VideoFrame | None:
    previous = None
    for frame in source.decode(stream):
        if frame.pts is None:
            continue
        position = frame.pts * Fraction(frame.time_base)
        if position > target:
            return previous
        if position == target:
            return frame
        previous = frame

    if previous is not None and previous.duration:
        end = (previous.pts + previous.duration) * Fraction(previous.time_base)
        if target >= end:
            return None
    return previous


def capture_frame(path: Path, milliseconds: int) -> Capture:
    title = path.stem
    try:
        # Some containers cannot seek, or seek past the requested presentation time.
        # In that case reopen at the beginning and decode forward.
        for seek in ((True, False) if milliseconds else (False,)):
            with av.open(str(path)) as source:
                title = video_title(source, path)
                stream = next((video for video in source.streams.video
                               if not video.disposition & video.disposition.attached_pic), None)
                if stream is None:
                    return Capture(title, error="This file has no video track.")

                stream.thread_count = 2
                time_base = Fraction(stream.time_base)
                start = (stream.start_time or 0) * time_base
                origin = (Fraction(source.start_time, av.time_base)
                          if source.start_time is not None else start)
                target = origin + Fraction(milliseconds, 1000)
                if target < start and stream.start_time is not None:
                    return Capture(title, error="The video track starts after this timestamp.")
                if stream.duration and target >= start + stream.duration * time_base:
                    return Capture(title, error="This timestamp is past the end of the video track.")
                if source.duration and milliseconds * 1000 >= source.duration:
                    return Capture(title, error="This timestamp is past the end of the video.")

                if seek:
                    try:
                        source.seek(target // time_base, stream=stream, backward=True)
                    except av.FFmpegError:
                        continue

                frame = frame_at(source, stream, target)
                if frame is not None:
                    # Interpolate subsampled chroma at full horizontal resolution
                    # before converting to RGB, with accurate rounding.
                    image = frame.to_image(
                        src_color_range=frame.color_range,
                        interpolation=(Interpolation.LANCZOS | Interpolation.FULL_CHR_H_INT
                                       | Interpolation.ACCURATE_RND),
                        threads=2,
                    )
                    aspect = stream.sample_aspect_ratio
                    if aspect and aspect != 1:
                        image = image.resize((max(1, round(image.width * Fraction(aspect))), image.height),
                                             Image.Resampling.BICUBIC)
                    if frame.rotation:
                        image = image.rotate(frame.rotation, resample=Image.Resampling.BICUBIC,
                                             expand=True)
                    return Capture(title, image)

        return Capture(title, error="No video frame covers this timestamp.")
    except (av.FFmpegError, OSError) as error:
        detail = getattr(error, "strerror", None) or str(error)
        return Capture(title, error=f"Could not read this video. {detail}")
