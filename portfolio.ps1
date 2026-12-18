# Windows interactive helper. Credentials go through a private pipe, never arguments.
[CmdletBinding()]
param([ValidateSet('Setup','Check','Refresh','Test','Activate')][string]$Action = 'Setup')

$ErrorActionPreference = 'Stop'
if ([Console]::IsInputRedirected) { throw 'Use an interactive PowerShell or CMD window.' }
Write-Host 'Orvia portfolio | Neon'
Write-Host 'Use only the intended production branch and database. Never paste secrets in chat.'
$prompts = @('Direct Neon database owner URL (pooling off)')
$option = ''
if ($Action -eq 'Test') {
    $option = ' --test'
} elseif ($Action -eq 'Check') {
    $prompts = @('orvia_workspace pooled URL', 'orvia_records pooled URL')
    $option = ' --check'
} elseif ($Action -eq 'Activate') {
    Write-Host 'Enable login only after changing each pending NOLOGIN password in the Neon console.'
    if ((Read-Host 'Type ENABLE to confirm rotation') -cne 'ENABLE') { throw 'Activation cancelled.' }
    $option = ' --activate'
} elseif ($Action -eq 'Refresh') {
    $option = ' --refresh'
}
$start = [Diagnostics.ProcessStartInfo]::new()
$start.FileName = (Get-Command docker.exe -CommandType Application).Source
$start.Arguments = "run --rm -i orvia-portfolio:local python portfolio_migrate.py --stdin$option"
$start.UseShellExecute = $false
$start.RedirectStandardInput = $true
$inputs = @()
$child = $null
try {
    foreach ($promptText in $prompts) {
        $inputs += Read-Host $promptText -AsSecureString
        if (!$inputs[-1].Length) { throw 'Cancelled. Empty input.' }
    }
    $child = [Diagnostics.Process]::Start($start)
    foreach ($secret in $inputs) {
        $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
        try {
            for ($i = 0; $i -lt $secret.Length; $i++) {
                $unit = [Runtime.InteropServices.Marshal]::ReadInt16($ptr, 2 * $i)
                if ($unit -lt 33 -or $unit -gt 126) { throw 'Use a URL-encoded URL and printable ASCII passwords.' }
                $child.StandardInput.Write([char]$unit)
            }
            $child.StandardInput.WriteLine()
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
        }
    }
    $child.StandardInput.Close()
    $child.WaitForExit()
    if ($child.ExitCode -ne 0) { throw 'Portfolio command stopped. Review the stage and SQLSTATE above. Never share URLs or passwords.' }
} finally {
    foreach ($secret in $inputs) { $secret.Dispose() }
    if ($child) { $child.StandardInput.Close(); $child.Dispose() }
}
