param([switch]$NoGame)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$root=$PSScriptRoot
$docker=Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin\docker.exe'
$desktop=Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
if(!(Test-Path -LiteralPath $docker)){throw 'Docker Desktop nao instalado.'}
try { & $docker info 2>$null | Out-Null } catch { $global:LASTEXITCODE=1 }
if($LASTEXITCODE -ne 0){
  Start-Process -FilePath $desktop -WindowStyle Hidden
  for($i=0;$i -lt 60;$i++){
    Start-Sleep -Seconds 3
    try{& $docker info 2>$null | Out-Null}catch{$global:LASTEXITCODE=1}
    if($LASTEXITCODE -eq 0){break}
  }
  if($LASTEXITCODE -ne 0){throw 'Docker Desktop ainda nao esta pronto.'}
}
$name='kinesis-lg-v9-duel'
$exists=(& $docker ps -a --filter "name=^/$name$" --format '{{.Names}}') -contains $name
if(!$exists){
  $data=Join-Path $root 'data'
  $logs=Join-Path $root 'logs'
  New-Item -ItemType Directory -Force -Path $logs,$data | Out-Null
  if(!(Test-Path -LiteralPath (Join-Path $data 'repo/data/maps/thunderstruck.bsp'))){
    & $docker run --rm -v "$($data):/out" --entrypoint python qlbot:b736ae0 -c "import pathlib,zipfile; p=pathlib.Path('/out/repo/data/maps/thunderstruck.bsp'); p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(zipfile.ZipFile('/ql/baseq3/pak00.pk3').read('maps/thunderstruck.bsp'))"
    if($LASTEXITCODE -ne 0){throw 'Nao foi possivel extrair o mapa da imagem local.'}
  }
  $m=@('-v',"$($root):/kinesis:ro",'-v',"$($data):/qlbot2data:ro",'-v',"$($logs):/tmp/practice")
  foreach($f in 'duelbot.py','botmode.py','powerups.py'){$x=Join-Path $root $f;$m+=@('-v',"$($x):/ql/minqlx-plugins/$($f):ro")}
  $f=Join-Path $root 'lg_vamp_bobby.factories';$m+=@('-v',"$($f):/ql/baseq3/scripts/lg_vamp_bobby.factories:ro")
  $f=Join-Path $root 'mappool_bobby_lg.txt';$m+=@('-v',"$($f):/ql/baseq3/mappool_bobby_lg.txt:ro")
  & $docker run -d --name $name --label "com.kinesis.candidate.root=$root" --memory 768m --cpus 2 -e LAB_MAP=thunderstruck -e BOBBY_SAVE=/kinesis/config.json -e BOBBY_RUN=kinesis_lg_v9_duel -e DUEL_MIND=0 -p 127.0.0.1:27981:27970/udp @m --entrypoint /bin/bash qlbot:b736ae0 /kinesis/entrypoint.sh +set net_port 27970 +set sv_master 0 +set sv_hostname 'Kinesis LG Vamp V9' +set sv_maxclients 2 +set g_maxclients 2
  if($LASTEXITCODE -ne 0){throw 'Nao foi possivel criar a sala.'}
} else {
  $owner=(& $docker inspect --format '{{index .Config.Labels "com.kinesis.candidate.root"}}' $name)
  if($LASTEXITCODE -ne 0 -or !$owner -or $owner.TrimEnd('\') -ine $root.TrimEnd('\')){
    throw 'A sala candidata existente pertence a outra pasta. Nenhum servidor foi alterado.'
  }
  & $docker start $name
  if($LASTEXITCODE -ne 0){throw 'Nao foi possivel iniciar a sala.'}
}
$ready=$false
for($i=0;$i -lt 45;$i++){
  Start-Sleep -Seconds 2
  $log=Get-Content -LiteralPath "$root\logs\duelbot.log" -Tail 12 -ErrorAction SilentlyContinue
  if($log -match 'brain ready' -and $log -match 'KinesisLG added'){$ready=$true;break}
}
if(!$ready){Write-Host 'Servidor iniciado; ainda esperando log de prontidao.'; & $docker logs --tail 20 $name}
Write-Host 'KINESIS V9 (preserva V5, V6, V7 e V8). Console: connect 127.0.0.1:27981'
if(!$NoGame){Start-Process 'steam://run/282440//+connect%20127.0.0.1:27981/'}

