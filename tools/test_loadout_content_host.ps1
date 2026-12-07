param(
    [string]$CoreSourceDir = $env:SCO_CORE_DIR,
    [string]$CMakeExe = 'cmake',
    [string]$Generator = 'Visual Studio 18 2026',
    [string]$GeneratorInstance
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Split-Path -Parent $PSScriptRoot)).ProviderPath
if (-not $CoreSourceDir) { $CoreSourceDir = Join-Path $repo 'external/sco-core' }
$CoreSourceDir = (Resolve-Path -LiteralPath $CoreSourceDir).ProviderPath
$version = (Get-Content -Raw -LiteralPath (Join-Path $CoreSourceDir 'sdk/DEVELOPMENT_VERSION')).Trim()
$run = Join-Path ([IO.Path]::GetTempPath()) ('loadout-content-host-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $run | Out-Null
Write-Host "Isolated proof directory: $run"
$moduleBuild = Join-Path $run 'module-build'
$hostBuild = Join-Path $run 'host-build'
$module = Join-Path $moduleBuild 'test-plugins/loadout/loadout.dll'
$ctest = Join-Path (Split-Path -Parent (Get-Command $CMakeExe -CommandType Application).Source) 'ctest.exe'
function Run-Checked([string]$program, [string[]]$arguments) {
    & $program @arguments
    if ($LASTEXITCODE -ne 0) { throw "$program failed with exit code $LASTEXITCODE" }
}
$assets = Join-Path $run 'packages'
Run-Checked python @((Join-Path $CoreSourceDir 'sdk/package.py'), '--development', '--profile', 'legacy', '--out', $assets)
$sdkStem = "sco-sdk-$version"
Expand-Archive -LiteralPath (Join-Path $assets "$sdkStem.zip") -DestinationPath (Join-Path $run 'sdk')
$include = Join-Path $run "sdk/$sdkStem/include"
$generatorArgs = @('-G', $Generator, '-A', 'x64')
if ($GeneratorInstance) { $generatorArgs += "-DCMAKE_GENERATOR_INSTANCE=$GeneratorInstance" }
Run-Checked $CMakeExe (@('-S', (Join-Path $repo 'plugins/loadout'), '-B', $moduleBuild) + $generatorArgs + @("-DSCO_SDK_INCLUDE_DIR=$include"))
Run-Checked $CMakeExe @('--build', $moduleBuild, '--config', 'Release', '--target', 'sc-offline-loadout', '--parallel')
if (-not (Test-Path -LiteralPath $module -PathType Leaf)) { throw 'Loadout module was not produced' }
Run-Checked $CMakeExe (@('-S', $repo, '-B', $hostBuild) + $generatorArgs + @("-DSCO_CORE_DIR=$CoreSourceDir", '-DSCO_LOADOUT_CONTENT_HOST_TEST=ON', "-DSCO_LOADOUT_TEST_MODULE=$module", "-DSCO_LOADOUT_TEST_ROOT=$(Join-Path $run 'fixture')"))
Run-Checked $CMakeExe @('--build', $hostBuild, '--config', 'Release', '--target', 'loadout_content_host_test', '--parallel')
Run-Checked $ctest @('--test-dir', $hostBuild, '-C', 'Release', '-R', '^loadout-content-real-core-host$', '--output-on-failure')
