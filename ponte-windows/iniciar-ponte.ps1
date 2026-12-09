# Ponte Protheus: mantém no ar o protheus-mcp (HTTP só em 127.0.0.1) e o túnel SSH até a VPS.
# Religa qualquer um dos dois se cair. Iniciado pela tarefa agendada "Protheus Ponte" (instalar-ponte.ps1).
$ErrorActionPreference = 'Stop'

$Base       = Join-Path $env:LOCALAPPDATA 'ProtheusPonte'
$Repo       = Split-Path -Parent $PSScriptRoot
$PastaMcp   = Join-Path $Repo 'protheus-mcp'
$Python     = Join-Path $Base 'venv\Scripts\python.exe'
$Chave      = Join-Path $Base 'ponte_ed25519'
$KnownHosts = Join-Path $Base 'known_hosts'
$PastaLogs  = Join-Path $Base 'logs'
$Log        = Join-Path $PastaLogs 'ponte.log'
$PortaMcp   = 8765

New-Item -ItemType Directory -Force $PastaLogs | Out-Null

function Write-Log([string]$texto) {
    "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $texto" | Add-Content -Path $Log -Encoding utf8
}

function Read-Conf([string]$arquivo) {
    $c = @{}
    if (Test-Path $arquivo) {
        foreach ($l in Get-Content $arquivo) {
            if ($l -match '^\s*([A-Z_]+)\s*=\s*(.*?)\s*$') { $c[$Matches[1]] = $Matches[2] }
        }
    }
    return $c
}

# Uma instância só
$mutex = New-Object System.Threading.Mutex($false, 'Local\ProtheusPonte')
if (-not $mutex.WaitOne(0)) { exit 0 }

$conf = Read-Conf (Join-Path $Base 'ponte.conf')
if (-not $conf['VPS_HOST']) { Write-Log 'ERRO: VPS_HOST ausente em ponte.conf. Rode instalar-ponte.ps1 -VpsHost ...'; exit 1 }
$VpsHost  = $conf['VPS_HOST']
$PortaSsh = if ($conf['VPS_PORTA_SSH']) { $conf['VPS_PORTA_SSH'] } else { '2222' }

# Ambiente do protheus-mcp. Estas variáveis vencem o .env, então ele nunca escuta fora desta máquina.
$env:MCP_HOST             = '127.0.0.1'
$env:MCP_PORTA            = "$PortaMcp"
$env:MCP_HOSTS_PERMITIDOS = "ponte:$PortaMcp,127.0.0.1:$PortaMcp,localhost:$PortaMcp"
# Nome interno da ponte na VPS, se não for "ponte" (ex.: Easypanel App: work_ponte:8765)
if ($conf['HOSTS_EXTRA']) { $env:MCP_HOSTS_PERMITIDOS += ",$($conf['HOSTS_EXTRA'])" }
$env:PASTA_LOGS           = $PastaLogs

$argsSsh = @(
    '-N', '-T',
    '-i', "`"$Chave`"",
    '-p', $PortaSsh,
    '-o', 'BatchMode=yes',
    '-o', 'ExitOnForwardFailure=yes',
    '-o', 'ServerAliveInterval=30',
    '-o', 'ServerAliveCountMax=3',
    '-o', 'StrictHostKeyChecking=accept-new',
    '-o', "UserKnownHostsFile=`"$KnownHosts`"",
    '-R', "0.0.0.0:${PortaMcp}:127.0.0.1:${PortaMcp}",
    "ponte@$VpsHost"
) -join ' '

Write-Log "Ponte iniciando: VPS $VpsHost porta $PortaSsh"
$mcp = $null
$ssh = $null
while ($true) {
    if (-not $mcp -or $mcp.HasExited) {
        if ($mcp) { Write-Log "MCP parou (código $($mcp.ExitCode)); religando" }
        $mcp = Start-Process -FilePath $Python -ArgumentList "`"$(Join-Path $PastaMcp 'server.py')`" --http" `
            -WorkingDirectory $PastaMcp -NoNewWindow -PassThru `
            -RedirectStandardOutput (Join-Path $PastaLogs 'mcp-saida.log') `
            -RedirectStandardError (Join-Path $PastaLogs 'mcp-erros.log')
        Write-Log "MCP no ar (pid $($mcp.Id)) em http://127.0.0.1:$PortaMcp/mcp"
        Start-Sleep -Seconds 3
    }
    if (-not $ssh -or $ssh.HasExited) {
        if ($ssh) { Write-Log "Túnel caiu (código $($ssh.ExitCode)); religando" }
        $ssh = Start-Process -FilePath 'ssh.exe' -ArgumentList $argsSsh -NoNewWindow -PassThru `
            -RedirectStandardOutput (Join-Path $PastaLogs 'tunel-saida.log') `
            -RedirectStandardError (Join-Path $PastaLogs 'tunel-erros.log')
        Write-Log "Túnel aberto (pid $($ssh.Id))"
    }
    Start-Sleep -Seconds 10
}
