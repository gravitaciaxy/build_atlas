import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from poegraph import engine


@unittest.skipUnless(os.name == "nt", "Windows worker")
class DesktopWorkerTests(unittest.TestCase):
    def test_frozen_child_reuses_executable_without_console(self):
        with tempfile.TemporaryDirectory(prefix="Атлас ") as folder:
            root = Path(folder)
            exe = str(root / "Build Atlas.exe")
            pob = root / "_internal/.cache/pob"
            dll = pob / "runtime/lua51.dll"
            dll.parent.mkdir(parents=True)
            dll.touch()
            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "executable", exe),
                patch.object(engine, "_POB", pob),
                patch.object(engine, "_DLL", dll),
                patch.object(subprocess, "run") as run,
            ):
                run.return_value.returncode = 0
                run.return_value.stdout = b'loading...\nPOB_RESULT:{"value":42}\n'
                self.assertEqual(engine._calculate(-2, b"xml\0\0{}"), {"value": 42})
                command, = run.call_args.args
                self.assertEqual(command, [exe, "--pob-worker", "-2"])
                self.assertEqual(run.call_args.kwargs["cwd"], pob / "src")
                self.assertEqual(run.call_args.kwargs["input"], b"xml\0\0{}")
                self.assertEqual(run.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)

    def test_binary_pipes_when_python_streams_are_missing(self):
        script = """
import sys
from poegraph import engine
sys.frozen = True
sys.stdin = sys.stdout = None
def echo(level):
    assert level == -3
    return engine._worker_stream(sys.stdin, 'rb').read().decode('utf-8')
engine._run = echo
raise SystemExit(engine.worker_main(-3))
"""
        request = "Рыцарь\r\n\x1a\0".encode()
        result = subprocess.run(
            [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
            input=request, capture_output=True, check=True, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.assertEqual(result.stdout, b"\nPOB_RESULT:" + request + b"\n")

    def test_frozen_failure_uses_exit_status(self):
        with patch.object(sys, "frozen", True, create=True), patch.object(engine, "_run", side_effect=ValueError):
            self.assertEqual(engine.worker_main(-1), 1)

    @unittest.skipUnless(engine._DLL.is_file(), "requires the pinned PoB2 Windows runtime")
    def test_pob_with_redirected_dll_search_path(self):
        # Simulate the PyInstaller loader in the isolated worker only.
        script = """
import ctypes, sys
sys.path.insert(0, sys.argv[1])
from poegraph import engine
if not ctypes.windll.kernel32.SetDllDirectoryW(sys.argv[1]):
    raise ctypes.WinError()
sys.stdin = sys.stdout = None
raise SystemExit(engine.worker_main(-1))
"""
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "-I", "-c", script, str(root)], cwd=engine._POB / "src",
            input=(root / "data/example.xml").read_bytes() + b"\0\0Weapon 1",
            capture_output=True, check=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        line = next(line for line in result.stdout.splitlines() if line.startswith(b"POB_RESULT:"))
        before = json.loads(line.removeprefix(b"POB_RESULT:"))["before"]
        self.assertEqual((before["className"], before["stats"]["Life"]), ("Duelist", 334))
