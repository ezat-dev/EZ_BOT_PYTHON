# 챗봇 서버(Windows)에서 수집기 API 접속 확인. 키는 화면에 출력하지 않습니다.
#   powershell -ExecutionPolicy Bypass -File connection-test.ps1 [-Base http://192.168.1.102:8090] [-KeyFile ..\secret\read-api-chatbot.key]
param(
    [string]$Base = 'http://192.168.1.102:8090',
    [string]$KeyFile = (Join-Path $PSScriptRoot '..\secret\read-api-chatbot.key')
)
$ErrorActionPreference = 'Stop'
$key = if ($env:BIGDATA_API_KEY) { $env:BIGDATA_API_KEY } else { (Get-Content $KeyFile -TotalCount 1).Trim() }
$h = @{ Authorization = "Bearer $key" }

Write-Host "1) 포트 확인 $Base"
$u = [Uri]$Base
$t = Test-NetConnection -ComputerName $u.Host -Port $u.Port -WarningAction SilentlyContinue
if (-not $t.TcpTestSucceeded) { Write-Host "   실패: $($u.Host):$($u.Port) 에 연결 안 됨 - 수집기 PC 방화벽(8090)과 네트워크를 확인하세요" -ForegroundColor Red; exit 1 }
Write-Host "   OK"

Write-Host "2) 구조 조회 /api/v1/hierarchy"
$hi = Invoke-RestMethod -Headers $h "$Base/api/v1/hierarchy"
$hi.plcs | Select-Object equipId, role, unitId, groupId, connected, tagCount | Format-Table -AutoSize

Write-Host "3) 현재값 조회 (첫 PLC, 태그 5개)"
$p = $hi.plcs | Where-Object collecting | Select-Object -First 1
$tags = Invoke-RestMethod -Headers $h "$Base/api/v1/tags?equip=$($p.equipId)"
$addr = ($tags.tags | Select-Object -First 5 | ForEach-Object address) -join ','
$v = Invoke-RestMethod -Headers $h "$Base/api/v1/values?equip=$($p.equipId)&address=$([Uri]::EscapeDataString($addr))"
$v.values | Select-Object address, name, value, quality, @{ n = 'time'; e = { if ($_.ts) { [DateTimeOffset]::FromUnixTimeMilliseconds($_.ts).ToLocalTime().ToString('HH:mm:ss') } } } | Format-Table -AutoSize
Write-Host "완료: API 연결 정상" -ForegroundColor Green
