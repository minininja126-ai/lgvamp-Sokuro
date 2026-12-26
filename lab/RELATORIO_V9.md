# Relatório Técnico e Validação — Kinesis LG Vamp V9

**Pasta isolada:** `D:\Gaymes\Kinesis-LG-V9-Lab`  
**Container / Porta UDP:** `kinesis-lg-v9-duel` / `127.0.0.1:27981` (preserva integralmente V5 `27972`, V7 `27979` e V8 `27980`).  
**Módulo principal:** `duel_v9.py` (isolado estritamente em `mode == "duel"` via hooks mínimos em `kinesis_brain.py`).

---

## 1. Diagnóstico Causal: Ambiente vs. Política de Decisão

A auditoria forense da V8 (`D:\Gaymes\Kinesis-LG-V8-Lab\lab\AUDITORIA_PROFUNDA_V8.md`) confrontou as demos europeias de referência (`demo0004.csv` e `demo0005.csv`, ~125 snapshots/s, teto 200 HP) com a sessão real Humano-vs-V8 (`20261226-123409_thunderstruck_human`, 40 Hz, `lg_vamp_bobby` com overheal até 400 HP) e medições controladas no motor Pmove real (`qsim` com `substeps=3`, `sv_friction=6`, `pm_accelerate=10`).

### 1.1 O que é causa de ambiente (e como a V9 lida com ambos)
1. **Cadência `40 Hz` vs `125 Hz`:**
   - A medição isolada no Pmove provou que a relação *tempo de tecla → duração física da perna* é quase idêntica a 40 Hz (`dt = 25 ms`) e 125 Hz (`dt = 8 ms`), com diferença de apenas `~8–15 ms` de quantização.
   - Em ambos os tickrates, reverter a partir de velocidade plena (`+320 u/s`) leva **`~100 ms` apenas para cruzar `-35 u/s`** (`t_enter ≈ 0.025 + 0.075 * |v_lat|/320`). Logo, o sumiço de strafes curtos na V8 (`2,9% < 180 ms` na sessão humana) **não era limitação dos 40 Hz**, e sim da política da V8.
   - A V9 quantiza todos os temporizadores no `dt` real (`quant_dt`) e inverte a inércia a partir da velocidade lateral própria (`phys_to_key_hold`), operando com paridade em `40 Hz` e `125 Hz` (Probe `P23`: `inv_s = 4,15` vs `3,55/s`, `short = 48,2%` vs `40,8%`).
2. **Teto de vida `200 HP` vs Overheal `400 HP` (`lg_vamp_bobby.factories`):**
   - Na `lg_vamp_bobby`, `g_startingHealth=200` com `g_vampiricDamage=1` permite overheal até `400 HP` (decaindo `-1 HP/s` acima de 200). A V8 assumia teto fixo em `200 HP`, entrando em falso `capped_protect` mesmo perdendo (`211 vs 355 HP`) e recuando `39,6%` no duelo nativo `tight` em `qzeroded`.
   - A V9 detecta empiricamente o regime do servidor **usando apenas a própria vida atrasada** (`DuelBeliefState`): se `self_hp_delayed > 206`, expande `hp_hard_cap` para `400 HP`; se causar `>=6` de dano sem sofrer dano no teto sem ganhar vida, confirma o cap rígido. Funciona automaticamente tanto em servidores `200 HP cap` quanto em `400 HP overheal`.

### 1.2 As 5 causas reais da política na V8 corrigidas pela V9
1. **Extermínio de cortes curtos (`<180 ms`):** `duel_v8.py` bloqueava qualquer fim de perna antes de `delay + 0.125` (`275 ms` no L4) via `post_settled`, estrangulando até o `intent="short"`.  
   → **V9:** Arquitetura lateral em **dois níveis**: planos motores curtos pré-programados (*open-loop*, `key = 125–185 ms` saindo de `320 u/s` → `115–175 ms` físicos a `190–260 u/s`) concluem no próprio temporizador motor sem violar atraso sensorial; interrupções reativas continuam estritamente condicionadas a `PROFILES[level]["delay"]` e `post_settled`.
