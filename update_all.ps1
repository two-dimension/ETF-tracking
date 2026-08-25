$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectRoot

Write-Host "[1/2] Updating ETF shares, NAV and daily fund flow..."
python ".\work\update_etf_data.py" @args

Write-Host "[2/2] Rebuilding workbook..."
$ArtifactTool = Join-Path $ProjectRoot "work\node_modules\@oai\artifact-tool\package.json"
$BundledNode = "C:\Users\25335\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe"
if ((Test-Path -LiteralPath $ArtifactTool) -and (Test-Path -LiteralPath $BundledNode)) {
    & $BundledNode ".\work\build_workbook_realtime.mjs"
    Write-Host "Workbook: outputs\实时更新\ETF资金流复盘_实时更新.xlsx"
} else {
    Write-Warning "Spreadsheet runtime is unavailable. CSV reports were updated; workbook rebuild was skipped."
}

Write-Host "Done: outputs\实时更新"
