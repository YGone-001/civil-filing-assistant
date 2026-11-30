[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$ExecutablePath,

    [Parameter(Mandatory)]
    [ValidatePattern('^[0-9A-Fa-f]{40}$')]
    [string]$CertificateThumbprint,

    [Parameter(Mandatory)]
    [uri]$TimestampServer,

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
$cfaSignTool = (Get-Command -Name $SignToolPath -CommandType Application -ErrorAction Stop).Source
if ([System.IO.Path]::GetExtension($cfaSignTool) -ne '.exe') {
    throw 'SignToolPath must point to the Windows SDK SignTool executable.'
}

# Sign and verify a copy on the same volume so failures leave the input intact.
$cfaStaging = Join-Path $cfaRelease.DirectoryName ('.cfa-sign-' + [guid]::NewGuid())
$cfaStagedExe = Join-Path $cfaStaging $cfaRelease.Name
New-Item -ItemType Directory -Path $cfaStaging | Out-Null
try {
    Copy-Item -LiteralPath $cfaRelease.FullName -Destination $cfaStagedExe
    $cfaOriginalHash = Get-CfaSha256 $cfaStagedExe

    & $cfaSignTool sign /s My /sha1 $CertificateThumbprint /fd SHA256 /tr $TimestampServer.AbsoluteUri /td SHA256 $cfaStagedExe
    if ($LASTEXITCODE -ne 0) {
        throw "SignTool signing or timestamping failed with exit code $LASTEXITCODE."
    }

    & $cfaSignTool verify /pa /all /tw $cfaStagedExe
    if ($LASTEXITCODE -ne 0) {
        throw "SignTool verification failed with exit code $LASTEXITCODE."
    }

    if ((Get-CfaSha256 $cfaRelease.FullName) -ne $cfaOriginalHash) {
        throw 'The executable changed during signing. Build and sign again.'
    }
    [System.IO.File]::Replace($cfaStagedExe, $cfaRelease.FullName, [NullString]::Value)
    [PSCustomObject]@{
        Path = $cfaRelease.FullName
        SHA256 = Get-CfaSha256 $cfaRelease.FullName
    }
} finally {
    if (Test-Path -LiteralPath $cfaStagedExe) {
        Remove-Item -LiteralPath $cfaStagedExe -Force
    }
    Remove-Item -LiteralPath $cfaStaging
}