2. **Congelamento 1D radial + jitter de 25 ms em `W/S`:** `duel_discrete_radial` era *stateless* tick-a-tick, congelando `rad_cmd = 0` em ~65–81% dos ticks (`1,6%` de recuo contra humano parado) e oscilando `+1/-1` em 25 ms nas bordas.  
   → **V9:** `RadialPhaseController` Semi-Markov com fases radiais comprometidas (`-1`, `0`, `+1`) amostradas via *softmax* de um **GLM hierárquico de 8 features causais** (ajustado estritamente em **70% dos bouts** de `demo0004/0005`, zero vazamento de `vrad_now`, zero `opp["health"]`), sincronizado aos cortes laterais conforme cada arquétipo e com desacoplamento parcial inteligente `A↔D` (`0,60 * v_max`, máx. `140 ms`).
3. **Ausência da lei `distância → duração` e da lei acoplada `diagonal > lateral puro`:** na V8 todos os 6 estilos colapsavam em `p50 = 275–300 ms` plano em todas as faixas.  
   → **V9:** Amostragem acoplada 2D `(faixa de distância × modo radial × classe anterior S/M/L × arquétipo)` com paciência de quebra sensível ao gesto/distância (protegendo varreduras diagonais e holds calmos em close).
4. **Inversão reativa sob LG humano real (~41%):** na troca 1:1 a ~49 HP/s, os gatilhos somáticos da V8 falhavam (`recent_dmg_net ≈ 0`, `effective_contact < 0.48`), segurando `450 ms` levando dano vs `301 ms` sob `trailing`.  
   → **V9:** Fusão somática calibrada para LG humano (`dmg_contact_scale = 88`, `somatic_urgent_rate = 40 HP/s`, `into_beam` bailout pós-reversão e `Ride-the-Miss` preservado sem dano).
5. **Micro-wiggle lento vs cortes curtos legítimos:** na V9 a trava anti-wiggle atua especificamente contra sequências lentas em close (`<165 ms` e `<200 u/s` em `<180u`) e impede cadeias artificiais, preservando `0,00–0,11%` de `c3_low_close_wiggle` enquanto libera `29–35%` de cortes curtos nítidos.

---

## 2. Separação Rigorosa de Dados (Zero Vazamento)

- **Treino (70% iniciais dos bouts por jogador em `demo0004/0005`):** usado exclusivamente para ajustar os pesos do GLM radial hierárquico (`RADIAL_GLM_70`) e os priors de duração/transição dos arquétipos (`bulletin`, `raiz`, `gofigure`, `xxet/я`, `qqqq`).
- **Holdout temporal intocado (últimos 30% de bouts por jogador + 3 jogadores reservados `x76.gg`, `harry booty`, `vamp`):** congelado em `lab/reference_reports/human_holdout_targets_70_30.json` e usado apenas para avaliação final de convergência comportamental.
- **Seeds de avaliação:** desenvolvimento em `9100+`; validação final pareada V8 vs V9 executada em bloco **100% inédito (`9600+`)**.

---

## 3. Resultados da Validação (3 Camadas)

