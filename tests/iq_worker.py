#!/usr/bin/env python3
"""Mock dumphfdl/dumpvdl2 test for bounded IQ-only FD6 adapters."""
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

source = Path(sys.argv[1]).resolve()
spec = importlib.util.spec_from_loader("iq_worker", SourceFileLoader("iq_worker", str(source)))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert module.command_for("hfdl","12000","10081000","10081000")[:3] == ["dumphfdl","--iq-file","-"]
assert module.command_for("vdl2","1050000","136975000","136975000")[:3] == ["dumpvdl2","--iq-file","-"]
for row in (("vdl2","48000","136975000","136975000"),
            ("hfdl","16000","10081000","10081000"),
            ("hfdl","12000","10081000","10081000,99999999"),
            ("vdl2","1050000","136975000","136500000"),
            ("hfdl","12000","10081000","10081000;rm"),
            ("hfdl","12000","10081000","10081000,10081000")):
    try: module.command_for(*row)
    except ValueError: pass
    else: raise AssertionError(row)
with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    mock = base/"mock"
    mock.write_text(
        "#!/usr/bin/env python3\n"
        "import os,sys\n"
        "args=sys.argv[1:]\n"
        "assert args[0:2]==['--iq-file','-'],args\n"
        "assert '--soapysdr' not in args and '--rtlsdr' not in args,args\n"
        "data=sys.stdin.buffer.read()\n"
        "open(os.environ['IQ_DUMP'],'wb').write(data)\n"
        "print('DECODED IQ FRAME',flush=True)\n"
        "print('X'*35000,flush=True)\n"
        "print('SECOND FRAME',flush=True)\n")
    mock.chmod(0o755)
    for engine,params in (
        ("dumphfdl",("hfdl","12000","10081000","10081000")),
        ("dumpvdl2",("vdl2","1050000","136975000","136975000")),
    ):
        (base/engine).symlink_to(mock)
        target = base/(engine+".bin")
        env=dict(os.environ,PATH=str(base)+os.pathsep+os.environ.get("PATH",""),
                 IQ_DUMP=str(target))
        r,w = os.pipe()
        def set_fd6():
            if r != 6: os.dup2(r,6)
        child=subprocess.Popen([sys.executable,str(source),*params],
                               env=env,stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                               close_fds=False,preexec_fn=set_fd6)
        os.close(r)
        data = b"\x11\x22\xff\x80"*20000
        try:
            for i in range(0,len(data),3197): os.write(w,data[i:i+3197])
            os.close(w);w=-1
            output,errors=child.communicate(timeout=15)
            assert child.returncode == 0,errors
            assert target.read_bytes()==data
            rows=[json.loads(line) for line in output.splitlines()]
            assert [row['text'] for row in rows]==['DECODED IQ FRAME','SECOND FRAME'],rows
            assert all(row['type']==params[0]+'.decode' for row in rows)
        finally:
            if w>=0:os.close(w)
            if child.poll() is None:child.kill();child.wait()
print("PASS: native CS16 IQ FD6, validation, external worker framing and bounded events")
