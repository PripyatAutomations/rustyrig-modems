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
        p = subprocess.run([sys.executable, str(worker), *args], env=env,
                           capture_output=True, timeout=4)
        assert p.returncode != 0, args
    rd, wr = os.pipe()
    def map_fd4():
        if rd != 4:
            os.dup2(rd, 4)
    proc = subprocess.Popen([sys.executable, str(worker), "48000"], env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, preexec_fn=map_fd4,
                            close_fds=False)
    os.close(rd)
    pcm = b"\x00\x20\xff\x7f\x11\x01\xfe\x00" * 18000
    try:
        for i in range(0, len(pcm), 1307):
            os.write(wr, pcm[i:i+1307])
        os.close(wr)
        wr = -1
        out, err = proc.communicate(timeout=10)
        assert proc.returncode == 0, err
        assert data_path.read_bytes() == pcm
        messages = [json.loads(line) for line in out.splitlines()]
        assert len(messages) == 2, messages
        assert all(x["type"] == "acars.decode" and x["mode"] == "ACARS" for x in messages)
        assert "TEST ACARS" in messages[0]["text"]
        assert "HELLO" in messages[1]["text"]
    finally:
        if wr >= 0: os.close(wr)
        if proc.poll() is None: proc.kill(); proc.wait()
print("PASS: ACARS bounded JSON RX events, native 48k FD4 streaming, TX absent")
