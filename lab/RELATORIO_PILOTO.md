# Resultado da primeira execução bot contra bot
25/12/2026 · Kinesis LG Vamp · V5 congelada e V6 candidato · **Exploratório: qsim não certificado contra qzeroded.**

## O que foi efetivamente executado
O servidor original foi baixado da Steam (app 349090, modo anônimo autorizado), a biblioteca qsim e o minqlx foram compilados; o mapa original Thunderstruck foi extraído e usado localmente. A inicialização de qzeroded na VM parou na conexão do Steam Gameserver, mesmo no modo offline. Por isso não houve partida nativa. O servidor não ficou rodando em segundo plano.

Como trilha contingencial, implementamos o laboratório com movimento real do BSP e biblioteca de movimento qsim do commit de referência. Dois controladores funcionam em passos sincronizados de 25 ms. O tiro, a vida e vampirismo no harness são aproximações explícitas. O filtro preserva casos não modeláveis, particularmente sobreposição de corpos.

| Etapa | Resultado |
|---|---|
| A: baseline e coerência | V5 e V6 congeladas; testes V6 anteriores preservados, smoke geométrico com mapa real passou. |
| B: duas políticas | 4/4 duelos exploratórios válidos; trocas de dano registradas. Plugin de smoke nativo preparado, ainda não executado em minqlx. |
| C: coleta | 120 traces, 51.053 ticks auditados, contabilidade de dano bruto/curas, cadência e sequência de ticks confirmadas nos arquivos. Formato comprimido; sem LLM. Exposição proxy geométrico e projeção demo-equivalente ainda não certificada. |
| D: piloto | 120 bouts de até 20 s; 88 válidos no modelo e 32 interrompidos pela limitação de colisão entre jogadores. Não passar Gate D nativo. |
| E/F: otimização, validação humana, promoção | Não executadas. A infraestrutura prepara avaliação, mas não autoriza calibrar decisões ao simulador. Sem holdout humano novo, sem alegar melhoria de aprendizagem. |

### Paralelismo medido (oito bouts A/A de 10 s)
| Workers | Segundos de relógio | Bouts/s |
|---:|---:|---:|
| 1 | 4,757 | 1,68 |
| 2 | 3,183 | 2,51 |
| 4 | 1,870 | 4,28 |
| 6 | 1,489 | 5,37 |

Cada execução A/A teve as mesmas sete partidas válidas e uma inválida. Os oito traces descompactados de 1 worker e 6 workers foram **byte a byte idênticos**. Tempo de pilotagem: 16,274 s para 120 bouts (51.053 ticks = 1.276,325 s de tempo simulado, incluindo truncamentos). Isto não mede capacidade do servidor dedicado. O volume comprimido total dos experimentos foi da ordem de 15 MB. Não precisou de modelo de linguagem por partida.

### Piloto em estrela
3 estilos de candidato (tight, reactive, patient), 5 oponentes (mira reativa nível 4, preditiva 5, central amortecida 4, ritmo 5 e reativa 2), 2 seeds, 2 orientações, 2 versões. As políticas congeladas enfrentaram as mesmas condições previstas. O modo inferior representou 20% das células. A V6 mantém sua mira original, que não mudou na revisão de coerência; a mira dos adversários foi variada independentemente de seu controlador base. O holdout não foi aberto.

| Resultado | V5 (60) | V6 (60) |
|---|---:|---:|
| Válidos exploratórios | 43 | 45 |
| Inválidos por sobreposição de corpos não modelada | 17 | 15 |
| Eliminações (término do bout) | 33 | 34 |
| Timeout (censurado para eliminação) | 10 | 11 |
| Exposição média por tempo total, válidos | 94,37% | 95,52% |
| Dano bruto/s por tempo total, válidos | 41,02 | 41,72 |

**Não comparar a última média como prova de ganho:** são conjuntos sobreviventes diferentes (43 vs. 45). Dos 60 pares previstos, somente 37 são válidos nas duas variantes. Mesmo nesses, a estimativa exploratória de diferença em saldo de dano/s, agregada por seed, foi aproximadamente **−3,10 HP/s** (percentis de reamostragem agrupada: −7,44 a +0,60). Não demonstra que V6 seja melhor nem que seja inferior; a seleção de validade, a aproximação do tiro e a falta de equivalência física causam incerteza adicional. Os valores estão em pilot/analysis.json. Oito grupos de seed não demonstram poder suficiente; a sensibilidade de dimensionamento do piloto é ilustrativa apenas.

### Controles artificiais
Mira de centro acertaria geometricamente 97,2% dos frames da oscilação pequena artificial, contra 41,1% da preditiva; mira de ritmo alcançou 76,5% no padrão periódico, contra 45,2% da preditiva. Essas diferenças mostram que a suíte não compartilha um único vício de reação. Contudo, a mira reativa/central ainda erra muito o movimento linear (2,6% de frames geométricos no controle). As referências fortes precisam calibração real; não constituem retratos validados de jogadores humanos. Todos os resultados em control_aim.json.

### Decisão
O laboratório já realiza confrontos de duas políticas e gera evidências sem tokens. Mas seria erro alterar a V6 para maximizar vitória nesses dados: 26,7% dos bouts terminaram em um defeito do modelo, não em uma consequência válida da física real. Não implementei remendos na simulação para ocultar isso nem apliquei otimização exploratória ao bot. O arquivo kinesis_brain.py nesta cópia é byte a byte o da V6 candidata entregue anteriormente.

## Próxima ação
Rodar o smoke nativo no PC ou em outra VM que complete a conexão Steam; conferir os dois bots, regras efetivas de LG Vamp, teto de vida, dano bruto, física, latência e telemetria. Validar 10 ciclos headless e o impacto de logging/concorrência. A partir daí repetir um piloto nativo e decidir se há necessidade de calibrar o bot, preservando V5 e V6, sem mexer no Coach. O treino manual com você pode acontecer em paralelo: esta cópia usa servidor e porta separados. Não usar os resultados exploratórios como selo de naturalidade ou superioridade.

## Validação técnica
- Testes unitários 5/5: raio e caixa (simulador de jogo), vampirismo explícito, isolamento de snapshots e RNG, regras, interface nativa simulada e restrição a bots dedicados.
- Verificador de logs: 120 traces de piloto / 51.053 ticks, 4 smoke / 3.200 ticks, 8 A/A idênticos em 1/6 workers.
- Compilação Python e sintaxe do shell: passada.
- PowerShell Windows e integração nativa minqlx: ainda não executados.
