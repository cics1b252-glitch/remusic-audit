param([string]$InputFile)
$ErrorActionPreference = 'Stop'

$root = Split-Path $PSScriptRoot -Parent
if ([IO.Path]::GetPathRoot($root) -ne 'D:\') { throw 'O app deve permanecer em D:.' }

$state = Join-Path $root 'outputs\real_music\playback'
New-Item -ItemType Directory -Force $state | Out-Null

Add-Type -AssemblyName System.Windows.Forms
if (-not $InputFile) {
    $dlg = New-Object Windows.Forms.OpenFileDialog
    $dlg.Title = 'Escolha a musica para extrair o playback'
    $dlg.Filter = 'Audio (*.wav;*.mp3;*.m4a;*.flac;*.ogg)|*.wav;*.mp3;*.m4a;*.flac;*.ogg|Todos (*.*)|*.*'
    if ($dlg.ShowDialog() -ne [Windows.Forms.DialogResult]::OK) { exit 0 }
    $InputFile = $dlg.FileName
}
if (-not (Test-Path -LiteralPath $InputFile)) { throw "Arquivo nao encontrado: $InputFile" }

$ff = 'C:\ffmpeg\bin\ffmpeg.exe'
if (-not (Test-Path $ff)) {
    $c = Get-Command ffmpeg -ErrorAction SilentlyContinue
    if (-not $c) { throw 'ffmpeg nao encontrado.' }
    $ff = $c.Source
}

$base = [IO.Path]::GetFileNameWithoutExtension($InputFile) -replace '[^\w\-]', '_'
if (-not $base) { $base = 'musica' }
$wav = Join-Path $state ("source_$base.wav")

Write-Host "1/3 Convertendo para WAV 48 kHz..."
& $ff -y -hide_banner -loglevel error -i $InputFile -ar 48000 -ac 2 -c:a pcm_s16le $wav
if (-not (Test-Path $wav)) { throw 'Falha ao converter o audio.' }

$py = 'D:\FERRAMENTAS\venvs\demucs\Scripts\python.exe'
if (-not (Test-Path $py)) { throw 'Demucs nao instalado em D:\FERRAMENTAS\venvs\demucs.' }

$env:TORCH_HOME = 'D:\FERRAMENTAS\torch-cache'
$env:HF_HOME = 'D:\FERRAMENTAS\hf-cache'
$env:TEMP = 'D:\FERRAMENTAS\Temp'; $env:TMP = $env:TEMP
$dem = Join-Path $state 'demucs'

Write-Host "2/3 Separando voz e instrumental (htdemucs, CPU)..."
& $py -m demucs --two-stems=vocals -n htdemucs -o $dem $wav
if ($LASTEXITCODE -ne 0) { throw 'Demucs falhou.' }

$nv = Get-ChildItem $dem -Recurse -Filter no_vocals.wav | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $nv) { throw 'Stem instrumental nao encontrado.' }

Write-Host "3/3 Preparando playback..."
$outInstrumental = Join-Path $state ($base + '_instrumental.wav')
$outVocals = Join-Path $state ($base + '_vocals.wav')
& $ff -y -hide_banner -loglevel error -i $nv.FullName -ar 48000 -ac 2 -c:a pcm_s16le $outInstrumental
$voc = Get-ChildItem $dem -Recurse -Filter vocals.wav | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($voc) { & $ff -y -hide_banner -loglevel error -i $voc.FullName -ar 48000 -ac 2 -c:a pcm_s16le $outVocals }

Write-Host ''
Write-Host "PLAYBACK_FIEL_OK"
Write-Host "Instrumental: $outInstrumental"
Write-Host "Voz separada: $outVocals"
Start-Process explorer.exe -ArgumentList ('/select,"' + $outInstrumental + '"')
