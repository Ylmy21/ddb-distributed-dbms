# One-time setup: restricted SSH tunnel access for teammate (run as Administrator)
# 1) Install + start Windows OpenSSH Server (auto start)
# 2) Create restricted local user ddbmate (non-admin, random password -> gitignored txt)
# 3) Harden sshd_config: only ddbmate; no TTY/agent/X11; local port-forward only; ForceCommand=sleep
# 4) Firewall: port 22 allowed only from campus subnet 59.66.0.0/16 (narrow to teammate IP later)
# 5) Keep existing CampusFix block rules untouched
$ErrorActionPreference = 'Stop'
Start-Transcript -Path "$PSScriptRoot\..\ssh-setup.log" -Force
$log = @()

# ---- 1) OpenSSH Server ----
$cap = Get-WindowsCapability -Online | Where-Object { $_.Name -like 'OpenSSH.Server*' }
if ($cap.State -ne 'Installed') {
    $null = Add-WindowsCapability -Online -Name $cap.Name
    $log += "OpenSSH Server: installed"
} else { $log += "OpenSSH Server: already installed" }
Set-Service sshd -StartupType Automatic
Start-Service sshd
$log += "sshd: running, auto-start"

# ---- 2) restricted account ----
$pwd1 = -join ((48..57) + (65..90) + (97..122) * 3 | Get-Random -Count 24 | ForEach-Object {[char]$_})
if (-not (Get-LocalUser -Name 'ddbmate' -ErrorAction SilentlyContinue)) {
    New-LocalUser -Name 'ddbmate' `
        -Password (ConvertTo-SecureString $pwd1 -AsPlainText -Force) `
        -PasswordNeverExpires -FullName 'DBMS teammate (tunnel only)' | Out-Null
    $log += "user ddbmate: created"
} else {
    Set-LocalUser -Name 'ddbmate' -Password (ConvertTo-SecureString $pwd1 -AsPlainText -Force)
    $log += "user ddbmate: password rotated"
}

# ---- 3) sshd_config hardening ----
$cfg = 'C:\ProgramData\ssh\sshd_config'
$content = Get-Content $cfg -Raw
if ($content -notmatch 'AllowUsers ddbmate') {
    $globalAdd = "`n# --- ddb teammate tunnel-only (auto) ---`nAllowUsers ddbmate`n"
    $matchAdd = "Match User ddbmate`n    AllowTcpForwarding local`n    AllowAgentForwarding no`n    X11Forwarding no`n    PermitTTY no`n    PermitTunnel no`n    ForceCommand powershell -Command Start-Sleep -Seconds 86400`n"
    if ($content -match '(?s)^(.*?)(\r?\nMatch Group administrators.*)$') {
        $new = $Matches[1] + $globalAdd + "`n" + $Matches[2] + "`n" + $matchAdd
    } else {
        $new = $content + $globalAdd + "`n" + $matchAdd
    }
    Set-Content $cfg -Value $new -NoNewline
    $log += "sshd_config: hardened"
}
Restart-Service sshd

# ---- 4) firewall: 22 campus-only ----
if (-not (Get-NetFirewallRule -DisplayName 'ddb teammate ssh (campus)' -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName 'ddb teammate ssh (campus)' -Direction Inbound -Action Allow `
        -Protocol TCP -LocalPort 22 -RemoteAddress 59.66.0.0/16 | Out-Null
}
if (Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue) {
    Set-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -RemoteAddress 59.66.0.0/16
}
$log += "firewall: 22 -> 59.66.0.0/16 only"

# ---- 5) credentials to gitignored file ----
$cred = "$PSScriptRoot\..\teammate-ssh-credentials.txt"
"ddbmate / $pwd1  (rotated $(Get-Date -Format 'yyyy-MM-dd HH:mm'))" | Set-Content $cred -Encoding UTF8
$log += "credentials -> teammate-ssh-credentials.txt (gitignored)"

$log | ForEach-Object { Write-Host $_ }
Write-Host 'ALL DONE'
Stop-Transcript