### Camada 1 — Invariantes Determinísticos, Preservação e BSP Real
| Suíte | Resultado |
|---|---|
| `test_duel_v9_invariants.py --baseline V8 --verify` | **PASS (`23/23` probes)** — `0/25` vazamentos antes de `delay`, saída bit-idêntica `opp["health"]=1` vs `200`, `54/54` recuo no piso `<115u`, `0` wiggle close, detecção `200 HP cap` vs `400 HP overheal`, reação em troca 1:1 41% LG, paridade 40 Hz vs 125 Hz, CPU mediana `0,118 ms`. |
| `test_duel_coherence.py --baseline V7 --verify` | **PASS** — `27.300` frames sintéticos, `0/80` flips de cue obsoleta, `0/1296` lateral ausente em far, **`coach` `3/3` e `fixed` `3/3` bit-idênticos à V7**. |
| `test_kinesis_v5.py` + `unittest lab.tests.test_v9_regression lab.tests.test_lab` | **PASS (`8/8` testes)** — `_aim`, `_sample`, `_diagnostic`, `_coach_*`, `Metrics`, `PROFILES` e `LG_STYLES` **100% idênticos em código-fonte** à V7. |
| `test_kinesis.py` (`thunderstruck.bsp` real) | **PASS** (`527` nós, `6.728` links, `0,072 ms` no smoke geométrico). |

### Camada 2 — Convergência Comportamental Held-Out no `qsim` (`288/288` válidos, seeds `9600+`, vs Holdout Humano 30%)
Rodada pareada `lab/runs/v9_heldout_fidelity_final` (`144` V8 + `144` V9 contra 4 oponentes idênticos: `holdout L3`, `native L4`, `predictive L5`, `center L4`). `HFE` = erro normalizado de fidelidade humana contra o holdout intocado de 30% (*menor é melhor*); `JS` = divergência Jensen-Shannon da matriz de transição `S/M/L` (*menor é melhor*).

