#!/usr/bin/env python3
"""Test-only mock for native C HFDL/VDL2 IQ adapters (no Python runtime)."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
assert binary.name in ("rrmodem-hfdl", "rrmodem-vdl2")
engine = binary.name.removeprefix("rrmodem-")
valid = (
    ["12000", "10081000", "10081000"] if engine == "hfdl" else
    ["1050000", "136975000", "136975000"]
)
invalid = [
    [], ["16000", "10081000", "10081000"], ["48000", "136975000", "136975000"],
    ["12000", "10081000", "10081000,99999999"],
    ["1050000", "136975000", "136500000"],
    [*valid[:-1], valid[-1] + ";rm"],
    [*valid[:-1], valid[-1] + "," + valid[-1]],
    [*valid, "TX"],
]
for args in invalid:
    p = subprocess.run([str(binary), *args], capture_output=True, timeout=5)
    assert p.returncode != 0, (engine, args)

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    mock = base / ("dumphfdl" if engine == "hfdl" else "dumpvdl2")
    mock.write_text(
        "#!/usr/bin/env python3\n"
        "import os,sys\n"
        "args=sys.argv[1:]\n"
        "assert args[0:2]==['--iq-file','-'],args\n"
        "assert '--soapysdr' not in args and '--rtlsdr' not in args,args\n"
        "assert '--centerfreq' in args,args\n"
        "assert ('--sample-format' in args and "
        "('CS16' if os.environ['IQ_PROTOCOL']=='hfdl' else 'S16_LE') in args),args\n"
        "data=sys.stdin.buffer.read()\n"
        "open(os.environ['IQ_DUMP'],'wb').write(data)\n"
        "print('DECODED IQ FRAME',flush=True)\n"
        "print('X'*35000,flush=True)\n"
        "print('SECOND FRAME',flush=True)\n"
    )
    mock.chmod(0o755)
    output_path = base / "iq.raw"
    env = dict(os.environ, PATH=str(base) + os.pathsep + os.environ.get("PATH", ""),
               IQ_DUMP=str(output_path), IQ_PROTOCOL=engine)
    # Map the test's stdin pipe to the worker's native FD6.
    child = subprocess.Popen(
        ["/bin/sh", "-c", 'exec 6<&0; exec "$@"', "sh", str(binary), *valid],
        env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE)
    data = b"\x11\x22\xff\x80" * 20000
    try:
        for i in range(0, len(data), 3197):
            child.stdin.write(data[i:i+3197])
        child.stdin.close()
        child.stdin = None
        output, errors = child.communicate(timeout=15)
        assert child.returncode == 0, (engine, errors.decode(errors="replace"))
        assert output_path.read_bytes() == data
        rows = [json.loads(line) for line in output.splitlines()]
        assert [row["text"] for row in rows] == ["DECODED IQ FRAME", "SECOND FRAME"], rows
        assert all(row["type"] == engine + ".decode" and row["mode"] == engine.upper()
                   for row in rows), rows
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
print(f"PASS: {engine} native CS16 IQ FD6, validated args, bounded JSON, no TX")
