# Copy of the daily server backup on this laptop (the only copy outside the server).
#
# Runs every day from the Windows task "olymp-pull-backups" (scripts/laptop/install_pull_task.ps1), or by hand:
#   powershell -ExecutionPolicy Bypass -File scripts\laptop\pull_backups.ps1
# Needs the OshSU network and `ssh olymp.oshsu.kg` working with a key (admin, sudo without a password).
# Outside the university network it only writes "not reachable" to the log and exits.
#
# Kept in D:\olymp-backups\daily (OLYMP_PULL_DIR):
#   db-*.dump        - every daily database dump, the last 30 (7 MB each);
#   problems-*.tgz, media-*.tgz, redis-*.rdb - only the newest of each (problems alone is 1.6 GB).
# A file is kept only when its SHA-256 equals the one on the server.
$ErrorActionPreference = 'Stop'
$Server = if ($env:OLYMP_PULL_HOST) { $env:OLYMP_PULL_HOST } else { 'olymp.oshsu.kg' }
$Dest = if ($env:OLYMP_PULL_DIR) { $env:OLYMP_PULL_DIR } else { 'D:\olymp-backups\daily' }
$KeepDb = 30
$Remote = '/var/backups/olymp/daily'
$Log = Join-Path $Dest 'pull.log'

New-Item -ItemType Directory -Force -Path $Dest | Out-Null
function Write-Log([string]$Text) {
    $line = '[{0}] {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Text
    Add-Content -Path $Log -Value $line -Encoding UTF8
    Write-Output $line
}

# Lines "<sha256>  <name>" of the finished copies on the server.
$list = & ssh -o BatchMode=yes -o ConnectTimeout=15 $Server "sudo -n sh -c 'cd $Remote && sha256sum db-*.dump problems-*.tgz media-*.tgz redis-*.rdb 2>/dev/null'"
if ($LASTEXITCODE -ne 0 -or -not $list) {
    Write-Log "server $Server not reachable or no backups there, nothing copied"
    exit 0
}

$failed = 0
foreach ($row in $list) {
    $hash, $name = $row -split '\s+', 2
    if ($name -notmatch '^(db|problems|media|redis)-\d{8}-\d{4}\.(dump|tgz|rdb)$') { continue }
    $target = Join-Path $Dest $name
    if ((Test-Path $target) -and ((Get-FileHash $target -Algorithm SHA256).Hash -eq $hash.ToUpper())) { continue }
    $part = "$target.part"
    # cmd keeps the bytes as they are; a PowerShell redirect would turn them into text.
    cmd /c "ssh -o BatchMode=yes $Server ""sudo -n cat $Remote/$name"" > ""$part"""
    if ($LASTEXITCODE -eq 0 -and (Get-FileHash $part -Algorithm SHA256).Hash -eq $hash.ToUpper()) {
        Move-Item -Force $part $target
        Write-Log "copied $name ($([math]::Round((Get-Item $target).Length / 1MB, 1)) MB), checksum ok"
    } else {
        Remove-Item -Force -ErrorAction SilentlyContinue $part
        Write-Log "ERROR: $name was not copied correctly, the older copies stay"
        $failed++
    }
}
if ($failed) { exit 1 }

# Rotation only after every new file is here and checked.
$dumps = Get-ChildItem $Dest -Filter 'db-*.dump' | Where-Object Name -match '^db-\d{8}-\d{4}\.dump$' | Sort-Object Name
$dumps | Select-Object -SkipLast $KeepDb | ForEach-Object { Remove-Item $_.FullName; Write-Log "removed the old dump $($_.Name)" }
foreach ($kind in 'problems', 'media', 'redis') {
    $files = Get-ChildItem $Dest | Where-Object Name -match "^$kind-\d{8}-\d{4}\.(tgz|rdb)$" | Sort-Object Name
    $files | Select-Object -SkipLast 1 | ForEach-Object { Remove-Item $_.FullName; Write-Log "removed the older $($_.Name)" }
}
Write-Log 'done'
