<#
Used by the installer. Finds a running HASS Quickpanel and, with -Mode stop,
closes it.

A copy counts as ours when either:
  - its process runs from the install folder (-AppFolder), or
  - the PID written in the instance lock file is a Python process running
    src\main.py or src\panel.py (a copy started from another folder).

-Mode check  exit 0 when a copy is running, 1 when none is.
-Mode stop   closes every copy found, with the panel processes they started.
#>
param(
    [Parameter(Mandatory = $true)][string]$AppFolder,
    [Parameter(Mandatory = $true)][string]$LockFile,
    [ValidateSet("check", "stop")][string]$Mode = "check"
)

$ids = @()

# The instance lock holds the PID of the running tray process on its first line.
if (Test-Path $LockFile) {
    $first = (Get-Content -Path $LockFile -TotalCount 1 -ErrorAction SilentlyContinue)
    if ($first -match '^\d+$') {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$first" -ErrorAction SilentlyContinue
        if ($proc -and $proc.Name -match '^python' -and $proc.CommandLine -match 'src[\\/](main|panel)\.py') {
            $ids += [int]$first
        }
    }
}

$folder = $AppFolder.TrimEnd('\') + '\'
$ids += Get-Process -Name pythonw, python -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($folder, [StringComparison]::OrdinalIgnoreCase) } |
    ForEach-Object { $_.Id }

$ids = @($ids | Select-Object -Unique)

if ($Mode -eq "check") {
    if ($ids.Count -gt 0) { exit 0 } else { exit 1 }
}

foreach ($id in $ids) {
    # The panel is a child of the tray process: close it first.
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$id" -ErrorAction SilentlyContinue |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
}

exit 0
