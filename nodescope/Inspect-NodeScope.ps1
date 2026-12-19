# 只读取指定文件和近 24 小时与其文件名匹配的事件。不会运行 EXE 或修改下载标记。
param([Parameter(Mandatory)][string]$File)
$ErrorActionPreference = 'Stop'
$exe = Get-Item -LiteralPath $File
$sig = Get-AuthenticodeSignature -LiteralPath $exe.FullName
$zone = Get-Content -LiteralPath $exe.FullName -Stream Zone.Identifier -ErrorAction SilentlyContinue |
    Where-Object { $_ -match '^ZoneId=\d+$' }
$since = (Get-Date).AddDays(-1)
$logs = 'Application', 'Microsoft-Windows-CodeIntegrity/Operational',
        'Microsoft-Windows-AppLocker/EXE and DLL', 'Microsoft-Windows-Windows Defender/Operational',
        'Microsoft-Windows-SmartScreen/Debug'
$events = foreach ($log in $logs) {
    try {
        Get-WinEvent -FilterHashtable @{LogName=$log; StartTime=$since} -ErrorAction Stop |
            Where-Object { $_.Message -and $_.Message.Contains($exe.Name) } |
            Select-Object -First 10 TimeCreated, LogName, ProviderName, Id, RecordId,
                @{Name='Codes';Expression={ [regex]::Matches($_.Message, '(?i)\b0x[0-9a-f]{8}\b').Value }}
    } catch {
        # 通道未启用、无记录或无权读取均不能推断为放行。
        [pscustomobject]@{LogName=$log; QueryError=$_.FullyQualifiedErrorId}
    }
}
[pscustomobject]@{
    FileName=$exe.Name
    SHA256=(Get-FileHash -LiteralPath $exe.FullName -Algorithm SHA256).Hash
    OS=[Environment]::OSVersion.VersionString
    Zone=$zone
    Authenticode=$sig.Status.ToString()
    AuthenticodeMessage=$sig.StatusMessage.Replace($exe.FullName, $exe.Name)
    Signer=$sig.SignerCertificate.Thumbprint
    TimestampSigner=$sig.TimeStamperCertificate.Thumbprint
    MatchingEvents=@($events)
} | ConvertTo-Json -Depth 4
