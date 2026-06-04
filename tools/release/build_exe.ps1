param(
    [string]$PythonExe = "python"
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Split-Path -Parent (Split-Path -Parent $scriptDir)
Set-Location $projectRoot

& $PythonExe -m PyInstaller --noconfirm (Join-Path $scriptDir "attribute_comparison_tool_gui.spec")

$distRoot = Join-Path $projectRoot "dist\\AttributeComparisonTool"
$configDir = Join-Path $distRoot "config"
$sqlDir = Join-Path $distRoot "sql"
$inputDir = Join-Path $distRoot "input"
$outputDir = Join-Path $distRoot "output"

New-Item -ItemType Directory -Force -Path $configDir | Out-Null
New-Item -ItemType Directory -Force -Path $sqlDir | Out-Null
New-Item -ItemType Directory -Force -Path $inputDir | Out-Null
New-Item -ItemType Directory -Force -Path $outputDir | Out-Null

Copy-Item (Join-Path $projectRoot "config\\compare_config.yaml") $configDir -Force
Copy-Item (Join-Path $projectRoot "README.md") $distRoot -Force
Copy-Item (Join-Path $projectRoot "sql\\*") $sqlDir -Recurse -Force

Write-Host "ビルド完了: $distRoot"
