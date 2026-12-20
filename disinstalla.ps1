# Disinstalla l'Anonimizzatore installato con installa.ps1.
# Uso, in PowerShell:
#   irm https://raw.githubusercontent.com/cpierluigi/anonimizzatore/main/disinstalla.ps1 | iex
# Toglie: la cartella del programma (%USERPROFILE%\Anonimizzatore, oppure $env:ANONIMIZZATORE_CARTELLA),
# l'ambiente Python e il modello in %LOCALAPPDATA%\Anonimizzatore_personale, l'icona sul Desktop e nel menu Start.
# NON toglie Python (se l'ha installato INSTALLA.bat si toglie da Impostazioni > App) ne' i documenti che hai
# creato con il programma (sono nella cartella Download).
$ErrorActionPreference = 'Stop'
$dest = if ($env:ANONIMIZZATORE_CARTELLA) { $env:ANONIMIZZATORE_CARTELLA } else { Join-Path $env:USERPROFILE 'Anonimizzatore' }
$dati = Join-Path $env:LOCALAPPDATA 'Anonimizzatore_personale'
$icone = @(foreach ($dove in 'Desktop', 'Programs') {
    $base = [Environment]::GetFolderPath($dove)
    if (-not [string]::IsNullOrWhiteSpace($base)) {
        $l = Join-Path $base 'Anonimizzatore.lnk'
        if (Test-Path -LiteralPath $l) { $l }
    }
})

# la cartella si cancella solo se e' davvero un'installazione: c'e' il segno lasciato da installa.ps1,
# oppure (installazioni piu' vecchie) ci sono i file principali del programma
$programma = (Test-Path (Join-Path $dest '.installato_da_anonimizzatore')) -or
    ((Test-Path (Join-Path $dest 'app.py')) -and (Test-Path (Join-Path $dest 'documenti.py')) -and (Test-Path (Join-Path $dest 'AVVIA.bat')))
if ((Test-Path $dest) -and -not $programma) {
    Write-Host "La cartella $dest non contiene l'Anonimizzatore: non la tocco."; $dest = $null
}
if ($dest -and (Test-Path (Join-Path $dest '.git'))) {
    Write-Host "La cartella $dest e' una copia di sviluppo (git): non la tocco. Cancellala a mano se vuoi."; $dest = $null
}
# documenti tuoi salvati dentro la cartella del programma: non si toccano
$tuoi = @()
if ($dest -and $programma) {
    $cartelle = 'modello', 'modello_scaricamento', 'privacy-filter', 'tessdata', 'test', 'pubblico', 'venv', '.venv', '.git', '.github', '__pycache__'
    $tipi = '.py', '.pyc', '.js', '.css', '.html', '.bat', '.ps1', '.md', '.ico', '.json', '.tmp', '.log', '.lock'
    $tuoi = @(Get-ChildItem -LiteralPath $dest -Force | Where-Object {
        if ($_.PSIsContainer) { $cartelle -notcontains $_.Name -and $_.Name -notlike '*_vecchio_*' }
        else { -not ($_.Name.StartsWith('.') -or $tipi -contains $_.Extension -or $_.Name -eq 'LICENSE' -or
                     $_.Name -match '^(LEGGIMI|requirements|registro).*\.txt$') }
    })
}
$cosa = @()
if ($dest -and $programma) { $cosa += "  - il programma: $dest (comprese le tue liste 'copri sempre / non coprire mai')" }
if (Test-Path $dati)       { $cosa += "  - ambiente Python, modello e registro: $dati" }
foreach ($l in $icone)     { $cosa += "  - l'icona: $l" }
if (-not $cosa) { Write-Host "L'Anonimizzatore non risulta installato su questo PC: niente da togliere."; return }

Write-Host "`nVerranno CANCELLATI per sempre:"; $cosa | ForEach-Object { Write-Host $_ }
if ($tuoi) {
    Write-Host "`nNON tocco questi file, che non sono del programma (restano in $dest):"
    $tuoi | ForEach-Object { Write-Host "  - $($_.Name)" }
}
# la conferma si chiede SEMPRE (nessuna variabile la salta)
$r = Read-Host "`nScrivi SI (maiuscolo) per confermare"
if ($r -cne 'SI') { Write-Host "Annullato: non ho cancellato nulla."; return }

# 1) spengo il programma se e' acceso
$porta = if ($env:ANONIMIZZATORE_PORTA) { $env:ANONIMIZZATORE_PORTA } else { 8771 }
try { Invoke-WebRequest -Uri "http://127.0.0.1:$porta/chiudi" -Method Post -UseBasicParsing -TimeoutSec 3 | Out-Null; Start-Sleep 2 } catch {}
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
    Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($dati.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase) } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 1

# 2) cancello (anche i file in sola lettura)
$rimasto = $false
function Remove-Cartella($p) {
    if (-not (Test-Path $p)) { return }
    Get-ChildItem -LiteralPath $p -Recurse -Force -ErrorAction SilentlyContinue |
        ForEach-Object { try { $_.Attributes = 'Normal' } catch {} }
    Remove-Item -LiteralPath $p -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path $p) { $script:rimasto = $true; Write-Host "Non sono riuscito a cancellare tutto $p (forse un file e' aperto): riprova dopo aver riavviato il PC." }
    else { Write-Host "Cancellato: $p" }
}
if ($dest -and $programma) {
    Set-Location $env:USERPROFILE
    if ($tuoi) {
        $nomi = $tuoi | ForEach-Object { $_.Name }
        Get-ChildItem -LiteralPath $dest -Force | Where-Object { $nomi -notcontains $_.Name } | ForEach-Object { Remove-Cartella $_.FullName }
    } else { Remove-Cartella $dest }
}
Remove-Cartella $dati
foreach ($l in $icone) {
    Remove-Item -LiteralPath $l -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $l) { $rimasto = $true; Write-Host "Non sono riuscito a cancellare l'icona $l" }
    else { Write-Host "Cancellata l'icona: $l" }
}
if ($rimasto) { Write-Host "`nATTENZIONE: e' rimasto qualcosa (vedi sopra). Riavvia il PC e lancia di nuovo la disinstallazione." }
else { Write-Host "`nFatto: l'Anonimizzatore e' stato tolto da questo PC." }
if ($tuoi) { Write-Host "I tuoi file sono ancora in: $dest" }
