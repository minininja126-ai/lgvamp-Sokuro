# Kinesis LG Vamp V8 — Decisão e Movimentação Contextual (Duel)

Bot local de treino 1v1 de Lightning Gun no Quake Live (`thunderstruck`, factory `lg_vamp_bobby`: 200 HP, vampirismo 100%, knockback LG zero, sem medkits). Projeto independente baseado em regras e física nativa do jogo (não é rede neural); utiliza apenas a infraestrutura de servidor/física da imagem `qlbot:b736ae0` (BobbyBones Quake), sem sua policy neural.

Esta versão V8 vive em pasta isolada (`D:\Gaymes\Kinesis-LG-V8-Lab`), container separado (`kinesis-lg-v8-duel`) e porta UDP `27980`, preservando integralmente a V7 (`27979`) e a V5 (`27972`).

## Início rápido (Windows)
1. Pré-requisitos: Quake Live (Steam), Docker Desktop e a imagem local `qlbot:b736ae0` já compilada.
2. Abra `Iniciar Kinesis LG.bat` dentro desta pasta.
3. No console do Quake Live: `connect 127.0.0.1:27980`.
4. Para encerrar a sala: `Parar Kinesis LG.bat` (não interfere nos containers da V5/V7).

## Comandos no chat
- `!ktrain duel | coach | fixed`: modo de treino (`duel` usa a arquitetura V8; `coach` e `fixed` permanecem bit-a-bit idênticos à V5/V7).
- `!klevel 1..5`: perfil de reação/mira (`PROFILES` idênticos à V7; zero redução de `delay` e zero alteração em `_aim`).
- `!kstyle mix | wide | tight | close | reactive | variable | patient`: arquétipos coerentes multi-eixo ancorados em jogadores humanos reais (`wide` = `bulletin`, `tight` = `raiz`, `close` = `Go figure`, `reactive` = `ya/xxet`, `variable` = `qqqq`, `patient` = contraste lento). Aliases opcionais no chat: `!kstyle bulletin` e `!kstyle raiz`.
- `!kstats`: métricas de sessão, arquétipo ativo e telemetria do modelo online do adversário.

## Arquitetura V8 (isolada em `mode == "duel"`)
A lógica do modo `duel` fica modularizada em `duel_v8.py` e integrada por hooks mínimos em `kinesis_brain.py`:
- **Percepção atrasada + fusão somática (`DuelBeliefState`)**: combina contato visual atrasado com taxa de dano recebido atrasado (`post_dmg_rate_in`, `recent_dmg_in`, `recent_dmg_net`) filtrada estritamente para eventos posteriores à reversão física real (`t_vel_reversed`), sem ler `opp["health"]` nem informação futura.
- **Cinemática limpa e desacoplamento `A↔D`**: suprime teclas `W`/`S` durante o cruzamento de zero até `0.78 * v_max_est`, aplica piso anticolisão rígido (`~118–130u`, exceto regime `finish`) e elimina correntes artificiais de micro-wiggle (`consec2/consec3`), preservando cortes curtos isolados e cauda longa de durações (`p90/p10 >= 3x`).
- **Primitivas motoras de 25ms**: `stutter` (freio ativo de 50–75ms + reaceleração em `mid`), `feint` (overshoot double-cut com registro em `action_memory`), `anti_pulse` (quebra anti-mirror limitada a 125–175ms em `close`) e `burst` restrito a `far`/alta pressão (proibido em `close`).
- **Polaridade e Economia 200 HP**: condiciona mirror/anti-mirror por distância (`close` mirror com `sync` desbloqueado sob pressão; `mid` adaptativo por arquétipo e economia) e modela a assimetria do cap de 200 HP (`capped_protect`, `advantage_compress`, `disadvantage_disrupt`, `finish`, com abertura neutra em `200 vs 200`).
- **Wall-Lookahead e corredores angulados (`LocalGeometrySensor`)**: lê folgas reais no BSP (200u) com cache sincronizado por lado, corta proativamente antes do `safety_redirect`, segue passarelas/corredores diagonais em modo `combat` e prioriza reversão lateral antes de deslizamento puro em `W`/`S`.
- **Modelo online leve do adversário (`OpponentOnlineModel`)**: detecta micro-wiggle adversário, taxa de mirror-follow, tendência radial (`push_ema`) e ameaça líquida por faixa (`range_shift_u`) usando apenas amostras atrasadas.

## Garantias preservadas
- `coach` e `fixed`: equivalência exata verificada por testes automatizados contra a V7 congelada (`lab/baseline/kinesis_brain_v7.py`).
- `_aim`, `PROFILES`, `LG_STYLES`, `Metrics`, `_diagnostic` e `frames.csv` (`SCHEMA = 3`, 52 colunas): preservados intactos.
- Anti-trapaça: saída bit-idêntica com `opp["health"] = 1` vs `200` e `0/25` vazamentos antes de `PROFILES[level]["delay"]`.

## Validação e limites
Ver relatório detalhado em `lab/RELATORIO_V8.md`.
- **Suíte determinística (Camada 1):** `python test_duel_v8_invariants.py --baseline D:\Gaymes\Kinesis-LG-V7-Lab --verify` (16/16 probes), `python test_duel_coherence.py --baseline D:\Gaymes\Kinesis-LG-V7-Lab --verify` (27.300 frames + 3/3 modos), `python test_kinesis_v5.py`, `python -m unittest lab.tests.test_v8_regression lab.tests.test_lab -v`, e `test_kinesis.py` com `thunderstruck.bsp`.
- **Laboratório `qsim` com colisão corporal (Camada 2):** `lab/v8_eval.py` em lotes independentes com seeds inéditas (`v8_heldout_styles` e `v8_heldout_mix`, 540 bouts pareados contra V7).
- **Motor nativo `qzeroded + minqlx` (Camada 3):** duelos nativos contrabalanceados V7 vs V8 e V8 vs V7 em Thunderstruck + boot real da pilha `duelbot.py`.
- **Limite explícito:** nenhuma validação automatizada substitui partidas humanas A/B (V7 vs V8) para certificar naturalidade percebida, leitura humana de ritmo e qualidade subjetiva de treino.

## Créditos e licença
Controlador Kinesis LG de autoria própria. Adaptadores de servidor derivados de BobbyBones Quake (`dclark202/bobbybones-quake`, commit `b736ae0`), sob GPL-3.0 conforme `LICENSE`.
