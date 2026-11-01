# SPDX-License-Identifier: GPL-3.0-or-later
# Start a separate factory UI with isolated settings/temp paths; never attach to live Blender.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$run = Join-Path $root 'artifacts\m1-completion'
$paths = @{
    TEMP = (Join-Path $run 'temp')
    TMP = (Join-Path $run 'temp')
    BLENDER_USER_CONFIG = (Join-Path $run 'user-config')
    BLENDER_USER_SCRIPTS = (Join-Path $run 'user-scripts')
    BLENDER_USER_DATAFILES = (Join-Path $run 'user-datafiles')
}
$previous = @{}
try {
    foreach ($key in $paths.Keys) {
        $previous[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
        New-Item -ItemType Directory -Force -Path $paths[$key] | Out-Null
        [Environment]::SetEnvironmentVariable($key, $paths[$key], 'Process')
    }
    $script = Join-Path $root 'adapters\blender_nurbs\testing\visual.py'
    $process = Start-Process -FilePath 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' -ArgumentList @('--factory-startup','--enable-event-simulate','--window-geometry','100','100','1440','1000','--python',$script) -WindowStyle Hidden -RedirectStandardOutput (Join-Path $run 'visual-stdout.log') -RedirectStandardError (Join-Path $run 'visual-stderr.log') -PassThru
    Write-Output "Isolated disposable Blender PID: $($process.Id)"
} finally {
    foreach ($key in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($key, $previous[$key], 'Process')
    }
}
