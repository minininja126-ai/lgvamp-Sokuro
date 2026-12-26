# Laboratório Kinesis LG Vamp V7 experimental (cópia isolada)
Controlador V7 experimental ativo, idêntico a `variants/kinesis_brain_combined.py`. V5 e V6 congeladas em `baseline/`; os ensaios novos sempre usam explicitamente v6f e variantes nomeadas. O nome v6 é um alias legado do controlador ativo no runner antigo; para reproduzir a análise V6/V7 use decision_experiment.py.
Plano vigente: `PLANO_VIGENTE.md` v1.3. Resultados históricos (motor sem colisão): `RELATORIO_PILOTO.md`; revisão de colisão: `RELATORIO_COLISAO.md`.
Nenhuma execução chama IA. O servidor pessoal, GitHub e arquivos originais não foram modificados.

## O que está pronto
- Duas políticas independentes, mesmo snapshot, relógio lógico, RNGs separados e comandos aplicados em conjunto.
- Adapter exploratório qsim (física de movimento compilada do upstream e BSP original autorizado); **LG, vampirismo, tiro, recarga e contato são aproximações declaradas**. Colisão entre jogadores experimental via Pmove; sem compensação de lag. Nunca interpretar como resultado de QL real.
- Monitoramento/runner de jobs em processos separados, retomada por manifesto, cota de disco, retry com mesma seed, logs gzip, métrica de dano bruto/exposição, filtros e relatório pareado. 4 miradores experimentais independentes da função de mira original; seed/arquétipo holdout reservados, não usados.
- Adaptador nativo minqlx com dois controladores para executar primeiro smoke no servidor real. Passou teste de interface com API mock; **não rodou em minqlx real nesta VM**. Código separado dos launchers e servidores pessoais.

## Testar manualmente a V7
Na raiz desta cópia, `Iniciar Kinesis LG.bat` usa container exclusivo `kinesis-lg-v7-decision-duel` e porta **27979**. A V5 (27972), a V6 candidata original (27976) e o laboratório anterior (27977), se instalados, ficam independentes. Nao sobrescrever atalhos, pastas nem container existente. A V7 incorpora a política combined da validação experimental; porta 27978 continua reservada à cópia anterior.

## Smoke real bot contra bot (Windows, Docker já existente)
Abra PowerShell na pasta do projeto. Execute:
```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\lab\Iniciar_Laboratorio_Nativo.ps1
```
O script requer a imagem autorizada já usada no projeto (`qlbot:b736ae0`), extrai o mapa para data/ desta cópia se necessário, cria um container efêmero **kinesis-lg-lab-native-v7**, sem publicar portas, e carrega apenas o plugin de laboratório. Não inicia Quake cliente, não troca servidor pessoal. O script PowerShell e o plugin minqlx ainda precisam de verificação no PC. Interrompa com Ctrl+C se travar. O plugin verifica nomes/identidade de bots, fábrica e mapa, tenta início headless e aplica comandos dos dois no mesmo frame a partir do mesmo snapshot. Aguarda 90 s de jogo lógico e encerra o próprio servidor isolado, com relatório em lab/runs/native-... . Valide cvars reais, dano/cura, clocks, ciclos de partida, interferência da IA nativa e overhead antes de lotes. Se o handshake Steam falhar, registre bloqueio; não use a simulação como substituto silencioso.

## Reproduzir piloto qsim (Linux)
Dependências: Python 3.12 + numpy, upstream licenciado `https://github.com/dclark202/bobbybones-quake` commit `b736ae0179173828e62a64196d5271fa207bac89`, libqsim compilada e BSP de Steam instalado legitimamente. Nenhum mapa, binário proprietário ou peso neural vai neste pacote. Comandos:
```bash
git clone https://github.com/dclark202/bobbybones-quake.git
cd bobbybones-quake
git checkout b736ae0179173828e62a64196d5271fa207bac89
cd ..
# Na raiz do laboratório, o script compila em uma árvore temporária:
bash lab/build_qsim_body.sh /caminho/bobbybones-quake /caminho/libqsim-body.so
```
De volta à raiz desta cópia, substitua caminhos pelos reais:
```bash
python -m lab.runner --bsp /caminho/thunderstruck.bsp --upstream /caminho/bobbybones-quake --lib /caminho/libqsim-body.so --out lab/runs/novo-smoke --suite smoke --seconds 20 --workers 2
python -m lab.runner --bsp /caminho/thunderstruck.bsp --upstream /caminho/bobbybones-quake --lib /caminho/libqsim-body.so --out lab/runs/novo-piloto --suite pilot --seconds 20 --workers 6
python -m lab.runner --bsp /caminho/thunderstruck.bsp --upstream /caminho/bobbybones-quake --lib /caminho/libqsim-body.so --out lab/runs/novo-ampliado --suite expanded --seconds 20 --seed 1042 --workers 6
python -m lab.validate_trace lab/runs/novo-piloto
python -m lab.analyze lab/runs/novo-piloto
python -m lab.control_aim lab/runs/novo-controle.json
python -m unittest discover -s lab/tests -v
```
Use outro diretório para manifesto diferente. Um resultado de disco insuficiente é uma falha operacional, não resultado tático; se o disco foi liberado, use novo diretório. O runner preserva tentativas falhas e retoma os jobs concluídos quando o manifesto é idêntico. Um resultado `model_invalid` não é retentado nem descartado silenciosamente. A execução piloto foi de bouts únicos; não há respawn/contabilização de partidas contínuas neste backend e não há claim de equivalência ao jogo. O native adapter registra contadores autoritativos e estado, mas taxa de exposição ainda é proxy geométrico. As etapas E/F do plano permanecem bloqueadas até validar engine, dados humanos independentes e A/B.

## Reproduzir os experimentos de decisão
O ZIP anterior V6-Lab-Collision guarda os 740 traces de colisão. Nesta cópia os manifestos e análises de referência ficam em `reference_reports/`; os novos duelos e relatórios em `runs/decision-screen` e `runs/decision-validation`. Para reexecutar a triagem e a validação congelada:
```bash
python -m lab.decision_experiment --bsp /caminho/thunderstruck.bsp --upstream /caminho/bobbybones-quake --lib /caminho/libqsim-body.so --out lab/runs/nova-triagem --stage screen --workers 6
python -m lab.decision_experiment --bsp /caminho/thunderstruck.bsp --upstream /caminho/bobbybones-quake --lib /caminho/libqsim-body.so --out lab/runs/nova-validacao --stage validate --candidate combined --workers 6
python -m lab.validate_trace lab/runs/nova-validacao
python -m lab.audit_collision lab/runs/nova-validacao
python -m lab.audit_behavior lab/runs/nova-validacao
```
Não é teste humano independente. O plano v1.3 continua exigindo equivalência nativa e validação humana antes de promover. Relatório: `RELATORIO_DECISOES.md`.
