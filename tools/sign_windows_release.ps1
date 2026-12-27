[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$ExecutablePath,

    [Parameter(Mandatory)]
    [ValidatePattern('^[0-9A-Fa-f]{40}$')]
    [string]$CertificateThumbprint,

    [Parameter(Mandatory)]
    [uri]$TimestampServer,

    [Parameter(Mandatory)]
    [ValidatePattern('^[0-9A-Fa-f]{40}$')]
    [string]$ExpectedSha,

    [string]$SignToolPath = 'signtool.exe'
)

$ErrorActionPreference = 'Stop'

function Get-CfaSha256([string]$Path) {
    $stream = [System.IO.File]::OpenRead($Path)
    $algorithm = [System.Security.Cryptography.SHA256]::Create()
    try {
        [System.BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '')
    } finally {
        $algorithm.Dispose()
        $stream.Dispose()
    }
}

$cfaRelease = Get-Item -LiteralPath $ExecutablePath
if ($cfaRelease -isnot [System.IO.FileInfo] -or $cfaRelease.Extension -ne '.exe') {
    throw 'ExecutablePath must point to an existing EXE.'
}
if (-not $TimestampServer.IsAbsoluteUri -or $TimestampServer.Scheme -ne 'https' -or
    $TimestampServer.UserInfo -or $TimestampServer.Fragment) {
    throw 'TimestampServer must be an HTTPS RFC 3161 endpoint without credentials or a fragment.'
}

