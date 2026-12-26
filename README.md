# Kinesis LG Vamp V9 — Arquitetura Acoplada 2D (Semi-Markov + GLM Hierárquico)

Bot local de treino 1v1 de Lightning Gun no Quake Live (`thunderstruck`, factory `lg_vamp_bobby`: vampirismo 100%, knockback LG zero, sem medkits). Projeto independente baseado em política interpretável de baixa latência (`~0,25 ms/tick`, sem rede neural em runtime); utiliza apenas a infraestrutura de servidor/física da imagem `qlbot:b736ae0` (BobbyBones Quake), sem sua policy neural.

Esta versão **V9** vive em pasta isolada (`D:\Gaymes\Kinesis-LG-V9-Lab`), container separado (`kinesis-lg-v9-duel`) e porta UDP **`27981`**, preservando integralmente a V8 (`27980`), a V7 (`27979`) e a V5 (`27972`).

## Início rápido (Windows)
1. Pré-requisitos: Quake Live (Steam), Docker Desktop e a imagem local `qlbot:b736ae0`.
2. Abra `Iniciar Kinesis LG.bat` dentro desta pasta.
3. No console do Quake Live: `connect 127.0.0.1:27981`.
4. Para encerrar a sala: `Parar Kinesis LG.bat` (não interfere nos containers das versões anteriores).

## Comandos no chat
- `!ktrain duel | coach | fixed`: modo de treino (`duel` usa a arquitetura V9; `coach` e `fixed` permanecem bit-a-bit idênticos à V5/V7/V8).
- `!klevel 1..5`: perfil de reação/mira (`PROFILES` idênticos à V7/V8; zero redução de `delay` e zero alteração em `_aim`).
- `!kstyle mix | wide | tight | close | reactive | variable | patient`: 6 arquétipos genuinamente distintos ancorados nos dados humanos (`wide` = `bulletin`, `tight` = `raiz`, `close` = `Go figure`, `reactive` = `xxet/я`, `variable` = `qqqq`, `patient` = contraste lento). Aliases opcionais no chat: `!kstyle bulletin` e `!kstyle raiz`.
- `!kstats`: métricas da sessão, versão do cérebro (`V9`), arquétipo ativo, teto de HP detectado e telemetria do modelo online.

## Arquitetura V9 (isolada em `mode == "duel"` em `duel_v9.py`)
Construída diretamente a partir da auditoria forense da V8, da separação rigorosa 70% treino / 30% holdout das demos humanas (`demo0004.csv` e `demo0005.csv`) e da física medida em `qsim`/`qzeroded` (`substeps=3`, `40 Hz` e `125 Hz`):
- **Controle lateral em dois níveis (`intent_duel_v9`)**:
  - *Plano motor aberto (open-loop)*: executa cortes curtos nítidos (`115–175 ms` físicos a `190–260 u/s`) e fakes direcionais isolados usando inversão exata da inércia do Pmove (`phys_to_key_hold`) em função da própria velocidade lateral (`v_lat`), sem ser travado pela barreira reativa de `275 ms` da V8 e sem gerar stubs lentos de `50 ms`.
  - *Interrupções sensoriais atrasadas*: respeitam estritamente `PROFILES[level]["delay"]` e `post_settled` — incluem fuga de entrada no feixe (`into_beam`), quebra somática calibrada para LG humano real (`35–50%`, funcionando mesmo em troca 1:1), paciência sensível ao gesto/distância (protegendo varreduras diagonais e holds calmos em close) e extensão `Ride-the-Miss` sob mira atrasada.
- **Controlador radial Semi-Markov + GLM hierárquico (`RadialPhaseController`)**:
  - Substitui a banda morta radial stateless da V8 (que congelava em 1D e oscilava `W/S` em 25 ms) por fases comprometidas (`-1` recuo, `0` neutro, `+1` aproximação) amostradas via softmax de um GLM causal de 8 features (treinado em 70% das demos, sem `vrad_now` nem `opp["health"]`), sincronizadas no corte lateral segundo a taxa real de cada arquétipo (`~12–50%`) e respirando naturalmente durante pernas longas.
  - Desacoplamento parcial inteligente `A↔D` (`0,60 * v_max`, máx. `140 ms`) preserva alta velocidade lateral no cruzamento de zero sem matar as varreduras diagonais.
- **Leis acopladas 2D e 6 estilos distintos**:
  - Encurtamento monotônico da duração do strafe com a distância (`dist -> dur`), alongamento de pernas diagonais em relação a cortes puramente laterais (`diag > neu`), matriz de transição `S/M/L` por arquétipo e trava anti-wiggle específica para micro-oscilação lenta em close (`<165 ms` e `<200 u/s` em `<180u`).
- **Agnóstica ao teto de HP e ao tickrate (`40 Hz` / `125 Hz`)**:
  - Detecta empiricamente pela própria vida atrasada se o servidor tem teto rígido em `200 HP` ou permite overheal até `400 HP` (eliminando o falso `capped_protect` da V8 em `lg_vamp_bobby`), e quantiza temporizadores no `dt` ativo.

## Garantias preservadas
- `coach` e `fixed`: equivalência bit-a-bit verificada contra V7 e V8 congeladas.
- `_aim`, `_sample`, `_diagnostic`, `_coach_*`, `PROFILES`, `LG_STYLES`, `Metrics` e `frames.csv` (`SCHEMA = 3`, 52 colunas): preservados intactos.
- Anti-trapaça: saída bit-idêntica com `opp["health"] = 1` vs `200` e `0/25` vazamentos antes de `PROFILES[level]["delay"]`.

## Validação e limites
Ver relatório detalhado em `lab/RELATORIO_V9.md`.
- **Camada 1 (determinística + BSP):** `test_duel_v9_invariants.py` (`23/23` probes), `test_duel_coherence.py` (`27.300` frames + `3/3` Coach/Fixed), `test_kinesis_v5.py`, `lab.tests.test_v9_regression` + `lab.tests.test_lab`, e `test_kinesis.py` em `thunderstruck.bsp`.
- **Camada 2 (`qsim` held-out com colisão corporal):** `lab/human_fidelity_eval.py` em seeds inéditas (`9600+`, `288` duelos pareados V8 vs V9 contra o holdout humano intocado de 30%) + sonda contra observador estacionário no BSP real + checagem `mix` L1–L5.
- **Camada 3 (nativo `qzeroded + minqlx`):** duelos nativos contrabalanceados V8 vs V9 (`wide` e `tight`) + boot real descartável da pilha `duelbot.py`.
- **Limite explícito:** a convergência comportamental medida em simulador, demos e duelos bot-vs-bot não substitui o teste humano A/B real em servidor jogável para certificar sensação subjetiva, leitura de ritmo e qualidade de treino.

## Créditos e licença
Controlador Kinesis LG de autoria própria. Adaptadores de servidor derivados de BobbyBones Quake (`dclark202/bobbybones-quake`, commit `b736ae0`), sob GPL-3.0 conforme `LICENSE`.
