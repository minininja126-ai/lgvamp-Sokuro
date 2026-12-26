# Relatório Técnico e de Validação — Kinesis LG Vamp V8

**Pasta da nova versão:** `D:\Gaymes\Kinesis-LG-V8-Lab`  
**Referência congelada (inalterada):** `D:\Gaymes\Kinesis-LG-V7-Lab` (`kinesis_brain.py` SHA256: `280feb0289c54df10daa4239e0dfac66333817e760a984102f03f16fb9c82026`, congelada também em `lab/baseline/kinesis_brain_v7.py`).

---

## 1. Confronto Empírico com a Auditoria e Fontes Primárias

Antes de modificar código, todas as conclusões da auditoria (`D:\demos\99_Auditoria_Bot_V7\resposta.txt`) foram confrontadas com o código real da V7, a factory real (`lg_vamp_bobby.factories`), a sessão humana real contra a V7 (`logs/sessions/20261225-230700_thunderstruck_human`), os snapshots 125 Hz de `D:\demos\_dados_locais\demo0005.csv` (P1–P6) e medições diretas da física Pmove no motor `qsim` (`qlbot:b736ae0`).

### Achados confirmados e correções feitas sobre o parecer
1. **Falso negativo de `g_unlagged` em `close` confirmado em servidor real:** na sessão humana contra a V7 em Thunderstruck, `contact` visual falhou em **49,0%** dos frames em que o humano acertava a V7 (`282/575`) e em **66,4%** em `close <180u` (`97/146`). Na V7, `beam` com decaimento `45/s` e limiar `24` ficava cego para LG de 50% (`60 HP/s`).
2. **Wiggle vs. cortes curtos isolados (`demo0005.csv` P2):** jogadores humanos de referência (`raiz`, `bulletin`, `Go figure`) executam cortes curtos isolados (`34–38%`, `p10 = 80–104 ms`), mas quase nunca encadeiam micro-reversões consecutivas (`consec3`: `raiz = 0,5%`, `bulletin = 2,9%`, `Go figure = 1,8%` contra `cabbit! = 8,9%` e V7 real = `9,6%`). A V8 impõe compromisso anti-wiggle em `close`/`mid` sem proibir cortes curtos isolados.
3. **Stutter-step calibrado na física Pmove real (`demo0005.csv` P5 + `qsim`):** `Go figure` é o especialista real em stutter (`111` eventos, `0,26/s`), `bulletin` usa moderadamente (`16`, `0,05/s`) e `raiz` raramente (`1`). No Pmove aterrado do Quake Live, freio ativo de **50 ms** (`-127` × 2 ticks) desacelera `320 → 192 → 83 → 148 → 206 → 255 → 320 u/s` com **0 ticks em dead-zone**, enquanto 75 ms desce a `-12 u/s` e coast (`0`) só freia até `196 u/s`. Por isso o peso de stutter foi redistribuído (maior em `close`/`Go figure`, moderado em `wide`/`tight`) com freio calibrado em 50 ms (50–75 ms sob overshoot `ahead`).
4. **Física exata do desacoplamento `A↔D` (`qsim` Pmove):** reverter de `W+D` para `W+A` atinge apenas `141 u/s` em 150 ms e `174 u/s` em 225 ms, enquanto `W+D` para `A` puro atinge `247 u/s` em 150 ms e `320 u/s` em 200 ms (~2,2× mais rápido). A V8 suprime `W`/`S` até `0,78 * v_max_est` (`decouple_max_s = 0,20s`), salvo evasão extrema de colisão (`<115u`) ou passarela estreita onde a lateral pura está bloqueada.
5. **Regras reais da factory (`lg_vamp_bobby.factories`):** `g_startingHealth=200`, `g_vampiricDamage=1`, `g_spawnItemHealth=0`, `g_spawnHealth=0`, `g_knockback_lg=0`. Confirma ausência de medkits e knockback LG zero.
6. **Bugs no pseudocódigo do anexo da auditoria corrigidos antes da implementação:**
   - `economy_regime`: o anexo ativava `capped_protect` já na abertura `200 vs 200`; corrigido para exigir `self_hp >= 194` e `(est_opp_hp < 188 ou trade_balance > 10)`.
   - `_pick_cut_side`: o anexo silenciava ações `short`/`long` em holds sem inversão quando já alinhado à polaridade; corrigido para modular probabilidades de `hold`/`sync`/`short`/`long` sem transformar cortes em no-op.
   - `LocalGeometrySensor.query`: cache independente para lados `pos`/`neg` com troca instantânea `curr↔opp` em O(1) quando `strafe` inverte dentro da janela de cache.
   - `OpponentOnlineModel.update`: taxa de reversão do adversário calculada em janela deslizante de 4,0 s (o anexo dividia `1.0 / dt` por frame).
   - **Descobertas próprias durante a revisão crítica:**
     - **Dano pré-reversão atrasado (`ev_ts < t_vel_reversed`)**: chegava após `last_reversal` e envenenava `no_recent_hit`/`urgent`, invertendo a seletividade de corte para `0,90x`. Corrigido filtrando `post_dmg_rate_in`, `recent_dmg_in`, `recent_dmg_net` por `ev_ts >= t_vel_reversed` e limpando o EMA visual antigo na primeira amostra pós-reversão — elevando a seletividade para **`1,42x`** (superior à V7 `1,29x`).
     - **Passarelas/corredores angulados de Thunderstruck (descoberto no teste nativo em `qzeroded`):** em passarelas onde lateral pura está bloqueada (`<75u`) mas a diagonal alinhada (`diag_fwd`/`diag_back`) tem `>=95u` livres, `duel_discrete_radial` agora acompanha voluntariamente a passarela em modo `combat`, derrubando `safety_redirect` nativo de `74,8% / 29,9%` (V7) para **`0,5% / 1,5%`** (V8).
   - `Kbit` foi estritamente excluído de arquétipos, código e documentação (0 dados empíricos).

