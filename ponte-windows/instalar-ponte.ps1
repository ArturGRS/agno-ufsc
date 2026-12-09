<#
Instala a ponte Protheus neste PC (não precisa de administrador). Pode rodar de novo sem problema.

  .\instalar-ponte.ps1                      -> prepara Python, chave SSH e token (sem VPS ainda)
  .\instalar-ponte.ps1 -VpsHost 1.2.3.4     -> idem + grava a VPS e cria a tarefa que sobe no logon

Arquivos locais (fora do OneDrive/git): %LOCALAPPDATA%\ProtheusPonte
#>
param(
    [string]$VpsHost,
    [int]$PortaSsh = 2222,
    # Nomes:porta pelos quais o agente chama a ponte, além de "ponte:8765" (ex.: "work_ponte:8765")
    [string]$HostsExtra = ''
)
$ErrorActionPreference = 'Stop'

$Base     = Join-Path $env:LOCALAPPDATA 'ProtheusPonte'
$Repo     = Split-Path -Parent $PSScriptRoot
$PastaMcp = Join-Path $Repo 'protheus-mcp'
$Venv     = Join-Path $Base 'venv'
$Chave    = Join-Path $Base 'ponte_ed25519'
$EnvMcp   = Join-Path $PastaMcp '.env'
$Utf8     = New-Object System.Text.UTF8Encoding($false)

New-Item -ItemType Directory -Force (Join-Path $Base 'logs') | Out-Null

# 1. Python + dependências do protheus-mcp
if (-not (Test-Path (Join-Path $Venv 'Scripts\python.exe'))) {
    $py = @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe") |
          Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $py) { throw 'Python não encontrado. Instale: winget install --id Python.Python.3.12 -e --scope user' }
    & $py -m venv $Venv
}
& (Join-Path $Venv 'Scripts\python.exe') -m pip install --quiet --disable-pip-version-check -r (Join-Path $PastaMcp 'requirements.txt')
Write-Output '[OK] Python e dependências'

# 2. Chave SSH da ponte (sem senha: a tarefa sobe sozinha)
if (-not (Test-Path $Chave)) {
    & ssh-keygen.exe -q -t ed25519 -N '""' -C 'protheus-ponte' -f $Chave
}
Write-Output "[OK] Chave SSH: $Chave.pub"

# 3. .env do protheus-mcp com token
if (-not (Test-Path $EnvMcp)) { Copy-Item (Join-Path $PastaMcp '.env.example') $EnvMcp }
$texto = [IO.File]::ReadAllText($EnvMcp)
if ($texto -notmatch '(?m)^MCP_TOKEN=\S{24,}') {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $token = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
    if ($texto -match '(?m)^MCP_TOKEN=') { $texto = $texto -replace '(?m)^MCP_TOKEN=.*$', "MCP_TOKEN=$token" }
    else { $texto += "`r`nMCP_TOKEN=$token`r`n" }
    [IO.File]::WriteAllText($EnvMcp, $texto, $Utf8)
    Write-Output '[OK] MCP_TOKEN gerado no protheus-mcp\.env'
} else {
    Write-Output '[OK] MCP_TOKEN já existe no protheus-mcp\.env'
}
if ($texto -match '(?m)^PROTHEUS_PASSWORD=\s*$') {
    Write-Output '[PENDENTE] Preencha PROTHEUS_PASSWORD (e confira usuário/banco) em:'
    Write-Output "           $EnvMcp"
}

# 4. VPS + tarefa agendada (sobe no logon deste usuário)
if ($VpsHost) {
    [IO.File]::WriteAllText((Join-Path $Base 'ponte.conf'), "VPS_HOST=$VpsHost`r`nVPS_PORTA_SSH=$PortaSsh`r`nHOSTS_EXTRA=$HostsExtra`r`n", $Utf8)
    $script = Join-Path $PSScriptRoot 'iniciar-ponte.ps1'
    $acao = New-ScheduledTaskAction -Execute 'powershell.exe' `
        -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
    $gatilho = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
    $config = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable
    Register-ScheduledTask -TaskName 'Protheus Ponte' -Action $acao -Trigger $gatilho -Settings $config `
        -Description 'Túnel do protheus-mcp até a VPS do Agno' -Force | Out-Null
    Write-Output "[OK] Tarefa 'Protheus Ponte' criada (sobe no logon). VPS: ${VpsHost}:$PortaSsh"
    Write-Output "     Iniciar agora: Start-ScheduledTask -TaskName 'Protheus Ponte'"
} else {
    Write-Output '[PENDENTE] Quando a VPS estiver no ar, rode de novo com -VpsHost <IP ou domínio da VPS>'
}

Write-Output ''
Write-Output 'No .env da VPS (agno-os/.env):'
Write-Output "  PONTE_CHAVE_PUBLICA = conteúdo de $Chave.pub"
Write-Output "  MCP_TOKEN           = o mesmo MCP_TOKEN de $EnvMcp"
