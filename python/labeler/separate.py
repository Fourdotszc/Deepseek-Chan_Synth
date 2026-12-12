"""Take the music out of a recording: its vocals only, for cutting clean calls (run by server.py in .venv).

    .venv/Scripts/python.exe separate.py <recording> <out.wav> [model file name]

The recording (any format ffmpeg reads) is decoded to 44.1 kHz stereo, its vocals are separated with a
BS-Roformer model (audio-separator; the model file is downloaded into voice_data/.models the first time), and
written to <out.wav> as 44.1 kHz mono 16-bit, like the labeler's cache, so clips cut from it line up with the
original to the sample. Prints "STEP <what>" lines as it goes and "DONE <out.wav>" at the end.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODELS = HERE.parent.parent / "voice_data" / ".models"
DEFAULT_MODEL = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"     # BS-Roformer (viperx), vocals SDR ~12.9


def step(what: str) -> None:
    print(f"STEP {what}", flush=True)


def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    model = sys.argv[3] if len(sys.argv) > 3 else DEFAULT_MODEL
    MODELS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        step("decode")
        wav = d / "in.wav"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vn", "-ac", "2",
                        "-ar", "44100", "-c:a", "pcm_s16le", str(wav)], check=True)
        step("load model")
        from audio_separator.separator import Separator
        sep = Separator(output_dir=str(d), output_format="WAV", output_single_stem="Vocals",
                        model_file_dir=str(MODELS), log_level=30)
        sep.load_model(model_filename=model)
        step("separate")
        files = sep.separate(str(wav))
        vocals = [d / Path(f).name for f in files if "vocals" in Path(f).name.lower()]
        if not vocals:
            sys.exit(f"no vocals stem in {files}")
        step("write")
        tmp = out.with_suffix(".tmp.wav")
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(vocals[0]), "-ac", "1",
                        "-ar", "44100", "-c:a", "pcm_s16le", str(tmp)], check=True)
        shutil.move(str(tmp), str(out))
    print(f"DONE {out}", flush=True)


if __name__ == "__main__":
    main()