---

## 2. Preservação de Modos, Mira e Anti-Trapaça

- **Zero alteração em `_aim`, `PROFILES`, `LG_STYLES`, `Metrics`, `_diagnostic`, `_coach_*`:** verificado por comparação exata de código-fonte e assinatura (`lab/tests/test_v8_regression.py`).
- **Modos `coach` e `fixed` bit-a-bit idênticos à V7:** `3/3` sequências sintéticas idênticas em `test_duel_coherence.py` e equivalência exata em `test_v8_regression.py`.
- **`frames.csv` preservado (`SCHEMA = 3`, 52 colunas)** em execução real de `duelbot.py`.
- **Anti-trapaça verificado:** saída bit-idêntica com `opp["health"] = 1` vs `200`, e `0/25` vazamentos de decisão antes de `PROFILES[level]["delay"]`.

---

## 3. Evidências de Validação (3 Camadas)

### Camada 1 — Testes Determinísticos, Coerência e BSP Real
| Suíte | Comando / Alvo | Resultado |
|---|---|---|
| Invariantes V8 vs V7 | `python test_duel_v8_invariants.py --baseline D:\Gaymes\Kinesis-LG-V7-Lab --verify` | **PASS (16/16 probes)** |
| Coerência & Modos V7 | `python test_duel_coherence.py --baseline D:\Gaymes\Kinesis-LG-V7-Lab --verify` | **PASS** (27.300 frames; `coach` 3/3 e `fixed` 3/3 idênticos) |
| Lógica Coach V5 | `python test_kinesis_v5.py` | **PASS** (faixa 50–55%, diagnóstico-foco-reteste preservados) |
| Regressão & Lab | `python -m unittest lab.tests.test_v8_regression lab.tests.test_lab -v` | **PASS (8/8)** |
| BSP real (`thunderstruck.bsp`) | `test_kinesis.py` em `qlbot:b736ae0` | **PASS** (`decision ms = 0.069ms`) |
| Motor `qsim` colisão corporal | `lab/collision_engine_fixture.py` com `lab/libqsim-body.so` | **PASS** (contatos bloqueados, determinístico) |

Destaques diretos dos 16 probes determinísticos (V7 → V8):
- **P1 Antilag close (50% LG, `contact=False`):** `lag_under_dmg`: `18 → 0`; reação: `null → 0,125s`.
- **P2 Sensibilidade 50% LG:** V7 `beam = 9,37` (`threat = 0,0`) → V8 `recent_dmg_in = 24,0`, `dmg_rate_in = 47,94 HP/s`, `effective_contact = 0,436`.
- **P4 Piso `<120u`:** `32/54 → 54/54`.
- **P5 Desacoplamento `A↔D`:** `fwd_during_zc`: `127 → 0`.
- **P6 Anti-wiggle `close`:** `close_burst`: `9 → 0`; `consec2`: `8 → 0`.
- **P7 Stutter `mid`:** `False → True` (`310 → -19 → 320 u/s`, `0` ticks em `close`).
- **P8 Polaridade `close`:** `sync` sob pressão `0 → 36`; `anti_pulse` `0 → 25` (`max_dur = 0,175s`).
- **P9 Cap 200 HP:** `200v160` (`+127 → capped_protect -127`); `200v200` (`+127 → neutral 0`).
- **P10 Parede 55u/85u:** `ws_slide`: `True → False`; `strafe_synced`: `1 → -1`; `preempt_cut`: `False → True`.
- **P11 Flicker 1 frame:** `False → True` (limpa após 250ms).
- **P12 Anti-trapaça:** `opp["health"] 1 vs 200` idêntico (`True`); `delay_leaks = 0/25`.
- **P13 `feint` em `action_memory`:** `False → True`.
- **P15 Dano pré-reversão atrasado:** `post_dmg_leaked = 0,0`, `lag_reached = 0,25s` (V7: `null`).
- **P16 Corredor angulado:** `safety_redirect → combat` (`cmd = [-127, 127]`).

