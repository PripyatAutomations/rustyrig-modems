#!/usr/bin/env python3
"""FMlink external upstream PHY: hardware-free AX.25 -> PCM -> KISS RX.
Requires RR_FMLINK_PATH to point at the pinned optional MIT checkout.
"""
import importlib.util
from importlib.machinery import SourceFileLoader
import os
from pathlib import Path
import subprocess
import sys
sys.path.insert(0, os.environ["RR_FMLINK_PATH"])
import numpy as np
import fmlink_audio as audio
import fmlink_fec as fec
import fmlink_kiss as kiss
import fmlink_link as link
import fmlink_radio as radio

worker = Path(sys.argv[1]).resolve()
spec = importlib.util.spec_from_loader("rustyrig_fmlink", SourceFileLoader("rustyrig_fmlink", str(worker)))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
frame = kiss.ax25_ui_frame("N0CALL", "CQ", b"RR FMLINK RX TEST")
assert len(frame) <= mod.MAX_FRAME
for bad in (b"", b"x" * (mod.MAX_FRAME + 1)):
    try:
        mod.encode_ax25(bad)
        raise AssertionError("unexpected TX encoder acceptance")
    except ValueError:
        pass

for mode in (0, 1, 2, 3):
    pcm = mod.encode_ax25(frame, mode)
    assert len(pcm) > 48000 and len(pcm) % 2 == 0
    info, generators, k = mod.mode_params(mode, "mic")
    samples = np.frombuffer(pcm, dtype="<i2").astype(float) / 32768.0
    out = radio.decode_burst(samples, info["modulation"],
                             info["symbol_rate"], True, generators, k,
                             audio.carrier_for("mic", info["symbol_rate"]))
    assert out["status"] == "ok", (mode, out["status"], out["quality"])
    assert out["header"]["packet_type"] == link.PACKET_TYPE_AX25
    assert link.application_payload(out["header"], out["payload"]) == frame

# Only real native 48 kHz input; no silent 16k upsampling.
env = dict(os.environ, RR_FMLINK_PATH=os.environ["RR_FMLINK_PATH"])
for args in (["0", "16000"], ["4", "48000"], ["5", "48000"]):
    p = subprocess.run([sys.executable, str(worker), *args],
                       env=env, capture_output=True, timeout=8)
    assert p.returncode != 0, (args, p.stderr)

# FD4 binary PCM in / FD1 binary KISS out, with intentionally odd chunks.
pcm = mod.encode_ax25(frame, 3) + bytes(2 * mod.AUDIO_RATE)
read_fd, write_fd = os.pipe()
def bind_fd4():
    if read_fd != 4:
        os.dup2(read_fd, 4)
proc = subprocess.Popen([sys.executable, str(worker), "3", "48000", "mic"],
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, env=env, close_fds=False,
                        preexec_fn=bind_fd4)
os.close(read_fd)
try:
    for i in range(0, len(pcm), 7731):
        os.write(write_fd, pcm[i:i+7731])
    os.close(write_fd)
    out, err = proc.communicate(timeout=35)
    assert proc.returncode == 0, err.decode(errors="replace")
    packets = kiss.Decoder().feed(out)
    assert len(packets) == 1 and packets[0] == (0, kiss.CMD_DATA, frame), (packets, len(out), err[-400:])
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
print("PASS: FMlink 48k BPSK/QPSK FEC RX, KISS bytes, invalid modes denied, offline TX encoding")
