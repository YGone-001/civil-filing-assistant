"""Exercise the release script's file handling with a stand-in for SignTool."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


POWERSHELL = shutil.which("powershell.exe")
SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "sign_windows_release.ps1"


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is required")
@pytest.mark.parametrize("artifact", ["app", "setup", "setup-no-checksum"])
def test_signing_publishes_only_a_verified_executable(tmp_path, artifact):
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
    if artifact == "app":
        executable = tmp_path / "civil filing.exe"
    else:
        executable = tmp_path / "Civil-Filing-Assistant-1.2.3-Windows-x64-Setup.exe"
    executable.write_bytes(b"unsigned")
    unsigned_hash = hashlib.sha256(b"unsigned").hexdigest()
    signed_hash = hashlib.sha256(b"unsigned-mock-signed").hexdigest()
    record = {
        "schema_version": 2,
        "source": {"commit": "a" * 40, "tree": "b" * 40, "tracked_digest": "c" * 64},
        "executable": {"name": executable.name, "sha256": unsigned_hash},
    }
    checksum = Path(f"{executable}.sha256")
    if artifact == "app":
        metadata = tmp_path / "windows-build.json"
        record.update(python="3.12.10", qt="6.12.0", packages={}, files={"sample.dll": "d" * 64})
    else:
        metadata = Path(f"{executable}.release.json")
        record["executable"] = {"name": "civil filing.exe", "sha256": "e" * 64}
        record["installer"] = {"name": executable.name, "sha256": unsigned_hash}
        if artifact == "setup":
            checksum.write_bytes(f"{unsigned_hash}  {executable.name}\n".encode())
    metadata.write_text(json.dumps(record), encoding="utf-8")
    original_metadata = metadata.read_bytes()
    original_checksum = checksum.read_bytes() if checksum.exists() else None
    command = [
        *base, "-File", str(SCRIPT),
        "-ExecutablePath", str(executable),
        "-CertificateThumbprint", "A" * 40,
        "-TimestampServer", "https://timestamp.example.invalid",
        "-SignToolPath", str(mock),
    ]

    command += ["-ExpectedSha", "a" * 40]
    wrong_sha = subprocess.run(
        [*command[:-1], "e" * 40], env=env, capture_output=True, timeout=20,
    )
    assert wrong_sha.returncode != 0
    assert metadata.read_bytes() == original_metadata

    metadata.write_bytes(original_metadata.replace(b'"schema_version": 2', b'"schema_version": 2, "schema_version": 2'))
    duplicate = subprocess.run(command, env=env, capture_output=True, timeout=20)
    assert duplicate.returncode != 0
    assert executable.read_bytes() == b"unsigned"
    metadata.write_bytes(original_metadata)
    if original_checksum is not None:
        checksum.write_bytes(b"stale checksum")
        stale_checksum = subprocess.run(command, env=env, capture_output=True, timeout=20)
        assert stale_checksum.returncode != 0
        assert executable.read_bytes() == b"unsigned"
        checksum.write_bytes(original_checksum)

    if original_metadata is not None:
        metadata.write_bytes(original_metadata.replace(unsigned_hash.encode(), b"0" * 64))
        stale = subprocess.run(command, env=env, capture_output=True, timeout=20)
        assert stale.returncode != 0
        assert executable.read_bytes() == b"unsigned"
        metadata.write_bytes(original_metadata)

    failure = subprocess.run(
        command, env={**env, "CFA_TEST_VERIFY_WARNING": "1"}, capture_output=True, timeout=20,
    )
    assert failure.returncode != 0
    assert executable.read_bytes() == b"unsigned"
    assert metadata.read_bytes() == original_metadata
    assert (checksum.read_bytes() if checksum.exists() else None) == original_checksum
    assert not list(tmp_path.glob(".cfa-sign-*"))

    success = subprocess.run(command, env=env, capture_output=True, timeout=20)
    assert success.returncode == 0, success.stderr
    assert executable.read_bytes() == b"unsigned-mock-signed"
    if artifact == "app":
        record["executable"]["sha256"] = signed_hash
    else:
        record["installer"]["sha256"] = signed_hash
        assert checksum.read_bytes() == f"{signed_hash}  {executable.name}\n".encode()
    assert json.loads(metadata.read_bytes()) == record
    assert not list(tmp_path.glob(".cfa-sign-*"))