---

### Camada 2 — Simulador `qsim` com Colisão Corporal (540 bouts pareados em seeds inéditas)

Todos os 540 bouts pós-ajustes finais rodaram em seeds **completamente inéditas** (`101000+` e `105000+`, `valid_exploratory = 540/540`, `0` sobreposições de corpo, `0` comandos de pulo em combate `<280u`).

#### A) Lote `v8_heldout_styles` (360 bouts, 180 pares pareados, 6 estilos × 5 adversários, Nível 4, seeds `101000+`)
| Métrica | V7 | V8 | Diferença / Interpretação |
|---|---:|---:|---|
| `Paired net_dps delta` | — | **+2,825 HP/s** | IC 95% bootstrap: `[-2,37, +7,23]` (positivo nos 6 estilos: `+1,68` a `+4,12`) |
| `LG Acc %` | 40,66% | 41,98% | Sem buff de mira (`_aim` idêntico) |
| **Seletividade `P(cut\|aligned)/P(cut\|trailing)`** | 1,29× | **1,42×** | `P(cut\|aligned)`: `43,4% → 51,8%`; `P(cut\|trailing)`: `36,5%` |
| **`consec2_wiggle`** | 16,69% | **0,58%** | Queda de **29×** |
| **`consec3_wiggle`** | 8,64% | **0,10%** | Queda de **86×** (nível `raiz` 0,5%) |
| **`dead_zone (<35 u/s)`** | 9,33% | **7,17%** | −2,16 pp |
| **`cut_radial_leak (0–100ms)`** | 0,428 | **0,369** | Reversão mais lateral |
| **`safety_redirect`** | 26,78% | **8,97%** | Nas 13 seeds de arena aberta: `17,8% → 1,17%` (15× menor); 2 seeds caíram na sacada reta de 90u (`101102`, `101302`), onde V8 ainda reduziu redirects (`78,6% → 52,5%` e `74,5% → 60,1%`) |
| **`wall_slide_ws`** | 9,23% | **1,14%** | Queda de **8×** |
| **Tempo `<120u`** | 11,63% | **7,92%** | −3,71 pp |
| **Razão de entropia `p90/p10`** | 9,33× / 9,00× | **3,71× (close) / 3,12× (mid)** | Acima do piso `>=3,0×`, sem micro-wiggle artificial |
| **Pulos em combate `<280u`** | 0 | **0** | 0 em 109.095 ticks |
| **Por adversário (`V8 - V7`)** | — | `predictive:L5 +8,63`, `native:L4 +7,90`, `rhythm:L5 +6,88`, `reactive:L2 -4,12`, `center:L4 -5,16` | As perdas contra `center:L4`/`reactive:L2` concentraram-se nas 2 seeds da sacada reta de 90u (`101102`/`101302`); nas demais seeds de arena aberta, V8 venceu (`+6,25` e `+4,30`) |

#### B) Lote `v8_heldout_mix` (180 bouts, 90 pares pareados, `mix` em Níveis 1–5 × 3 adversários, seeds `105000+`)
| Métrica | V7 | V8 | Diferença |
|---|---:|---:|---|
| `Paired net_dps delta` | — | **+1,019 HP/s** | IC 95%: `[-1,81, +3,74]` (`predictive:L5 +5,85`, `reactive:L2 -0,18`, `center:L4 -2,61`) |
| `LG Acc %` | 38,07% | 38,13% | Praticamente idêntica (+0,06 pp) |
| **`dead_zone (<35 u/s)`** | 7,31% | **5,52%** | −1,79 pp |
| **`consec2 / consec3 wiggle`** | 12,61% / 6,63% | **0,68% / 0,00%** | Micro-wiggle eliminado |
| **`zc_fwd_key_pct`** | 26,77% | **6,58%** | Queda de **4×** |
| **`safety_redirect / wall_slide_ws`** | 22,99% / 7,07% | **1,52% / 0,16%** | Quedas de **15×** e **45×** |
| **Entropia `p90/p10` (`close` / `mid`)** | 9,25× / 9,37× | **4,00× / 3,50×** | Cauda longa preservada (`p50 = 375–400ms`, `p90 = 700–800ms`) |
| **Seletividade `P(cut\|aligned)/P(cut\|trailing)`** | 1,23× | **1,07×** | Positiva (sem inversão) |

