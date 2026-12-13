param([switch]$Check, [string]$ImportTest)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
if ([IO.Path]::GetPathRoot($root) -ne 'D:\') { throw 'Aplicativo deve permanecer em D:.' }
$state=Join-Path $root 'outputs\personal_app'
New-Item -ItemType Directory -Force -Path $state | Out-Null
$env:TEMP=Join-Path $state 'ui_tmp'; $env:TMP=$env:TEMP; $env:TMPDIR=$env:TEMP
New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
$env:PYTHONDONTWRITEBYTECODE='1'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$py=Join-Path $root '.venv-acestep15\portable\python_embeded\python.exe'
$form=New-Object Windows.Forms.Form
$form.Text='REMUSIC - Criacao musical'; $form.Size=New-Object Drawing.Size(1000,910)
$form.StartPosition='CenterScreen'; $form.AutoScroll=$true
function LabelAt($text,$x,$y,$w=900) {
    $c=New-Object Windows.Forms.Label; $c.Text=$text; $c.SetBounds($x,$y,$w,22); $form.Controls.Add($c)
}
function TextAt($text,$x,$y,$w=900,$h=26) {
    $c=New-Object Windows.Forms.TextBox; $c.Text=$text; $c.SetBounds($x,$y,$w,$h)
    $c.Multiline=($h -gt 26); if($c.Multiline){$c.ScrollBars='Vertical'}
    $form.Controls.Add($c); return $c
}
function ComboAt($items,$x,$y,$w) {
    $c=New-Object Windows.Forms.ComboBox; $c.DropDownStyle='DropDownList'
    $c.Items.AddRange([object[]]$items); $c.SetBounds($x,$y,$w,28); if($c.Items.Count){$c.SelectedIndex=0}
    $form.Controls.Add($c); return $c
}
function ButtonAt($text,$x,$y,$w,$action) {
    $c=New-Object Windows.Forms.Button; $c.Text=$text; $c.SetBounds($x,$y,$w,30)
    $c.Add_Click($action); $form.Controls.Add($c); return $c
}
LabelAt 'Tarefa' 20 12 350
LabelAt 'Objetivo: sem canto. O modelo pode falhar; confirme por escuta.' 400 12 540
$mode=ComboAt @('Text-to-Music - sem fonte','Cover - com fonte') 20 36 350
$instrumental=New-Object Windows.Forms.CheckBox; $instrumental.Text='Instrumental (sem letra / sem voz)'
$instrumental.SetBounds(400,36,360,28); $instrumental.Checked=$true; $form.Controls.Add($instrumental)
LabelAt 'Prompt musical (com instrumentos e instrucao instrumental: ate 511 caracteres)' 20 76
$caption=TextAt '' 20 100 920 60
LabelAt 'Instrumentos desejados (adicionados ao prompt; nao gera pistas separadas)' 20 167
$instruments=TextAt '' 20 190 920
LabelAt 'Duracao 10-600 s | Seed | BPM (vazio=auto) | Key (ex.: D major) | Compasso | Idioma vocal' 20 225
$duration=TextAt '60' 20 250 120; $seed=TextAt '42' 150 250 120
$bpm=TextAt '' 280 250 120; $key=TextAt '' 410 250 170
$signature=ComboAt @('','2','3','4','6') 590 250 100
$language=TextAt 'unknown' 710 250 230
LabelAt 'Letra propria (somente no modo vocal; limpa ao ativar instrumental)' 20 286
$lyrics=TextAt '' 20 310 920 85
LabelAt 'Cover: use Procurar | Inicio (s) | Forca (0.3 fiel; 0.8 copia) | Preencha Key/BPM para nao transpor' 20 405
$source=TextAt '' 20 430 515; $start=TextAt '0' 650 430 140; $strength=TextAt '0.5' 800 430 140
$sourceBrowse=New-Object Windows.Forms.Button; $sourceBrowse.Text='Procurar...'; $sourceBrowse.SetBounds(540,430,100,26); $form.Controls.Add($sourceBrowse)
LabelAt 'Modelo instalado e suportado | Passos (1-20) | Shift (1-5) | Metodo | Normalizacao dB (-12 a 0)' 20 466
$model=ComboAt @() 20 490 300
$checkpoint=Join-Path $root '.venv-acestep15\portable\checkpoints\acestep-v15-turbo'
if ((Test-Path (Join-Path $checkpoint 'model.safetensors')) -and (Test-Path (Join-Path $checkpoint 'config.json')) -and (Test-Path (Join-Path $checkpoint 'silence_latent.pt'))) {
    [void]$model.Items.Add('acestep-v15-turbo'); $model.SelectedIndex=0
}
$steps=TextAt '8' 330 490 110; $shift=TextAt '1' 450 490 110
$method=ComboAt @('ode','sde') 570 490 130; $normalization=TextAt '-1' 710 490 230
LabelAt 'CPU / WAV / uma amostra / LM desligado. CFG e ADG nao suportados pelo Turbo.' 20 526
$script:process=$null; $script:runResult=$null; $script:player=$null
$script:request=$null; $script:out=$null; $script:payload=$null; $script:updating=$false
function Invalidate-Preview {
    $script:payload=$null
    if(-not $script:process){Clear-Playback}
    if ($preview) { $preview.Text='Previa desatualizada. Clique Visualizar payload para conferir o pedido atual.' }
}
function Clear-Playback {
    if($script:player){$script:player.Stop(); $script:player.Dispose(); $script:player=$null}
    $script:runResult=$null
}
function Update-Mode {
    $cover=$mode.SelectedIndex -eq 1
    $source.Enabled=$cover; $sourceBrowse.Enabled=$cover; $start.Enabled=$cover; $strength.Enabled=$cover
    if(-not $cover){$source.Text=''; $start.Text='0'; $strength.Text='0.5'}
    $lyrics.Enabled=-not $instrumental.Checked; $language.Enabled=-not $instrumental.Checked
    if($instrumental.Checked){$lyrics.Text=''; $language.Text='unknown'}
    Clear-Playback; Invalidate-Preview
}
function Enable-Editing($enabled) {
    foreach($c in @($mode,$instrumental,$caption,$instruments,$lyrics,$source,$sourceBrowse,$start,$strength,$duration,$seed,$bpm,$key,$signature,$language,$model,$steps,$shift,$method,$normalization,$preset,$view,$generate)) {
        if($c){$c.Enabled=$enabled}
    }
    if($enabled){
        $cover=$mode.SelectedIndex -eq 1
        $source.Enabled=$cover; $sourceBrowse.Enabled=$cover; $start.Enabled=$cover; $strength.Enabled=$cover
        $lyrics.Enabled=-not $instrumental.Checked; $language.Enabled=-not $instrumental.Checked
    }
}
function Reset-Creation {
    if($script:process -and -not $script:process.HasExited){
        $script:process.Kill(); $script:process.WaitForExit()
    }
    $script:process=$null; Clear-Playback
    $script:request=$null; $script:out=$null; $script:payload=$null; $script:runnerArgs=$null
    $mode.SelectedIndex=0; $instrumental.Checked=$true
    $caption.Text=''; $instruments.Text=''; $lyrics.Text=''; $source.Text=''
    $duration.Text='60'; $seed.Text='42'; $bpm.Text=''; $key.Text=''; $signature.SelectedIndex=0
    $language.Text='unknown'; $start.Text='0'; $strength.Text='0.5'
    $steps.Text='8'; $shift.Text='1'; $method.SelectedIndex=0; $normalization.Text='-1'
    if($model.Items.Count){$model.SelectedIndex=0}
    Update-Mode
    Enable-Editing $true
    $preview.Text='Nova criacao: nenhum payload ou resultado anterior associado.'
    $status.Text='Nova criacao pronta. Preencha o prompt. Trabalhos anteriores preservados em '+$state
}
function Import-Audio([string]$path){
    if(-not $path -or -not (Test-Path -LiteralPath $path)){ throw 'Arquivo de audio nao encontrado.' }
    $imported=Join-Path $state 'imported'
    New-Item -ItemType Directory -Force $imported | Out-Null
    $base=[IO.Path]::GetFileNameWithoutExtension($path) -replace '[^\w\-]','_'
    if(-not $base){$base='audio'}
    $out=Join-Path $imported ((Get-Date -Format 'yyyyMMdd_HHmmss_fff')+'_'+$base+'.wav')
    $ff='C:\ffmpeg\bin\ffmpeg.exe'
    if(-not (Test-Path $ff)){ $c=Get-Command ffmpeg -ErrorAction SilentlyContinue; if($c){$ff=$c.Source} else {throw 'ffmpeg nao encontrado para importar o audio.'} }
    & $ff -y -hide_banner -loglevel error -i $path -ar 48000 -ac 2 -c:a pcm_s16le $out 2>&1 | Out-Null
    if($LASTEXITCODE -ne 0 -or -not (Test-Path $out)){ throw 'Falha ao converter o audio para WAV.' }
    return $out
}
function Build-Request {
    $culture=[Globalization.CultureInfo]::InvariantCulture
    $cover=$mode.SelectedIndex -eq 1
    return @{
        task=$(if($cover){'cover'}else{'text2music'}); instrumental=[bool]$instrumental.Checked
        caption=$caption.Text; instruments=$instruments.Text; lyrics=$(if($instrumental.Checked){''}else{$lyrics.Text})
        vocal_language=$(if($instrumental.Checked){'unknown'}else{$language.Text.Trim()})
        duration=[double]::Parse($duration.Text,$culture); seed=[long]::Parse($seed.Text,$culture)
        bpm=$(if($bpm.Text.Trim()){[double]::Parse($bpm.Text,$culture)}else{$null})
        keyscale=$key.Text.Trim(); timesignature=[string]$signature.SelectedItem
        source=$(if($cover){$source.Text}else{''})
        start=$(if($cover){[double]::Parse($start.Text,$culture)}else{0})
        strength=$(if($cover){[double]::Parse($strength.Text,$culture)}else{1.0})
        model=[string]$model.SelectedItem; inference_steps=[double]::Parse($steps.Text,$culture)
        shift=[double]::Parse($shift.Text,$culture); infer_method=[string]$method.SelectedItem
        normalization_db=[double]::Parse($normalization.Text,$culture)
    }
}
function Prepare-Payload {
    $data=Build-Request
    $id=[guid]::NewGuid().ToString('N')
    $script:request=Join-Path $state ($id+'.json'); $script:out=Join-Path $state ($id+'_'+$data.task)
    [IO.File]::WriteAllText($script:request,($data|ConvertTo-Json -Depth 8),[Text.UTF8Encoding]::new($false))
    $script:stdout=Join-Path $state ($id+'.stdout.log'); $script:stderr=Join-Path $state ($id+'.stderr.log')
    $script:runnerArgs=@('-B',('"'+(Join-Path $PSScriptRoot 'runner.py')+'"'),('"'+$script:request+'"'),'--out',('"'+$script:out+'"'))
    $p=Start-Process -FilePath $py -ArgumentList ($script:runnerArgs+@('--preview')) -WorkingDirectory $root -WindowStyle Hidden -PassThru -Wait -RedirectStandardOutput $script:stdout -RedirectStandardError $script:stderr
    if($p.ExitCode -ne 0){throw (Get-Content $script:stderr -Tail 1)}
    $script:payload=Get-Content $script:stdout -Raw
    $preview.Text=$script:payload
}
$new=ButtonAt 'Nova criacao' 20 556 150 { Reset-Creation }
$preset=ButtonAt 'Carregar projeto Vicente (opcional)' 180 556 280 {
    if($script:process){return}
    try {
        $q=Get-Content (Join-Path $PSScriptRoot 'vicente_proof.json') -Raw -Encoding UTF8 | ConvertFrom-Json
        Reset-Creation; $instrumental.Checked=$false
        $caption.Text=$q.caption; $lyrics.Text=$q.lyrics; $duration.Text=[string]$q.duration
        $language.Text='pt'; $status.Text='Projeto Vicente carregado por escolha explicita. Todos os campos podem ser alterados ou apagados.'
    } catch {$status.Text=$_.Exception.Message}
}
$view=ButtonAt 'Visualizar payload' 470 556 180 {
    if($script:process){return}
    try { $status.Text='Preparando previa...'; $form.Refresh(); Prepare-Payload; $status.Text='Payload validado pelo mesmo adaptador da geracao.' }
    catch {$script:payload=$null; $preview.Text='Pedido invalido'; $status.Text=$_.Exception.Message}
}
$generate=ButtonAt 'Gerar' 660 556 130 {
    if($script:process){return}
    try {
        Clear-Playback; $status.Text='Validando pedido e montando payload...'; $form.Refresh(); Prepare-Payload
        $script:process=Start-Process -FilePath $py -ArgumentList $script:runnerArgs -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput $script:stdout -RedirectStandardError $script:stderr
        Enable-Editing $false
        $status.Text='Gerando em CPU. Nova criacao cancela a execucao e limpa o estado; parciais sao preservados.'
    } catch {$status.Text=$_.Exception.Message}
}
$cancel=ButtonAt 'Cancelar' 800 556 140 {
    if($script:process -and -not $script:process.HasExited){$script:process.Kill(); $status.Text='Cancelado; arquivos parciais preservados.'}
}
$preview=TextAt '' 20 596 920 130; $preview.ReadOnly=$true; $preview.WordWrap=$false; $preview.ScrollBars='Both'
$status=TextAt '' 20 736 920 65; $status.ReadOnly=$true
$listen=ButtonAt 'Ouvir resultado atual' 20 810 220 {
    if($script:runResult -and $script:runResult.outputs.Count -gt 0){
        if($script:player){$script:player.Stop();$script:player.Dispose()}
        $script:player=New-Object Media.SoundPlayer($script:runResult.outputs[0].playback_path); $script:player.Play()
    }
}
$folder=ButtonAt 'Abrir trabalhos preservados' 250 810 260 {
    Start-Process explorer.exe -ArgumentList ('"'+$state+'"') -WindowStyle Hidden
}
LabelAt 'PASS tecnico: WAV integro. Aprovacao musical exige escuta.' 520 814 430
$mode.Add_SelectedIndexChanged({ Update-Mode })
$sourceBrowse.Add_Click({
    if($script:process){return}
    $dlg=New-Object Windows.Forms.OpenFileDialog
    $dlg.Title='Escolher musica real'
    $dlg.Filter='Audio (*.wav;*.mp3;*.m4a;*.flac;*.ogg)|*.wav;*.mp3;*.m4a;*.flac;*.ogg|Todos os arquivos (*.*)|*.*'
    if($dlg.ShowDialog() -eq [Windows.Forms.DialogResult]::OK){
        try {
            $status.Text='Importando audio...'; $form.Refresh()
            $source.Text=Import-Audio $dlg.FileName
            Invalidate-Preview
            $status.Text='Audio importado: '+$source.Text
        } catch { $status.Text=$_.Exception.Message }
    }
})
$instrumental.Add_CheckedChanged({ Update-Mode })
foreach($c in @($caption,$instruments,$lyrics,$source,$duration,$seed,$bpm,$key,$language,$start,$strength,$steps,$shift,$normalization)) {
    $c.Add_TextChanged({ Invalidate-Preview })
}
foreach($c in @($signature,$model,$method)){$c.Add_SelectedIndexChanged({Invalidate-Preview})}
$timer=New-Object Windows.Forms.Timer; $timer.Interval=1000
$timer.Add_Tick({
    if($script:process -and $script:process.HasExited){
        $script:process.WaitForExit(); $result=Join-Path $script:out 'result.json'
        if(Test-Path $result){
            $script:runResult=Get-Content $result -Raw | ConvertFrom-Json
            $status.Text='Tecnico: '+$script:runResult.technical+' | Musical e ausencia de voz: pendentes de escuta humana.'+"`r`n"+$script:out
            if($script:runResult.error){$status.Text+="`r`n"+$script:runResult.error}
        }else{$status.Text='Interrompido ou invalido. Consulte '+$script:stderr}
        $script:process=$null; Enable-Editing $true
    }elseif($script:process -and (Test-Path $script:stdout)){
        $line=Get-Content $script:stdout -Tail 1 -ErrorAction SilentlyContinue
        if($line){$status.Text='Em CPU: '+$line+"`r`n"+'Aprovacao musical e ausencia de voz exigem escuta humana.'}
    }
})
$form.Add_FormClosing({
    if($script:process -and -not $script:process.HasExited){$script:process.Kill()}
    Clear-Playback; $timer.Stop()
})
Reset-Creation
if($ImportTest){
    try { $imported=Import-Audio $ImportTest; Write-Output ('IMPORT_OK '+$imported); $form.Dispose(); exit 0 }
    catch { Write-Output ('IMPORT_FAIL '+$_.Exception.Message); $form.Dispose(); exit 1 }
}
if($Check){
    # Exercise the actual controls and event handlers, without loading a model.
    $caption.Text='Prompt personalizado'; $instruments.Text='piano'; $bpm.Text='90'
    $instrumental.Checked=$false; $lyrics.Text='letra residual'; $language.Text='pt'
    $mode.SelectedIndex=1; $source.Text='D:\PROJETOS\teste.wav'
    $mode.SelectedIndex=0; $instrumental.Checked=$true
    $q=Build-Request
    if($q.source -or $q.lyrics -or $q.vocal_language -ne 'unknown' -or $q.caption -ne 'Prompt personalizado' -or $q.bpm -ne 90){throw 'Falha na alternancia de modos'}
    $script:runResult=@{old='result'}; $script:payload='old'; $script:request='old'; $script:out='old'
    Reset-Creation; $q=Build-Request
    if($q.caption -or $q.instruments -or $q.lyrics -or $q.source -or $q.bpm -or $q.keyscale -or $script:runResult -or $script:payload -or $script:request -or $script:out){throw 'Falha ao limpar estado'}
    $caption.Text='Instrumental regression'; $instruments.Text='piano'
    Prepare-Payload
    $effective=$script:payload | ConvertFrom-Json
    if($effective.params.src_audio -or $effective.params.lyrics -ne '[Instrumental]' -or $effective.params.vocal_language -ne 'unknown' -or $effective.params.caption -notmatch 'piano'){throw 'Falha na previa real'}
    $lyrics.Text='residual programatico'; $source.Text='residual programatico'
    $beforeRequest=$script:request; Reset-Creation
    if($script:payload -or $script:runnerArgs -or $lyrics.Text -or $source.Text -or -not (Test-Path $beforeRequest)){throw 'Reset nao limpou estado ou apagou historico'}
    # Verify that New also stops a live backend, without loading weights.
    $dummy=Start-Process -FilePath $py -ArgumentList @('-B','-c','"import time; time.sleep(60)"') -WorkingDirectory $root -WindowStyle Hidden -PassThru
    try {
        $script:process=$dummy; $script:payload='stale'; $script:runnerArgs=@('stale')
        Reset-Creation
        if(-not $dummy.HasExited -or $script:process -or $script:payload -or $script:runnerArgs){throw 'Falha ao interromper backend no reset'}
    } finally {if(-not $dummy.HasExited){$dummy.Kill()};$dummy.Dispose()}
    $form.Show(); $form.Refresh()
    $bitmap=New-Object Drawing.Bitmap($form.Width,$form.Height)
    $form.DrawToBitmap($bitmap,(New-Object Drawing.Rectangle(0,0,$form.Width,$form.Height)))
    $bitmap.Save((Join-Path $state 'interface_general_check.png')); $bitmap.Dispose(); $form.Hide()
    Write-Output 'FORM_AND_MODE_RESET_PASS'; $form.Dispose(); exit
}
$timer.Start(); [void]$form.ShowDialog()
