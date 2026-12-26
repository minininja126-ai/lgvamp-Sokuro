# Kinesis LG Vamp — aperfeiçoamento da tomada de decisão
V6 congelada → V7 experimental · 25/12/2026 · Duel, Thunderstruck

## Objetivo
Aprimorar a movimentação, não aumentar artificialmente a mira ou somente vencer bots. Nesta etapa a Autonomia foi aplicada com referência antes de editar, hipóteses separadas, validação em seeds novas, revisão de regressão e cópia reversível. As demos humanas filtradas davam associação descritiva, não prova causal: 12/12 encurtavam strafe sob pressão, 11/12 prolongavam quando o adversário atrasava a mira. Isso justifica testar uma resposta contextual, não copiar tempos universais.

## Diagnóstico a partir de registros anteriores
Na bateria de colisão corrigida de 480 bouts, o estilo tight permanecia em intenção burst em aproximadamente 24,8% dos frames visíveis de baixa pressão, reactive 21%. Estado pós-decisão não comprova que cada burst era ruim; por isso adicionei telemetria de pressão **antes** de decidir. Em código havia também uma dificuldade concreta: cancelar uma rajada por atraso de mira dependia de acumular >0,22 s de evidência na mesma direção já sob observação atrasada. As inversões rápidas de 75–200 ms reiniciam a evidência direcional, dificultando detectar que a pressão já terminou. Uma rajada planejada deve poder terminar cedo sem inventar reações instantâneas.

A instrumentação apenas observa. Quatro traces históricos (V5 e V6, ambas as orientações) foram reproduzidos exatamente, exceto pelo novo campo de telemetria. Não foram adicionadas informações ocultas, mira mais forte, velocidade especial, mudanças nos dados de saúde ou comportamento do Coach/Fixed.

## Hipóteses testadas
- **Gated:** reduz suavemente a utilidade de iniciar ADAD de baixa pressão, mantendo opção de rajada e comportamento sob pressão confirmada. Não proíbe o estilo tight nem transforma o bot em paciente.
- **Release:** permite encerrar a sequência depois de pelo menos dois flips se houver perda sustentada de contato, amostra retardada posterior ao início da rajada, o adversário efetivamente estiver disparando e a ameaça/beam forem baixas. Mantém a direção atual por um compromisso breve, em vez de inverter gratuitamente.
- **Combined:** ambas as alterações em conjunto.

Todas alteram exclusivamente a escolha de ações de Duel. A física, mira, perfis de dificuldade, integridade dos comandos, geometria e lógica do Coach/Fixed são preservadas. Cada hipótese possui fonte congelada e gerador em `lab/variants/`.

## Triagem experimental: 480 duelos
120 condições completas por política, 15 clusters de seeds, quatro estilos e cinco oponentes com miras distintas (predição, amortecimento, ritmo, reativa e mira nativa). O oponente de nível 2 representa 20%. Todas as 480 execuções concluíram sem sobreposições. Um cenário de spawn não produziu exposição nas quatro variantes, em ambos os lados e nos quatro estilos; mantido com zero no saldo por tempo total, não descartado pelo desfecho. Os critérios de seleção foram registrados no manifesto antes da execução.

| Política | Diferença líquida pareada (HP/s) | Início de burst sob baixa pressão | Tempo em burst sob baixa pressão |
|---|---:|---:|---:|
| V6 | referência | referência | 14,63% |
| Gated | +1,10 | −54,2% | 10,06% |
| Release | +1,12 | −5,6% | 11,86% |
| Combined | +1,05 | −52,6% | 8,40% |

As três passaram os vetos exploratórios. Escolhida combined para a única validação primária em seeds novas, porque ataca os dois mecanismos e reduz com maior intensidade o tempo em rajadas sem pressão. A diferença pequena entre médias sintéticas não foi usada para declarar superioridade de uma alternativa. O teste nativo e o holdout humano continuam fechados.

## Validação independente: 720 duelos, 360 condições completas, 30 clusters
Todos os seis estilos, cinco oponentes e ambas as orientações, seeds diferentes da triagem. Todos os 720 duelos válidos; nenhuma sobreposição de corpos. 395.484 ticks auditados. Mesma precisão nominal de mira e nível 4 nas duas políticas.

| Indicador | V6 | Combined | Efeito observado |
|---|---:|---:|---:|
| Inícios de burst por segundo visível de baixa pressão | 0,234 | 0,085 | −63,7% |
| Fração de frames visíveis de baixa pressão em burst | 13,82% | 6,31% | −54,3% |
| Inícios sob pressão alta | referência | 105,6% | +5,6% |
| Inversões laterais reais por segundo (agregado) | 2,911 | 2,741 | −5,9% |
| Precisão de LG observada (agregado) | 40,62% | 40,51% | −0,11 pp |
| Exposição agregada | 96,70% | 97,09% | +0,39 pp |
| Saldo de dano por tempo total (diferença pareada, por cluster) | referência | +1,09 HP/s | intervalo bootstrap exploratório +0,27 a +1,93 |
| Saldo por tempo de exposição (diferença entre razões de somas por cluster) | referência | +0,98 HP/s | sem clusters de denominador zero |