---

### Camada 3 — Motor Nativo Real (`qzeroded + minqlx` em Thunderstruck)

#### A) Duelos nativos contrabalanceados (60s cada, 2.397 ticks, nível 4, `_aim` e `PROFILES` idênticos)
| Execução nativa | Bot (Assento) | CPU `med / p99 / max` (`>15ms`) | `safety_redirect` | `ws_slide` | `zc_fwd_key` | `consec2 / 3` | `dead_zone` | Dano bruto |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `native-20261225-235440` (`wide`) | V7 (seat 0) | `0,246 / 1,380 / 3,713 ms` (0) | 74,8% (1644) | 4 | 48,6% | 2,4% / 0,0% | 6,7% | 1980 |
| `native-20261225-235440` (`wide`) | **V8 (seat 1)** | **`0,240 / 1,240 / 2,674 ms` (0)** | **0,5% (11)** | **0** | **2,4%** | **2,0% / 0,0%** | 8,1% | **2166** |
| `native-swapped-v8tight-vs-v7tight` (`tight`) | **V8 (seat 0)** | **`0,298 / 1,652 / 2,402 ms` (0)** | **1,5% (25)** | **1** | **14,4%** | **1,2% / 0,0%** | **5,8%** | **1704** |
| `native-swapped-v8tight-vs-v7tight` (`tight`) | V7 (seat 1) | `0,162 / 1,092 / 1,944 ms` (0) | 29,9% (476) | 120 | 32,0% | 13,6% / 7,6% | 9,3% | 1074 |

#### B) Boot de produção da pilha `duelbot.py` (`entrypoint.sh`, container descartável sem portas expostas)
- `duelbot.log`: `brain ready in 1.0 s`, `map file check thunderstruck: same`, `KinesisLG added`, zero erros/tracebacks.
- `brain_thunderstruck.log`: apenas carga de rotas (`527 nodes, 6728 links, 1 pads`), zero erros.
- `frames.csv`: `1.119` frames gravados com exatamente **52 colunas (`SCHEMA = 3`)**.
- `events.jsonl`: `194` registros `duel_decision` com telemetria V8 completa (`planned`, `execution`, `applied_side`, `rad_cmd`, `band`, `economy`, `eff_contact`, `clear_curr`, `disp`).
- `kinesis_metrics.jsonl`: `brain_version: 8`, `archetype`, `v_max_est`, `opp_model` e métricas legadas preservadas.

---

## 4. Distinção Explícita: Demonstrado vs. Dependente de Teste Humano

### O que está demonstrado
- Eliminação do micro-wiggle artificial (`consec2`/`consec3`), redução drástica de `safety_redirect` e `wall_slide_ws` (inclusive no motor nativo `qzeroded`), desacoplamento `A↔D` limpo no cruzamento de zero, piso `<120u` funcional, reação real sob falso negativo visual (`g_unlagged`) via fusão somática sem ler `opp["health"]`, seletividade contextual de corte (`1,42×` vs V7 `1,29×`), preservação bit-a-bit de `coach`/`fixed`/`_aim`/`frames.csv`, e latência nativa sub-milissegundo (`p99 <= 1,65 ms`, `0` frames `>15 ms`).

### O que ainda depende de evidência humana A/B (não certificado como superioridade definitiva)
1. **Naturalidade subjetiva e sensação de jogo (V7 vs V8):** se o ritmo, o `stutter` em `mid`, o `anti_pulse` em `close` e a diferenciação entre `wide` (`bulletin`), `tight` (`raiz`), `close`, `reactive`, `variable` e `patient` soam realmente humanos sob mira humana real (não apenas adversários sintéticos).
2. **Desempenho líquido contra humanos (HP/s e taxa de vitória):** os ICs 95% de `net_dps` em `qsim` nos lotes held-out cruzam zero (`[-2,37, +7,23]` e `[-1,81, +3,74]`), com ganhos consistentes contra adversários preditivos/rítmicos/nativos e vulnerabilidade residual em corredores retos muito estreitos (~90u) contra miras estáticas de centro (`center:L4`). O efeito real contra humanos só pode ser medido em sessões A/B com logs `frames.csv` no servidor nativo.
3. **Calibração fina de `V8_DUEL_PRIORS` e `capped_protect`:** sob humanos reais em `lg_vamp_bobby`, a frequência ideal de `stutter`, `feint` e o recuo defensivo em `200 HP` contra jogadores muito agressivos ainda exigem ajuste guiado por sessões humanas gravadas.