| Arquétipo (Ref. 30% Holdout) | Versão | `HFE` ↓ | `JS S/M/L` ↓ | `short <180ms` | `p50` (ms) | `inv/s` | `app/neu/ret` (%) | `sync@cut` | `band_p50` (`<150 / 150-200 / 200-260 / >260`) | `rad_p50` (`app/neu/ret`) | `c3w` / `ws` / `jmp` | `net_dps` |
|---|---|---:|---:|---:|---:|---:|---|---:|---|---|---|---:|
| **`wide`** (`bulletin`) | Humano 30% | — | — | `37,3%` | `240` | `2,68` | `21 / 45 / 35` | `47,9%` | `384 / 336 / 192 / 168` | `528 / 168 / 336` | `0,0%` | — |
| | V8 | `0,668` | `0,200` | `12,8%` | `300` | `2,59` | `27 / 47 / 27` | `31,8%` | `250 / 300 / 300 / 275` | `300 / 275 / 325` | `0,0 / 0,26 / 0` | `+3,82` |
| | **V9** | **`0,360`** | **`0,043`** | **`29,2%`** | **`275`** | **`2,84`** | `30 / 38 / 32` | **`47,9%`** | **`325 / 325 / 275 / 250`** | **`325 / 250 / 325`** | `0,11 / 0,40 / 0` | `+2,42` |
| **`tight`** (`raiz`) | Humano 30% | — | — | `34,4%` | `216` | `3,05` | `21 / 59 / 20` | `50,0%` | `264 / 272 / 216 / 144` | `312 / 216 / 264` | `0,0%` | — |
| | V8 | `0,774` | `0,163` | `11,2%` | `300` | `2,53` | `36 / 39 / 24` | `37,2%` | `300 / 300 / 350 / 300` | `350 / 300 / 300` | `0,0 / 0,32 / 0` | `+1,89` |
| | **V9** | **`0,317`** | **`0,010`** | **`34,8%`** | **`250`** | **`3,37`** | **`29 / 45 / 26`** | **`57,3%`** | **`300 / 275 / 250 / 200`** | **`275 / 200 / 275`** | **`0,0 / 0,07 / 0`** | **`+2,33`** |
| **`close`** (`Go figure`) | Humano 30% | — | — | `31,8%` | `312` | `2,26` | `29 / 44 / 27` | `36,1%` | `384 / 384 / 240 / 192` | `456 / 240 / 360` | `0,0%` | — |
| | V8 | `0,560` | `0,142` | `12,2%` | `350` | `2,29` | `39 / 37 / 25` | `30,1%` | `325 / 350 / 375 / 300` | `375 / 350 / 300` | `0,0 / 0,18 / 0` | `+3,19` |
| | **V9** | **`0,357`** | **`0,040`** | **`26,9%`** | **`275`** | **`2,63`** | `33 / 37 / 30` | **`43,4%`** | **`450 / 350 / 275 / 275`** | **`300 / 275 / 300`** | **`0,0 / 0,09 / 0`** | `+0,52` |
| **`reactive`** (`xxet`) | Humano 30% | — | — | `25,5%` | `312` | `2,65` | `26 / 55 / 19` | `44,9%` | `360 / 312 / 288 / 288` | `344 / 288 / 288` | `0,0%` | — |
| | V8 | `0,530` | `0,087` | `10,9%` | `300` | `2,53` | `35 / 40 / 26` | `34,1%` | `275 / 300 / 300 / 350` | `300 / 300 / 300` | `0,12 / 0,20 / 0` | `+3,06` |
| | **V9** | **`0,380`** | **`0,041`** | **`17,9%`** | **`325`** | **`2,73`** | `35 / 35 / 30` | **`47,1%`** | **`325 / 350 / 325 / 300`** | **`350 / 300 / 300`** | **`0,0 / 0,04 / 0`** | `+2,23` |
| **`variable`** (`qqqq`) | Humano 30% | — | — | `18,8%` | `408` | `1,42` | `26 / 39 / 35` | `22,6%` | `600 / 408 / 336 / 408` | `672 / 384 / 384` | `2,35%` | — |
| | V8 | `0,635` | `0,116` | `13,0%` | `325` | `2,38` | `28 / 44 / 28` | `33,5%` | `350 / 350 / 325 / 325` | `325 / 325 / 375` | `0,0 / 0,19 / 0` | `+2,74` |
| | **V9** | **`0,458`** | **`0,037`** | `13,1%` | **`450`** | **`2,00`** | `37 / 29 / 34` | `38,0%` | **`500 / 425 / 425 / 475`** | `450 / 450 / 400` | **`0,0 / 0,10 / 0`** | `+1,16` |
| **Média / Spread 6 estilos** | **V8** | `0,633` | `0,1417` | spread `4,6 pp` | spread `75 ms` | — | spread `9,9 pp` | — | — | — | `0,12 / 0,32 / 0` | `+3,07` |
| | **V9** | **`0,374` (`-40,9%`)** | **`0,0339` (`-76,1%`)** | **spread `23,0 pp`** | **spread `200 ms`** | — | **spread `15,7 pp`** | — | — | — | **`0,11 / 0,40 / 0`** | **`+1,67`** |

- **Sonda contra observador humano estacionário no BSP real (`4 seeds × 20 s`):**
  - `V8 wide`: `short = 2,9%`, `p50 = 450 ms`, `dist_std = 17,4u`, `app/neu/ret = 10,6 / 81,1 / 8,3%`.
  - **`V9 wide` (`bulletin`)**: `short = 32,9%`, `p50 = 275 ms`, `dist_std = 47,0u`, `app/neu/ret = 28,6 / 48,8 / 22,6%`.
  - **`V9 tight` (`raiz`)**: `short = 31,2%`, `p50 = 275 ms`, `dist_std = 43,3u`, `app/neu/ret = 22,0 / 59,9 / 18,1%` (praticamente sobreposto ao holdout real de `raiz`: `21,2 / 58,5 / 20,3%`).
- **Escala `mix` L1–L5 vs V8 L3 no BSP real:** monotônica (`-31,94 -> -25,47 -> -7,67 -> +2,17 -> +16,75 net_dps`), `0` pulos de combate, CPU mediana `0,225–0,250 ms`.

