# Kinesis LG Vamp V6 candidata — revisão de coerência do Duel
Data: 25/12/2026. Referência congelada: V5 commit `c800abac04a71d78a1cacd4009711e500a9e1ecd`, SHA-256 do controlador `5c40bf944533d470f2c8e918db6956b25f372004fdb8487b80e008adb6aae7c3`. Cópia do ZIP preparado a partir do GitHub para backup; o original e o remoto não foram alterados. O Drive ainda exige autenticação para escrita.

## Decisão técnica
O parecer do Helium indicou inconsistências de execução e percepção. Reproduzimos as principais em testes de código com entradas determinísticas, antes de alterar. As correções são uma candidata experimental, não uma nova versão estável nem uma confirmação de naturalidade em jogo. A política Duel continua por regras, com o nível escolhido pelo usuário; Coach e Fixed mantêm seus caminhos V5. Nenhum parâmetro de dificuldade, arma, dano, vampirismo ou vida foi recalibrado.

| Verificação | V5 | V6 candidata |
|---|---:|---:|
| Perda do componente lateral pretendido em 1.296 casos sintéticos de aproximação longa (6 estilos, 3 espaçamentos, 2 direções, faixas/yaw/intenção variados) | 432 | 0 |
| Inversão em 80 estados construídos com informação anterior à última mudança de direção | 71 | 0 |
| Mudança de vetor de 90° em espaço livre dentro de 25 ms | preserva tecla anterior | atualiza comando |
| Geometria artificial: rampa caminhável | indica pulo | não pula |
| Geometria artificial: degrau caminhável | indica pulo | não pula |
| Geometria artificial: vão | não detectado no cenário de controle | candidato a pulo |
| Geometria artificial: obstáculo alto | indica pulo | rejeita |
| Sinal de mira atrasada após inversão antes de nova amostra | troca de sinal | indeterminado até evidência compatível |

A tabela mede comandos e condições construídas, **não** percentuais esperados ou frequências reais de defeitos nas partidas. O limiar de salto é conservador e não foi calibrado no mapa. A mira atrasada nos dados humanos ainda precisa ter a convenção de sinal do extrator auditada. Não foram ajustadas durações para obedecer mecanicamente às medianas 0,651 ou 2,20.

## O que mudou
- Escolha do comando de teclado em coordenadas do mundo: preservação do movimento lateral quando a intenção exige strafe, com prioridade explícita da segurança. Revalidação do cache por mudança de comando/ângulo; decisão e execução de geometria referem-se à direção efetivamente comandada.
- Separação de apoio no chão, rampa/degrau e vão em sondagem de navegação da candidata. Evita tratar toda falha de traçado horizontal como um precipício. Proteção contra tentativa repetida sem progresso e saltos durante contato recente no mesmo plano. Sensores e física continuam nativos quando o servidor estiver disponível. Os critérios geométricos são hipóteses conservadoras até teste BSP.
- Cálculo de direção da mira e do movimento na mesma amostra atrasada. Ignora sinais inconsistentes durante transição ou quando o rival não dispara/off-axis; espera evidência posterior a uma ação para outra reação, sem apagar pressão genuína nem extinguir rajadas previamente agendadas.
- Burst limitado à faixa em que faz sentido lateralmente e escalonamento consistente dos flips; feint retorna intencionalmente; pausa elegível na faixa neutra. Intenções interrompidas pela navegação ou redirecionamento incompatível deixam de prosseguir como se estivessem sendo executadas. A regra de ADAD não libera break por confirmação de padrão isolado quando a intenção é manter; urgência real continua podendo justificar mudança.
- Registro de transições `duel_decision` nos eventos já existentes (intenção planejada, execução, direção comandada, contexto de pressão/mira); esquema frames.csv mantido. Ainda não validado na integração minqlx.
- Iniciar/Parar da candidata usam container `kinesis-lg-v6-candidate`, porta local 27976 e pasta separada. V5 (27972) preservada. Não foi executado PowerShell/Docker nesta VM.

## Testes executados
- `python test_duel_coherence.py --baseline <pasta V5> --verify`: PASS, 27.300 frames sintéticos em 7 seleções de estilo, níveis 1/4/5 e duas seeds; 8 combinações de quadrantes/lados para sinais e casos sem disparo / pitch fora; testes de geometria idealizada e invariantes de comando, feint, navegação, cache e reação.
- Coach e Fixed: sequências de comando, intenção, padrão e visibilidade idênticas à referência em 3 seeds × 1.000 frames sintéticos por modo; não implica equivalência na física real.
- `python test_kinesis_v5.py`: PASS (Coach, foco/reteste e ausência de diagnóstico sem amostra).
- Seção de lógica de `test_kinesis.py`: PASS (atraso, oclusão, LG exclusiva, comandos limitados, métricas). Seção que depende do BSP **não executada**.
- Compilação de todos os módulos Python e `bash -n entrypoint.sh`: PASS. Resultados brutos dos testes em `baseline_probes.json` (pré-edição) e `candidate_probes.json` (comparação final).
- Mediana de step sintético final: V5 ~0,021 ms; candidata ~0,033 ms neste host. Aumentou aproximadamente 0,012 ms por frame sintético. Não é perfil de custo da geometria qsim nem do servidor; medir p95/p99 do servidor e carga com logs durante partida real.

## Próximo Gate (quando o Quake nativo estiver disponível)
1. Confirmar as regras e física efetivas, mapa BSP e origem/hull; executar testes no Thunderstruck de rampas, degraus, gap e jump pad, verificando que a candidata não bloqueia navegação legítima. Registrar comandos e movimento real.
2. Abrir candidata em pasta/container isolados, verificar `connect 127.0.0.1:27976` e comparar a V5 na porta 27972. Confirmar ausência de interferência no servidor pessoal. Não executar PowerShell ou trocar atalhos da V5 antes de verificar dependência, portas e volumes. Use a pasta própria.
3. A/B em condições controladas: naturalidade, inversões reais, tempo de contato, pulos comandados vs. jump pads, frequência de redirecionamento, perda de movimento, reaquisição e perfil computacional. Não inferir ganho de aprendizado com essa bateria.
4. Reprocessar demos humanas originais, verificar a convenção do sinal em `quality_filter.py` e os regimes de jogo. Só depois calibrar quantidades de pressão/strafe e iniciar self-play do plano v1.3. Não otimizar para vencer bots ou ajustar Coach agora.

**Não substituir V5 pela candidata sem validação nativa.**
