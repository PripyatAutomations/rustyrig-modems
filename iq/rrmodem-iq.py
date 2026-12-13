#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""External HFDL and VDL2 receive workers.
FD6: native interleaved CS16 IQ, FD1: bounded JSONL records.
Never opens a receiver, radio, network socket, or PTT.
argv: hfdl|vdl2 <rate_hz> <center_hz> <channel_hz>[,...]
"""
import json
import os
import shutil
import subprocess
import sys
import threading

MAX_LINE = 32768
MAX_CHANNELS = 16


def freq(value, low, high):
    if not value.isascii() or not value.isdecimal() or len(value) > 10:
        raise ValueError("frequency must be integer Hz")
    number = int(value)
    if not low <= number <= high:
        raise ValueError("frequency out of band")
    return number


def command_for(protocol, rate_s, center_s, channels_s):
    if protocol not in ("hfdl", "vdl2"):
        raise ValueError("unsupported IQ decoder")
    if not rate_s.isascii() or not rate_s.isdecimal() or len(rate_s) > 8:
        raise ValueError("invalid sample rate")
    rate = int(rate_s)
    if protocol == "vdl2":
        if rate % 105000 or not 105000 <= rate <= 4200000:
            raise ValueError("VDL2 requires 105000 x oversample")
        low, high = 118000000, 138000000
    else:
        if rate not in (12000, 48000, 96000, 192000, 250000, 500000):
            raise ValueError("unsupported native HFDL sample rate")
        low, high = 2000000, 30000000
    center = freq(center_s, low, high)
    values = channels_s.split(",")
    if not 1 <= len(values) <= MAX_CHANNELS:
        raise ValueError("one to sixteen channels required")
    channels = [freq(v, low, high) for v in values]
    if len(set(channels)) != len(channels):
        raise ValueError("duplicate channel")
    if any(abs(ch - center) * 10 > rate * 4 for ch in channels):
        raise ValueError("channel exceeds IQ bandwidth")
    if protocol == "hfdl":
        return ["dumphfdl", "--iq-file", "-", "--sample-rate", str(rate),
                "--sample-format", "CS16", "--read-buffer-size", "16384",
                "--centerfreq", f"{center/1000:.3f}",
                *[f"{ch/1000:.3f}" for ch in channels]]
    return ["dumpvdl2", "--iq-file", "-", "--sample-format", "S16_LE",
            "--oversample", str(rate//105000), "--centerfreq", str(center),
            *[str(ch) for ch in channels]]


def publish_lines(fd, protocol):
    buf = bytearray()
    discard = False
    while True:
        block = os.read(fd, 4096)
        if not block:
            return
        for b in block:
            if b == 10:
                if buf and not discard:
                    line = buf.decode("utf-8", errors="replace").strip()
                    if line:
                        print(json.dumps({"type": protocol+".decode", "mode": protocol.upper(),
                                          "text": line}, ensure_ascii=True), flush=True)
                buf.clear()
                discard = False
            elif not discard:
                if len(buf) < MAX_LINE: buf.append(b)
                else:
                    buf.clear()
                    discard = True


def feed_iq(fd, destination):
    try:
        carry = b""
        while True:
            samples = os.read(fd, 16384)
            if not samples: break
            samples = carry + samples
            count = len(samples) & ~3
            carry = samples[count:]
            view = memoryview(samples[:count])
            while view:
                view = view[os.write(destination.fileno(), view):]
    except OSError:
        pass
    finally:
        try: destination.close()
        except OSError: pass


def main():
    installed = os.path.basename(sys.argv[0])
    protocol = installed.removeprefix("rrmodem-") if installed in ("rrmodem-hfdl","rrmodem-vdl2") else None
    args = ([protocol] + sys.argv[1:]) if protocol else sys.argv[1:]
    if len(args) != 4:
        sys.exit("usage: rrmodem-hfdl|rrmodem-vdl2 rate_hz center_hz channel_hz[,channel_hz]")
    try:
        command = command_for(*args)
    except ValueError as exc:
        sys.exit("invalid IQ configuration: " + str(exc))
    executable = shutil.which(command[0])
    if not executable: sys.exit("install external "+command[0])
    command[0] = executable
    # Fixed no-network/no-hardware args; no upstream SDR or PTT switches.
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, close_fds=True, bufsize=0)
    writer = threading.Thread(target=feed_iq, args=(6, proc.stdin), daemon=True)
    writer.start()
    try:
        publish_lines(proc.stdout.fileno(), args[0])
        writer.join(timeout=2)
        return proc.wait(timeout=3)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try: proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    sys.exit(main())