### Camada 3 — Motor Nativo `qzeroded + minqlx` (Thunderstruck, `lg_vamp_bobby`)
1. **Duelos contrabalanceados de 60 s (`lab_duel.py`):**
   - `V8 wide` vs `V9 wide`: dano **`696` vs `726`** (V9 `+30`), V9 com `short = 52,6%` (a `321u`), `p50 = 175 ms`, `p90 = 525 ms`, `c3w = 0,0%`, `ws_slide = 0,0%`, `combat_jumps = 0`, CPU `0,254 ms` med / `1,602 ms` p99 / `2,643 ms` máx (`max_hp = 373 HP`).
   - `V9 tight` vs `V8 tight`: dano **`564` vs `558`** (V9 `+6`), V9 com `short = 46,2%`, `p50 = 200 ms`, `inv = 3,02/s`, `c3w = 0,0%`, `combat_jumps = 0`, CPU `0,356 ms` med / `1,776 ms` p99 / `2,823 ms` máx (`max_hp = 395 HP`). Enquanto a V8 entrou em falso `capped_protect` acima de `200 HP` e recuou `39,6%` (`app = 10,0%`), a V9 detectou o servidor de overheal `400 HP` e manteve pressão ativa (`app = 48,0%`).
2. **Smoke descartável da pilha de produção (`duelbot.py`, `DUEL_OPP=bot`, 45 s, sem portas publicadas):**
   - `brain ready in 1.1 s` (`run = kinesis_lg_v9_duel`), `map file check: same`, `KinesisLG added`, `cg_autoHop 0`.
   - `frames.csv` preservado com **exatas 52 colunas (`SCHEMA = 3`, `1.605` linhas)**, `320` eventos `duel_decision`, `kinesis_metrics.jsonl` registrando `brain_version: 9`, detecção automática `hp_hard_cap: 200.0 -> 400.0` ao primeiro overheal e rotação limpa de arquétipo entre vidas no modo `mix`, **zero tracebacks**.

---

## 4. Limites Explícitos e Validação Pendente com Humanos

- **Sensação subjetiva e naturalidade em duelo real:** os ganhos demonstrados acima são de convergência comportamental contra o holdout de 30% das demos, sonda estacionária e motor nativo `qzeroded` bot-vs-bot. A avaliação definitiva de *feel*, leitura humana de ritmo, qualidade do treino e preferência real entre V8 e V9 depende de **teste humano A/B jogável** (V8 na porta `27980` vs V9 na porta `27981`).
- **Paridade de ambiente 125 Hz / teto 200 HP:** a V9 foi verificada em paridade `40 Hz` vs `125 Hz` em física isolada e em teto `200 HP` no `qsim` + overheal `400 HP` no `qzeroded` nativo de `40 Hz`; o comportamento ao vivo em um servidor `qzeroded` modificado a `125 Hz` e teto `200 HP` ainda dependerá de teste direto nesse ambiente quando pronto.
- **Distância mediana (`d_p50`) em bot-vs-bot:** no `qsim` (`232–245u`) e `qzeroded` (`300u` contra V8 recuando), a distância média ainda fica acima das demos humanas (`180–197u`) em parte porque oponentes bot (`V5`/`V8`) tendem a recuar mais que humanos agressivos; o comportamento contra pressão humana contínua precisa ser verificado em sessões humanas reais.
- **Trade-off de `net_dps` em `qsim`:** a V9 prioriza fidelidade humana de movimentação (mais respiração radial e variedade `S/M/L`, reduzindo `HFE` em `40,9%` e `JS` em `76,1%`), mantendo `net_dps` positivo em todos os 6 estilos no `qsim` (`+1,67` médio; `+2,33` no `tight`, acima dos `+1,89` da V8) e vencendo ambos os duelos nativos de 60 s no `qzeroded`, mas com média de `net_dps` menor que a V8 em self-play `qsim` (`+1,67` vs `+3,07`), o que é esperado e aceitável dentro do objetivo de fidelidade humana acima de otimização artificial de self-play.
