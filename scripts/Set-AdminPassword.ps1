$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
npm run manage -- check-db
if ($LASTEXITCODE -ne 0) { throw 'Run npm run dev and wait for HAL CINEMA ready. Password setup was not started.' }
npm run manage -- admin --email 'admin@halcinema.example' --name 'HAL CINEMA管理者'
if ($LASTEXITCODE -ne 0) { throw 'Admin password setup did not complete.' }
