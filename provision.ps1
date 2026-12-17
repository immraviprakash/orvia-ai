# Run from an interactive Windows console. No credentials in arguments or files.
[CmdletBinding()]
param(
    [ValidatePattern('^orvia-(ai-auth|qa-[a-z0-9-]+)$')]
    [string]$Project = 'orvia-ai-auth'
)

$ErrorActionPreference = 'Stop'
if ([Console]::IsInputRedirected) {
    throw 'Open an interactive Command Prompt or PowerShell window.'
}

$start = New-Object System.Diagnostics.ProcessStartInfo
$start.FileName = (Get-Command docker.exe -CommandType Application).Source
$start.WorkingDirectory = $PSScriptRoot
$start.UseShellExecute = $false
$start.RedirectStandardInput = $true
$start.EnvironmentVariables['ORVIA_MODE'] = 'authenticated'
$start.EnvironmentVariables['WEB_PORT'] = '3011'
$start.Arguments = "compose -f docker-compose.yml -p $Project run --rm --no-deps -T migrate python migrate.py provision --stdin"

$fields = @(
    Read-Host 'Employee identifier (E and 3-6 digits)'
    Read-Host 'Display name'
    Read-Host 'Work email'
)
$first = $null
$second = $null
$child = $null
$writer = $null
try {
    $first = Read-Host 'Password (14-256 characters)' -AsSecureString
    $second = Read-Host 'Confirm password' -AsSecureString
    # Use one private UTF-8 pipe. Avoid shell interpolation and legacy code pages.
    $child = [Diagnostics.Process]::Start($start)
    $writer = [IO.StreamWriter]::new($child.StandardInput.BaseStream, [Text.UTF8Encoding]::new($false))
    $writer.NewLine = "`n"
    foreach ($field in $fields) { $writer.WriteLine([string]$field) }
    foreach ($secret in @($first, $second)) {
        $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
        try {
            for ($i = 0; $i -lt $secret.Length; $i++) {
                $unit = [Runtime.InteropServices.Marshal]::ReadInt16($ptr, 2 * $i)
                $writer.Write([char]($unit -band 65535))
            }
            $writer.WriteLine()
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
        }
    }
    $writer.Dispose()
    $child.WaitForExit()
    exit $child.ExitCode
} finally {
    if ($first) { $first.Dispose() }
    if ($second) { $second.Dispose() }
    if ($writer) { $writer.Dispose() }
    if ($child) { $child.Dispose() }
}
