#!/usr/bin/env python3
"""Offline FT4 pack/encode/waveform/decode interoperability smoke test.

Uses the pinned MIT-licensed ft8_lib, not a rig, PTT or TX output.
"""
import pathlib
import subprocess
import sys
import tempfile
import wave


def main() -> int:
    upstream = pathlib.Path(sys.argv[1]).resolve()
    generator = upstream / "gen_ft8"
    decoder = upstream / "decode_ft8"
    message = "CQ K1ABC FN42"
    with tempfile.TemporaryDirectory(prefix="rr-ft4-") as temporary:
        wav = pathlib.Path(temporary) / "ft4.wav"
        subprocess.run(
            [str(generator), message, str(wav), "1000", "-ft4"],
            check=True, capture_output=True, text=True, timeout=30,
        )
        # The pinned demo generator centers 105 FT4 symbols in 7.5 s:
        # about 1.23 s of leading silence, outside its own decoder's
        # -10..19 symbol sync search (48 ms per symbol). Real FT4 starts
        # near 0.5 s. Shift the complete waveform, not its tone content.
        with wave.open(str(wav), "rb") as source:
            params = source.getparams()
            pcm = source.readframes(params.nframes)
        assert params.nchannels == 1 and params.sampwidth == 2
        symbol_frames = round(params.framerate * 0.048)
        lead = (params.nframes - 105 * symbol_frames) // 2
        shift = lead - round(params.framerate * 0.5)
        assert shift > 0 and not any(pcm[:shift * params.sampwidth])
        byte_shift = shift * params.sampwidth
        with wave.open(str(wav), "wb") as target:
            target.setparams(params)
            target.writeframes(pcm[byte_shift:] + bytes(byte_shift))
        decoded = subprocess.run(
            [str(decoder), "-ft4", str(wav)],
            check=True, capture_output=True, text=True, timeout=45,
        )
        if message not in decoded.stdout:
            print(decoded.stdout, file=sys.stderr)
            print(decoded.stderr, file=sys.stderr)
            raise AssertionError("FT4 offline round trip lost the message")
    print("PASS: FT4 payload -> tones -> WAV -> decoder (RX only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
