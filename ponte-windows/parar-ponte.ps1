# Para a ponte (supervisor, protheus-mcp e túnel). Para voltar: Start-ScheduledTask -TaskName "Protheus Ponte"
Stop-ScheduledTask -TaskName 'Protheus Ponte' -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process | Where-Object {
    ($_.Name -eq 'powershell.exe' -and $_.CommandLine -like '*iniciar-ponte.ps1*') -or
    ($_.Name -eq 'python.exe'     -and $_.CommandLine -like '*server.py*--http*') -or
    ($_.Name -eq 'ssh.exe'        -and $_.CommandLine -like '*ponte@*')
} | ForEach-Object {
    Write-Output "Parando $($_.Name) (pid $($_.ProcessId))"
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}
