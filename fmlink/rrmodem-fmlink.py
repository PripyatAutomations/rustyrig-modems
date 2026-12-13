#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""RustyRig FMlink worker. FD4: 48 kHz mono S16LE; FD1: KISS AX.25.
FMlink upstream is MIT-licensed but remains a separate, optional install.
No radio device, simulator, network or PTT access. FD0 and FD5 unused on RX.
TX waveform generation lives in encode_ax25() for later host-gated FD5 use;
the running worker NEVER invokes it or requests PTT.
"""
import argparse
import os
import pathlib
import sys

# No implicit network access or runtime fetch. The operator installs the
# upstream checkout at an explicit location or uses a Python module path.
upstream = os.environ.get("RR_FMLINK_PATH", "/usr/share/rustyrig/fmlink")
if os.path.isdir(upstream):
    sys.path.insert(0, upstream)

try:
    import numpy as np
    import fmlink_audio as audio
    import fmlink_fec as fec
    import fmlink_kiss as kiss
    import fmlink_link as link
    import fmlink_radio as radio
    from modulate import MODULATORS
except ImportError as exc:
    sys.exit("rrmodem-fmlink: install FMlink upstream and numpy/scipy "
             "(set RR_FMLINK_PATH to the checkout): " + str(exc))

AUDIO_RATE = 48000
MAX_FRAME = min(1024, link.MAX_PAYLOAD_LEN)
MAX_SECONDS = 8
CHUNK = AUDIO_RATE // 4 * 2


def mode_params(mode_id, port):
    info = link.WAVEFORM_MODES[mode_id]
    if info["symbol_rate"] > audio.PORT_PROFILES[port]["max_symbol_rate"]:
        raise ValueError("FMlink waveform mode exceeds audio port passband")
    generators, k = fec.PRESETS[info["fec_preset"]]
    return info, generators, k


def encode_ax25(packet, mode_id=0, port="mic"):
    """Offline TX encoder; NO live FD5, no PTT, no hardware privileges.
    A reviewed host worker supervisor must explicitly arm future TX use.
    """
    if not isinstance(packet, bytes) or not packet or len(packet) > MAX_FRAME:
        raise ValueError("AX.25 packet length must be 1..1024")
    info, generators, k = mode_params(mode_id, port)
    frame = link.build_frame(packet, packet_type=link.PACKET_TYPE_AX25,
                             mode_id=mode_id)
    audio_frame = audio.frame_for_audio(frame)
    encoded = fec.encode_frame(audio_frame, generators, k, marker=link.AUDIO_MARKER)
    symbols = MODULATORS[info["modulation"]](encoded)
    samples = audio.modulate(symbols, info["symbol_rate"],
                             audio.carrier_for(port, info["symbol_rate"]))
    return audio.audio_to_pcm16(samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", type=int, nargs="?", default=0)
    parser.add_argument("rate", type=int, nargs="?", default=AUDIO_RATE)
    parser.add_argument("port", nargs="?", choices=("mic", "data"), default="mic")
    args = parser.parse_args()
    if args.rate != AUDIO_RATE or args.mode not in link.WAVEFORM_MODES:
        parser.error("requires native 48000 Hz capture and valid FMlink mode")
    try:
        info, generators, k = mode_params(args.mode, args.port)
    except ValueError as exc:
        parser.error(str(exc))

    def decoded(_samples, result):
        if result.get("status") != "ok":
            return
        header, payload = result.get("header"), result.get("payload")
        if not header or payload is None or header.get("packet_type") != link.PACKET_TYPE_AX25:
            return
        try:
            data = link.application_payload(header, payload)
        except ValueError:
            return
        if 0 < len(data) <= MAX_FRAME:
            # One packet at a time; never stringify opaque binary frames.
            os.write(1, kiss.encode(data, port=0, command=kiss.CMD_DATA))

    def attempts():
        return [(info["modulation"], info["symbol_rate"], True, generators, k)]
    detector = radio.BurstDetector(attempts, lambda rate: audio.carrier_for(args.port, rate),
                                  decoded, max_burst_s=MAX_SECONDS)
    carry = b""
    buffered = 0
    while True:
        try:
            data = os.read(4, CHUNK)
        except InterruptedError:
            continue
        if not data:
            break
        data = carry + data
        carry = data[len(data) & ~1:]
        data = data[:len(data) & ~1]
        if not data:
            continue
        detector.feed(np.frombuffer(data, dtype="<i2").astype(np.float64) / 32768.0)
        buffered += len(data) // 2
        if buffered >= AUDIO_RATE // 2:
            detector.step()
            buffered = 0
    if detector.buf.size:
        detector.step()


if __name__ == "__main__":
    main()