# Only accept a build-record-bound main EXE or a canonical Setup artifact.
# Validate the metadata before invoking SignTool; never repair stale metadata by signing.
$cfaOriginalHash = Get-CfaSha256 $cfaRelease.FullName
$cfaManifestPath = Join-Path $cfaRelease.DirectoryName 'windows-build.json'
$cfaIsSetup = $cfaRelease.Name -cmatch '^Civil-Filing-Assistant-[0-9]+(?:\.[0-9]+){1,3}(?:-[0-9A-Za-z.-]+)?-Windows-x64-Setup\.exe$'
$cfaUtf8 = New-Object System.Text.UTF8Encoding($false)
$cfaPython = (Get-Command -Name 'python.exe' -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$cfaMetadataScript = Join-Path $PSScriptRoot 'signing_metadata.py'
$cfaKind = 'app'
$cfaChecksumPath = $null
$cfaChecksumExists = $false
$cfaChecksumHash = $null
if ($cfaIsSetup) {
    $cfaKind = 'setup'
    $cfaMetadataPath = $cfaRelease.FullName + '.release.json'
    $cfaChecksumPath = $cfaRelease.FullName + '.sha256'
    $cfaChecksumExists = Test-Path -LiteralPath $cfaChecksumPath -PathType Leaf
    if ($cfaChecksumExists) {
        $cfaChecksumHash = Get-CfaSha256 $cfaChecksumPath
        $expectedLine = $cfaOriginalHash.ToLowerInvariant() + '  ' + $cfaRelease.Name + "`n"
        if ([System.IO.File]::ReadAllText($cfaChecksumPath, $cfaUtf8) -cne $expectedLine) {
            throw 'Setup checksum does not match the executable. Rebuild instead of signing.'
        }
    }
} else {
    $cfaMetadataPath = $cfaManifestPath
}
if (-not (Test-Path -LiteralPath $cfaMetadataPath -PathType Leaf)) {
    throw 'Required release metadata is missing. Rebuild instead of signing.'
}
$cfaMetadataHash = Get-CfaSha256 $cfaMetadataPath
& $cfaPython $cfaMetadataScript $cfaMetadataPath $cfaKind $ExpectedSha $cfaRelease.Name $cfaOriginalHash
if ($LASTEXITCODE -ne 0) {
    throw 'Release metadata validation failed.'
}
$cfaSignTool = (Get-Command -Name $SignToolPath -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
if ([System.IO.Path]::GetExtension($cfaSignTool) -ne '.exe') {
    throw 'SignToolPath must point to the Windows SDK SignTool executable.'
}

# Stage both outputs on the same volume, before modifying either original.
$cfaStaging = Join-Path $cfaRelease.DirectoryName ('.cfa-sign-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$cfaStagedExe = Join-Path $cfaStaging 'input.exe'
$cfaStagedMetadata = Join-Path $cfaStaging 'metadata'
$cfaStagedChecksum = Join-Path $cfaStaging 'checksum'
foreach ($path in @($cfaRelease.FullName, $cfaMetadataPath, $cfaChecksumPath, $cfaStagedExe, $cfaStagedMetadata, $cfaStagedChecksum)) {
    if ($path -and $path.Length -ge 260) {
        throw 'Release signing path is too long; use a shorter parent directory.'
    }
}
New-Item -ItemType Directory -Path $cfaStaging | Out-Null
try {
    Copy-Item -LiteralPath $cfaRelease.FullName -Destination $cfaStagedExe
    if ((Get-CfaSha256 $cfaStagedExe) -ne $cfaOriginalHash) {
        throw 'The executable changed before signing.'
    }
    & $cfaSignTool sign /s My /sha1 $CertificateThumbprint /fd SHA256 /tr $TimestampServer.AbsoluteUri /td SHA256 $cfaStagedExe
    if ($LASTEXITCODE -ne 0) {
        throw "SignTool signing or timestamping failed with exit code $LASTEXITCODE."
    }
    & $cfaSignTool verify /pa /all /tw $cfaStagedExe
    if ($LASTEXITCODE -ne 0) {
        throw "SignTool verification failed with exit code $LASTEXITCODE."
    }
    $cfaSignedHash = (Get-CfaSha256 $cfaStagedExe).ToLowerInvariant()
    & $cfaPython $cfaMetadataScript $cfaMetadataPath $cfaKind $ExpectedSha $cfaRelease.Name $cfaOriginalHash --new-hash $cfaSignedHash --output $cfaStagedMetadata
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not stage signed metadata.'
    }
    if ($cfaIsSetup) {
        $checksum = $cfaSignedHash + '  ' + $cfaRelease.Name + "`n"
        [System.IO.File]::WriteAllText($cfaStagedChecksum, $checksum, $cfaUtf8)
    }
    if ((Get-CfaSha256 $cfaRelease.FullName) -ne $cfaOriginalHash -or
        (Get-CfaSha256 $cfaMetadataPath) -ne $cfaMetadataHash -or
        ($cfaIsSetup -and ((Test-Path -LiteralPath $cfaChecksumPath) -ne $cfaChecksumExists -or
         ($cfaChecksumExists -and (Get-CfaSha256 $cfaChecksumPath) -ne $cfaChecksumHash)))) {
        throw 'The executable or its metadata changed during signing. Build and sign again.'
    }

    # EXE first, matching metadata second. An interruption between replacements
    # can never make mismatched contents valid; consumers must verify the hashes.
    [System.IO.File]::Replace($cfaStagedExe, $cfaRelease.FullName, [NullString]::Value)
    [System.IO.File]::Replace($cfaStagedMetadata, $cfaMetadataPath, [NullString]::Value)
    if ($cfaIsSetup) {
        if ($cfaChecksumExists) {
            [System.IO.File]::Replace($cfaStagedChecksum, $cfaChecksumPath, [NullString]::Value)
        } else {
            [System.IO.File]::Move($cfaStagedChecksum, $cfaChecksumPath)
        }
    }
    [PSCustomObject]@{
        Path = $cfaRelease.FullName
        SHA256 = $cfaSignedHash
        Metadata = $cfaMetadataPath
    }
} finally {
    foreach ($item in @($cfaStagedExe, $cfaStagedMetadata, $cfaStagedChecksum)) {
        if (Test-Path -LiteralPath $item) {
            Remove-Item -LiteralPath $item -Force
        }
    }
    Remove-Item -LiteralPath $cfaStaging
}
