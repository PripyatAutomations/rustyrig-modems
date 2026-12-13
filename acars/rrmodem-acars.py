#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""RX-only acarsdec subprocess adapter.
FD4: 48 kHz mono S16LE PCM; FD1: bounded JSON acars.decode records.
External acarsdec (GPL-2-only) supplies actual ACARS demodulation.
No SDR input, hardware device, network output, TX PCM, rig or PTT access.
"""
import json
import os
import shutil
import subprocess
import sys
import threading

RATE = 48000
MAX_TEXT = 384
CHUNK = 16384


def publish(line):
    message = line.decode("utf-8", errors="replace").strip()
    if not message:
        return
    message = message[:MAX_TEXT]
    record = json.dumps({"type": "acars.decode", "mode": "ACARS",
                         "text": message}, ensure_ascii=True)
    sys.stdout.write(record + "\n")
    sys.stdout.flush()


def lines_from_fd(fd):
    """Bound each line; an external decoder must not grow our memory."""
    buf = bytearray()
    overflow = False
    while True:
        chunk = os.read(fd, 4096)
        if not chunk:
            break
        for byte in chunk:
            if byte == 10:
                if buf and not overflow:
                    publish(bytes(buf))
                buf.clear()
                overflow = False
            elif not overflow:
                if len(buf) < MAX_TEXT:
                    buf.append(byte)
                else:
                    overflow = True
                    buf.clear()
    if buf and not overflow:
        publish(bytes(buf))


def stream_pcm(destination):
    try:
        while True:
            pcm = os.read(4, CHUNK)
            if not pcm:
                break
            # Raw capture is already native 48k PCM; no resampling, no
            # artificially invented high-bandwidth samples.
            while pcm:
                count = os.write(destination.fileno(), pcm)
                pcm = pcm[count:]
    except (BrokenPipeError, OSError):
        pass
    finally:
        try:
            destination.close()
        except OSError:
            pass


def main():
    if len(sys.argv) != 2 or sys.argv[1] != "48000":
        sys.exit("Usage: rrmodem-acars 48000 (native 48k RX only)")
    executable = shutil.which("acarsdec")
    if not executable:
        sys.exit("rrmodem-acars: install external acarsdec with libsndfile input")
    # All arguments are fixed: disable acarsdec's SDR/network/device
    # backends. Only the inherited PCM pipe can supply radio samples.
    cmd = [executable, "-e", "-m", "4",
           "--sndfile", "file=/dev/stdin,subtype=0x02",
           "--output", "oneline:file"]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, bufsize=0, close_fds=True)
    producer = threading.Thread(target=stream_pcm, args=(proc.stdin,), daemon=True)
    producer.start()
    try:
        lines_from_fd(proc.stdout.fileno())
        producer.join(timeout=2)
        return proc.wait(timeout=3)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    sys.exit(main())