Preservou participação sob pressão e diversidade de estilos (tight e reactive continuam bem mais propensos a burst do que patient). O saldo por oponente melhorou contra quatro de cinco; contra a mira preditiva nível 5, estimativa −1,20 HP/s (dentro do veto predefinido, não chamar superior universal). Diferenças por estilo foram positivas nos seis. A razão descritiva de duração de strafe alto/baixo, em intervalos válidos terrestres, caiu em cinco dos seis estilos (ex.: tight 0,875 → 0,50; reactive 0,889 → 0,50; patient 0,60 → 0,62). Não é a mesma definição das demos humanas, então indica a direção da adaptação, não calibração numérica ao comportamento humano. A precisão nominal permanece idêntica; a pequena diferença observada é resultado do movimento e interação.

**Resultado:** os critérios predefinidos passaram para a política combined, incluindo preservação do contato, aumento da resposta sob pressão, redução de rajada sob pressão baixa e efeito sintético líquido positivo. A melhora é limitada à simulação e ao mecanismo de decisão; não significa prova de aprendizagem/eficácia real. Não alterar as métricas, as heurísticas de mira, nem aumentar dificuldade para obter esse ganho.

## Certificação da integração
Testes unitários adicionais de término de rajada (não dispara com cue antigo, ausência de disparo ou pressão real), equivalência de código de mira/geométrica, Coach/Fixed idênticos em sequências de 3 seeds por modo. Teste de regressão de Duel 27.300 frames com níveis e estilos diferentes aprovado, incluindo os bugs corrigidos na V6. A versão anterior e todos os registros históricos permanecem intactos em seus arquivos. As telemetrias novas são anexadas aos resultados de laboratório, não ao comportamento real do bot.

## Modo mix (todos os níveis)
A verificação inicial de 120 duelos teve seis clusters por nível. Indicou ressalvas nos níveis 4 e 5. Foi fixada uma nova bateria, 480 duelos com 24 clusters por nível, antes de abrir seus resultados. Consultar resumo abaixo. Não ocultar a primeira amostra.

| Nível | Primeiro smoke (Δ líquido HP/s) | Expansão independente (Δ líquido HP/s) | Percentis bootstrap na expansão | Δ exposição na expansão |
|---|---:|---:|---|---:|
| 1 | +2,90 | +3,41 | +0,92 a +5,76 | −0,80 pp |
| 2 | +2,80 | +0,56 | −3,18 a +4,96 | −0,26 pp |
| 3 | +2,42 | +2,30 | −0,38 a +4,98 | −1,74 pp |
| 4 | −4,26 | +1,17 | −1,31 a +3,64 | −0,43 pp |
| 5 | −3,91 | +3,23 | −1,26 a +8,30 | +0,30 pp |

A ressalva inicial não se repetiu na amostra ampliada. Todas as estimativas pontuais positivas, perdas de exposição menores que 2 pp, vetos atendidos. Os intervalos por nível são largos (sobretudo 2/5), logo não afirmar benefício provado em cada nível isolado. Nenhum ajuste específico por nível foi necessário. A política combinada é a mesma congelada em todos os testes principais; não foi recalibrada após as avaliações.

## Entrega final e fronteira de validade
- 1.800 bouts novos (480 triagem + 720 validação + 120 smoke mix + 480 expansão mix), todos válidos dentro do modelo; mais 12 smoke preflight e 4 replays de instrumentação. As falhas técnicas da primeira instrumentação V5 foram corrigidas antes das baterias válidas; não foram tratadas como resultado tático. Logs históricos da V6 (740 execuções) já estão preservados separadamente.
- O controlador ativo da cópia foi substituído pela variante combined, com SHA-256 `280feb0289c54df10daa4239e0dfac66333817e760a984102f03f16fb9c82026`, igual ao código testado. A V6 original (hash 0c187663b761bca1f73d0edce622315a3072f9d2c0305386ddb4c90f7df67531) continua congelada na pasta baseline. Nenhuma versão anterior ou servidor pessoal foi sobrescrito.
- Ao jogar, extraia em pasta nova, abra Iniciar Kinesis LG.bat, porta 27979. O binário original do Quake no ambiente da VM ainda não validou conexão Steam; o servidor Windows não foi executado nesta etapa. O usuário já tem Docker e a imagem usados nas versões anteriores.
- Não promover para versão estável nem afirmar ganho de aprendizagem antes do A/B humano e dos testes nativos do plano v1.3. A V7 ficou mais contextual e obteve ganho sintético em amostra independente; o benefício de naturalidade contra humanos é hipótese plausível, não fato estabelecido. A variante não altera as taxas de mira, as reações programadas do perfil de dificuldade, o Coach/Fixed ou a colisão do servidor real.
