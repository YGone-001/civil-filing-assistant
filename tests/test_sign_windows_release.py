"""Exercise the release script's file handling with a stand-in for SignTool."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest


POWERSHELL = shutil.which("powershell.exe")
SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "sign_windows_release.ps1"


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is required")
def test_signing_publishes_only_a_verified_executable(tmp_path):
    source = tmp_path / "mock-sign-tool.cs"
    source.write_text(
        """
using System;
using System.IO;
using System.Linq;
public class MockSignTool {
    public static int Main(string[] args) {
        string file = args[args.Length - 1];
        if (args[0] == "sign" && args.Contains("/tr") && args.Contains("/sha1")) {
            File.AppendAllText(file, "-mock-signed");
            return 0;
        }
        if (args[0] == "verify" && args.Contains("/pa") && args.Contains("/tw")) {
            return Environment.GetEnvironmentVariable("CFA_TEST_VERIFY_WARNING") == "1" ? 2 : 0;
        }
        return 1;
    }
}
""",
        encoding="utf-8",
    )
    mock = tmp_path / "mock-sign-tool.exe"
    # Windows PowerShell's compiler creates intermediate files even for an
    # explicit OutputAssembly. Keep them under the test's writable directory.
    env = {
        **os.environ, "CFA_TEST_CS": str(source), "CFA_TEST_SIGNTOOL": str(mock),
        "TEMP": str(tmp_path), "TMP": str(tmp_path),
    }
    base = [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
    subprocess.run(
        [
            *base,
            "-Command",
            "Add-Type -Path $env:CFA_TEST_CS -OutputAssembly $env:CFA_TEST_SIGNTOOL "
            "-OutputType ConsoleApplication -ErrorAction Stop",
        ],
        env=env, check=True, capture_output=True, timeout=20,
    )
    executable = tmp_path / "test release.exe"
    executable.write_bytes(b"unsigned")
    command = [
        *base, "-File", str(SCRIPT),
        "-ExecutablePath", str(executable),
        "-CertificateThumbprint", "A" * 40,
        "-TimestampServer", "https://timestamp.example.invalid",
        "-SignToolPath", str(mock),
    ]

    failure = subprocess.run(
        command, env={**env, "CFA_TEST_VERIFY_WARNING": "1"}, capture_output=True, timeout=20,
    )
    assert failure.returncode != 0
    assert executable.read_bytes() == b"unsigned"
    assert not list(tmp_path.glob(".cfa-sign-*"))

    success = subprocess.run(command, env=env, capture_output=True, timeout=20)
    assert success.returncode == 0, success.stderr
    assert executable.read_bytes() == b"unsigned-mock-signed"
    assert not list(tmp_path.glob(".cfa-sign-*"))
