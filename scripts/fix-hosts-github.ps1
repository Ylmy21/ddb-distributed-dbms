# Comment out 127.0.0.1 hijack lines for GitHub domains (backup first)
# Restorable: copy hosts.bak-ddb back
$hostsPath = 'C:\Windows\System32\drivers\etc\hosts'
Copy-Item $hostsPath "$hostsPath.bak-ddb" -Force
$lines = Get-Content $hostsPath
$changed = 0
$out = foreach ($line in $lines) {
    if ($line -match '^\s*127\.0\.0\.1\s+\S*(github|githubassets)') {
        $changed++
        '# [ddb-disabled] ' + $line
    } else { $line }
}
Set-Content $hostsPath -Value $out
ipconfig /flushdns | Out-Null
Write-Host "disabled $changed hijack lines; backup at hosts.bak-ddb"
