"""Convert browser recordings (webm/ogg/mp3/...) to 16-bit mono WAV with ffmpeg."""
import logging
import shutil
import subprocess

log = logging.getLogger(__name__)


def convert_to_wav(src: str, dst: str, ffmpeg: str = "ffmpeg") -> bool:
    exe = shutil.which(ffmpeg) or ffmpeg
    try:
        subprocess.run([exe, "-y", "-loglevel", "error", "-i", src,
                        "-acodec", "pcm_s16le", "-ar", "22050", "-ac", "1", dst],
                       check=True, timeout=120)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired) as exc:
        log.error("ffmpeg conversion failed: %s", exc)
        return False
