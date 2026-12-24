# Kinesis LG Vamp V5

Bot local de treino 1v1 de Lightning Gun no Quake Live (Thunderstruck). Projeto independente de logica de treino, baseado em regras calibradas com demos de jogadores reais; nao e uma rede neural. Utiliza a infraestrutura de jogo e fisica do BobbyBones, sem usar sua policy neural.

## Instalar (Windows)
1. Instale Quake Live via Steam, Git e Docker Desktop.
2. Em Git Bash, obtenha a dependencia oficial (em pasta separada) e compile a imagem:
   ```bash
   git clone https://github.com/dclark202/bobbybones-quake.git
   cd bobbybones-quake
   git checkout b736ae0179173828e62a64196d5271fa207bac89
   git -c core.autocrlf=false archive HEAD game settings teacher checks runtime server | docker build -f server/Dockerfile -t qlbot:b736ae0 -
   ```
3. Volte a pasta deste repositorio e abra Iniciar Kinesis LG.bat. A imagem oficial baixa o servidor via SteamCMD; o inicializador extrai o mapa localmente da imagem. Nenhum asset do Quake Live esta neste repositorio.
4. No console do jogo: `connect 127.0.0.1:27972`. Use Parar Kinesis LG.bat para desligar a sala. Se ja tiver uma sala chamada kinesis-lg-v1 apontando para outra instalacao, preserve-a e verifique seus volumes antes de migrar.

## Comandos no chat
- !ktrain duel | coach | fixed: duelo com nivel fixo, treino adaptativo ou ritmo fixo.
- !klevel 1 a 5: dificuldade.
- !kstyle mix | wide | tight | reactive | variable | patient | close: estilos de movimentacao.
- !kstats: metricas e fase de treino.

LG exclusiva, municao infinita, 200 HP, vampirismo 100%, knockback LG zero. O modo coach ajusta dificuldade por amostras de eliminacoes para a faixa experimental de 50-55% de vitorias e usa observacao, foco e reteste. Isso nao comprova eficacia de aprendizagem nem reproduz fielmente um profissional.

## Testes
O teste de logica do coach roda com Python: `python test_kinesis_v5.py`. O teste de fisica e geometria usa a imagem e o mapa extraido (dentro dos volumes /kinesis e /qlbot2data), com `python /kinesis/test_kinesis.py`. A V5 original foi testada localmente; a instalacao a partir de um clone limpo ainda requer validacao.

## Creditos e licenca
O controlador Kinesis LG e uma implementacao propria. Adaptadores e scripts derivados de BobbyBones Quake por dclark202 (commit b736ae0): https://github.com/dclark202/bobbybones-quake. GPL-3.0 conforme LICENSE. O repositorio upstream e sua infraestrutura permanecem separados; nenhum peso de rede neural, demo, log pessoal, mapa ou binario do Quake Live e redistribuido.
