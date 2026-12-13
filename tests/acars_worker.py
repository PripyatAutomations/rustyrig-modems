#!/usr/bin/env python3
"""Mock acarsdec process; verify 48k PCM byte fidelity and bounded events."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

worker = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    data_path = root / "pcm.raw"
    mock = root / "acarsdec"
    mock.write_text(
        "#!/usr/bin/env python3\n"
        "import os,sys\n"
        "assert sys.argv[1:]==['-e','-m','4','--sndfile',"
        "'file=/dev/stdin,subtype=0x02','--output','oneline:file'], sys.argv\n"
        "data=sys.stdin.buffer.read()\n"
        "open(os.environ['ACARS_PCM'],'wb').write(data)\n"
        "print('#1 (L:-15.0 E:0) N0ABC TEST ACARS', flush=True)\n"
        "print('A'*800, flush=True)\n"
        "print('#2 (L:-13.1 E:0) N1DEF HELLO', flush=True)\n"
    )
    mock.chmod(0o755)
    env = dict(os.environ, PATH=str(root)+os.pathsep+os.environ.get("PATH", ""),
               ACARS_PCM=str(data_path))
    for args in ([], ["16000"], ["48000", "TX"], ["--radio"]):
        p = subprocess.run([str(worker), *args], env=env,
                           capture_output=True, timeout=4)
        assert p.returncode != 0, args
    # Reserve FD4 using shell redirection. The test Python interpreter
    # never runs as a modem: the actual worker executable is native C.
    proc = subprocess.Popen(["/bin/sh", "-c", 'exec 4<&0; exec "$@"', "sh",
                             str(worker), "48000"], env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    pcm = b"\x00\x20\xff\x7f\x11\x01\xfe\x00" * 18000
    try:
        for i in range(0, len(pcm), 1307):
            proc.stdin.write(pcm[i:i+1307])
        proc.stdin.close()
        proc.stdin = None
        out, err = proc.communicate(timeout=10)
        assert proc.returncode == 0, err
        assert data_path.read_bytes() == pcm
        messages = [json.loads(line) for line in out.splitlines()]
        assert len(messages) == 2, messages
        assert all(x["type"] == "acars.decode" and x["mode"] == "ACARS" for x in messages)
        assert "TEST ACARS" in messages[0]["text"]
        assert "HELLO" in messages[1]["text"]
    finally:
        if proc.poll() is None: proc.kill(); proc.wait()
print("PASS: ACARS bounded JSON RX events, native 48k FD4 streaming, TX absent")
