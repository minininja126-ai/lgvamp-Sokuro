# Revisão da colisão — laboratório Kinesis LG Vamp
25/12/2026 · Cópia **V6-Lab-Collision** · Relatório final da etapa executável na VM.

## Conclusão
A limitação que invalidou 32 dos 120 duelos iniciais foi eliminada nas baterias realizadas no simulador. A correção é na física experimental do laboratório, não uma nova regra de decisão do bot. O Quake Live nativo já tem colisão entre jogadores; este patch não é carregado nele.

**A política de jogo V6 permanece congelada.** Embora as correções de coerência que motivaram a V6 continuem válidas em testes de código, a bateria ampliada não demonstra superioridade tática em relação à V5, e não certifica a transferência para humanos. Não se justifica ajustar a tomada de decisão com base apenas na vitória sintética.

## 1. Referência e correção
- Pacote original Autonomia: Kinesis-LG-V6-Lab-SelfPlay.zip, preservado; os dados originais continuam em `runs/pilot`.
- Original: 88/120 válidos, 32 sobreposições não modeladas. A perda teve viés claro: 20/36 duelos de distância curta, 8/48 de média, 4/36 de longa. Por versão: 17/60 na V5, 15/60 na V6.
- Causa: o callback de colisão do Pmove consultava BSP e sólidos do mapa, mas não os corpos dos outros jogadores.
- Correção: traço contínuo de caixa (CM_TempBoxModel + CM_TransformedBoxTrace), integrado ao Pmove do ioquake3 já usado pelo qsim. Usa CONTENTS_BODY, ignora o próprio jogador, considera posição e postura real do adversário (em pé/agachado), retorna o plano de impacto para o movimento nativo resolver o bloqueio/deslizamento. Não teleporta, não aplica empurrão artificial, não transforma corpo em obstáculo do grafo estático. Os raios do mapa permanecem separados.
- O motor continua sequencial; a versão final contrabalança a ordem da execução, vinculada à orientação do lote, e preserva mesma ordem para V5/V6 em cada condição. Isso controla parte do viés de ordem, mas não prova equivalência ao processamento nativo do servidor.
- O adaptador verifica sobreposição tridimensional em **cada subpasso**; se ainda houver, invalida a partida. A pose utilizada na colisão e no hitbox experimental vem do estado PMF_DUCKED, não meramente da tecla agachar.

## 2. Testes realizados
| Teste | Resultado |
|---|---|
| Cenários controlados em BSP sintético | Frente a frente, diagonal, corpo parado e encontro já em alta velocidade bloqueados. Sem colisão, trajetória idêntica com patch ligado/desligado. Resultados determinísticos, inclusive teste com ordem invertida. |
| Thunderstruck: smoke inicial | 4/4 válidos |
| Mesmas 120 condições do piloto, patch inicial | 120/120 válidos; os 32 anteriormente interrompidos agora completam |
| Repetição contrabalançada, versão final | 120/120 válidos; 61.891 ticks |
| Bateria ampliada, seeds novas, versão final | 480/480 válidos; 243.631 ticks |
| A/A 1 vs 6 processos, versão final | 8/8 em cada execução; 8 traces lógicos idênticos byte a byte |
| Testes de controlador, Coach e Fixed | 27.300 frames sintéticos de Duel; modos Coach/Fixed 3/3 sequências idênticas à V5, respectivamente; teste Coach passou |
| Auditoria independente de corpos | 117/600 bouts da versão final com contato aproximado (separação <= 0,5 u); 0 com sobreposição observada. 803 ticks de contato aproximado; não equivale a contagem de eventos de colisão. |
| Total | 740 execuções experimentais pós-correção, incluindo repetições e controles; 376.324 ticks verificados. Não são 740 amostras independentes. Nenhum token por partida. |

O piloto histórico e a primeira repetição foram guardados como referência. A bateria final usa 6 estilos × 5 adversários (4 tipos de mira, incluindo nível inferior) × 4 seeds × 2 orientações × 2 versões. O holdout humano e o arquétipo reservado nunca foram abertos. A fase/posição e ordem são contrabalançadas, mas o efeito de cada uma não foi isolado separadamente.

## 3. Desempenho exploratório — 480 bouts da bateria ampliada
- 240 condições completas pareadas (20 clusters de seeds; não tratar ticks nem todos os bouts como independentes).
- V5: dano próprio/tempo total 40,18 HP/s; exposição 95,80%; precisão agregada 40,17%.
- V6: dano próprio/tempo total 41,04 HP/s; exposição 96,79%; precisão agregada 40,68%.
- Diferença pareada na medida líquida (dano próprio menos recebido por segundo): média por cluster **-1,22 HP/s**, percentis bootstrap exploratórios de -3,01 a +0,57. Compatível com ausência de diferença; não é comprovação de vantagem nem de equivalência. MDE ilustrativo ~2,55 HP/s.
- As comparações por estilo/adversário são exploratórias: tight/reactive apontaram diferenças negativas no modelo; close positiva. Não converter isso em novas heurísticas de vitória; esses contrastes precisam de validação real e teste de naturalidade.
- No piloto contrabalançado a diferença foi -2,18 HP/s (percentis -6,14 a +1,84). A mudança de ordem alterou o resultado pontual; essa sensibilidade reforça o veto à promoção exclusivamente sintética.
- O motor didático preserva vantagem de consistência ao ficar sem contato; não há evidência de necessidade de ajustar agressividade, mira ou cooldown por estes números. Tampouco há demonstração de transferência de aprendizagem.

## 4. Limite real e segurança
Recuperei o BSP original do pacote oficial do servidor Steam e confirmei o mesmo SHA-256 do piloto anterior. Não foi redistribuído. Repeti a tentativa de qzeroded real em loopback com steamclient legítimo: a inicialização não completou a conexão Steam dentro do prazo de 60 s, e o processo foi encerrado. Não houve partida nativa nesta VM. Portanto este lote não libera os Gates B–F nativos do plano v1.3. LG/dano/cura/timing de rede ainda são aproximações; colisão em qsim não significa equivalência integral com Quake Live.

As versões V5 e V6 anteriores foram preservadas integralmente. Cópia atual: container Duel `kinesis-lg-v6-collision-duel`, porta local 27978, launcher nativo descartável `kinesis-lg-lab-native-collision`. Não altera servidor pessoal. O controlador V6 conserva SHA-256 0c187663b761bca1f73d0edce622315a3072f9d2c0305386ddb4c90f7df67531.

## 5. Como usar
Extraia em uma pasta nova. Para testar contra a V6 no Quake real, execute **Iniciar Kinesis LG.bat** na raiz. O jogo usa a imagem Docker já existente e conecta a 127.0.0.1:27978. O launcher Windows não pôde ser executado na VM Linux. O patch de colisão é exclusivo para testes do simulador Linux, compilável pelo script `lab/build_qsim_body.sh` sobre uma cópia temporária do commit upstream indicado; inclui prova automatizada sem mapa proprietário. O minqlx/headless preparado no laboratório continua sujeito ao smoke nativo. Não é necessário compilar qsim para jogar a partida humana nativa.

Ao testar, avalie naturalidade e dificuldade separadamente. Se perceber comportamento estranho, registre a situação (ex.: aproximação, salto, inversão). O próximo julgamento é no servidor real, não mais uma rodada de otimização cega no modelo.
