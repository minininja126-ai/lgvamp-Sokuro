param()
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$docker=Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin\docker.exe'
if(!(Test-Path -LiteralPath $docker)){throw 'Docker Desktop nao instalado.'}
& $docker info | Out-Null
if($LASTEXITCODE -ne 0){throw 'Inicie Docker Desktop antes do teste.'}
$name='kinesis-lg-lab-native-v8'
if((& $docker ps -a --filter "name=^/$name$" --format '{{.Names}}') -contains $name){throw 'Container de laboratorio existente; preservar dados e resolver antes de continuar.'}
$img='qlbot:b736ae0'
& $docker image inspect $img | Out-Null
if($LASTEXITCODE -ne 0){throw 'Imagem Kinesis de referencia ausente. Consulte README.'}
$data=Join-Path $root 'data'
$out=Join-Path (Join-Path $PSScriptRoot 'runs') ("native-"+(Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Force -Path $data,$out | Out-Null
if(!(Test-Path -LiteralPath (Join-Path $data 'repo/data/maps/thunderstruck.bsp'))){
  & $docker run --rm -v "${data}:/out" --entrypoint python $img -c "import pathlib,zipfile; p=pathlib.Path('/out/repo/data/maps/thunderstruck.bsp'); p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(zipfile.ZipFile('/ql/baseq3/pak00.pk3').read('maps/thunderstruck.bsp'))"
  if($LASTEXITCODE -ne 0){throw 'Extracao do mapa falhou.'}
}
$plugin=Join-Path $PSScriptRoot 'lab_duel.py'
$serverCfg=Join-Path $PSScriptRoot 'native_server.cfg'
$factory=Join-Path $root 'lg_vamp_bobby.factories'
$maplist=Join-Path $root 'mappool_bobby_lg.txt'
# No -p, no production containers or volumes. This runs one disposable native smoke.
& $docker run --rm --name $name --memory 1024m --cpus 2 -e KINESIS_LAB_ENABLE=1 -e KINESIS_LAB_ROOT=/kinesis -e KINESIS_LAB_CONFIG=/kinesis/lab/native_smoke.json -e KINESIS_LAB_OUTPUT=/lab-out -v "${root}:/kinesis:ro" -v "${data}:/qlbot2data:ro" -v "${out}:/lab-out" -v "${plugin}:/ql/minqlx-plugins/lab_duel.py:ro" -v "${serverCfg}:/ql/home/baseq3/server.cfg:ro" -v "${factory}:/ql/baseq3/scripts/lg_vamp_bobby.factories:ro" -v "${maplist}:/ql/baseq3/mappool_bobby_lg.txt:ro" --entrypoint /bin/bash $img /kinesis/lab/native_entrypoint.sh
Write-Host "Logs: $out"
if($LASTEXITCODE -ne 0){throw 'Smoke nativo terminou com erro.'}
