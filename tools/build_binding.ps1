# SPDX-License-Identifier: GPL-3.0-or-later
param(
    [string]$Python = 'C:\Program Files\Blender Foundation\Blender 5.2\5.2\python\bin\python.exe',
    [string]$PythonDll = 'C:\Program Files\Blender Foundation\Blender 5.2\python313.dll',
    [string]$Output = 'artifacts/binding-20261101'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"
$outputDir = [System.IO.Path]::GetFullPath((Join-Path $root $Output))
New-Item -ItemType Directory -Force -Path $outputDir | Out-Null
$importDir = Join-Path $outputDir 'import-lib'
New-Item -ItemType Directory -Force -Path $importDir | Out-Null
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vs) { throw 'MSVC x64 tools not found' }
$msvc = Get-ChildItem -LiteralPath (Join-Path $vs 'VC\Tools\MSVC') -Directory | Sort-Object Name -Descending | Select-Object -First 1
$bin = Join-Path $msvc.FullName 'bin\Hostx64\x64'
$exports = & (Join-Path $bin 'dumpbin.exe') /nologo /exports $PythonDll
if ($LASTEXITCODE -ne 0) { throw 'DLL export inspection failed' }
$exports | Set-Content -LiteralPath (Join-Path $outputDir 'python313-exports.txt')
$names = @($exports | ForEach-Object { if ($_ -match '^\s+\d+\s+[0-9A-F]+\s+[0-9A-F]+\s+(\S+)') { $matches[1] } })
if ($names.Count -lt 1) { throw 'No DLL exports found' }
$def = Join-Path $importDir 'python313.def'
@('LIBRARY python313.dll', 'EXPORTS') + $names | Set-Content -Encoding ascii -LiteralPath $def
& (Join-Path $bin 'lib.exe') /nologo /machine:x64 "/def:$def" "/out:$(Join-Path $importDir 'python313.lib')"
if ($LASTEXITCODE -ne 0) { throw 'Import library generation failed' }
$runtime = & $Python (Join-Path $PSScriptRoot 'python_environment.py')
if ($LASTEXITCODE -ne 0) { throw 'Interpreter query failed' }
$runtime = $runtime | ConvertFrom-Json
if ($runtime.version[0] -ne 3 -or $runtime.version[1] -ne 13 -or $runtime.bits -ne 64 -or $runtime.gil_disabled) { throw 'Expected GIL-enabled x64 CPython 3.13' }
$config = Join-Path $outputDir 'pyo3-config.txt'
@('implementation=CPython','version=3.13','shared=true','abi3=false','lib_name=python313',"lib_dir=$importDir","executable=$Python",'pointer_width=64','build_flags=',"ext_suffix=$($runtime.ext_suffix)") | Set-Content -Encoding ascii -LiteralPath $config
$priorConfig = $env:PYO3_CONFIG_FILE
$priorPython = $env:PYO3_PYTHON
try {
    $env:PYO3_CONFIG_FILE = $config
    $env:PYO3_PYTHON = $Python
    & $Python (Join-Path $PSScriptRoot 'maturin_build.py') $outputDir
    if ($LASTEXITCODE -ne 0) { throw 'maturin build failed' }
} finally {
    $env:PYO3_CONFIG_FILE = $priorConfig
    $env:PYO3_PYTHON = $priorPython
}
