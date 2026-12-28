# Kinesis LG Vamp — Coach E1 (entrega técnica)

O bot competitivo V10 permanece congelado. Esta distribuição contém o Coach como componente separado do servidor, para análise de duelos privados LG, sem alterar a política de combate da V10.

## O que foi demonstrado

- Duelos técnicos autônomos em servidor local: partida normal completa de 600 s, começo/fim e ambos os participantes observados, dois registros QUIT=0, ledger de 14 armas e 100 acertos do cliente de teste. Houve 25 pontos recebidos não atribuídos à LG: a extração/fechamento funcionam, mas essa sessão fica **HOLD semântico**, permanentemente excluída de qualquer treino humano.
- QB1.4-R2: 16 controles; R5 de captura humana pendente: 13 controles; E1: 75 testes locais (74 portáteis e 1 que depende da instalação antiga). São testes de software, não evidência de aprendizagem.
- Perfis canônicos: quatro tight e wide exclusivamente P_V10_FROZEN. Guard: equivalência de 120 frames e rejeição de 10 alterações por perfil testado, detecção de truncamento e adulteração.
- Supervisor: 9 testes locais, 7 independentes da instalação externa; teste real de sala vazia verificou imagem, mounts e guard START/END limpo sem cliente, partida ou matrícula humana.
- Ponte pedagógica R2: 8 testes de registros prospectivos, dados certificados, congelamento da primeira baseline elegível sem omitir tentativas pendentes, diagnóstico contextual, retenção/generalização na janela de 24–72 h e extensão vinculada a evidências em cenários sintéticos. Não há evidência de aprendizagem humana.
- A preparação nunca matricula uma pessoa sozinha. Chaves e registro ficam em armazenamento local privado; confirmação de origem, condições e fase prospectiva são independentes. Não há sessão humana real certificada nesta entrega.

## Instalação e uso

Extraia o ZIP numa pasta de projeto (ex.: LG10) que seja irmã da instalação original `Kinesis-LG-V10-Lab`. Não extraia por cima do bot. São requeridos Python 3.12 e, apenas para o supervisor em uso real, Docker Desktop com a imagem original já instalada. Nenhum mapa proprietário, executável do jogo, banco de treino privado, captura pessoal, script de controle automático do cliente ou credencial acompanha este pacote.

Leia os manuais em `Coach_Supervisor_Candidate/README.md`, `CoachLab_E1_TechnicalFinalCandidate/README.md` e `Coach_PedagogyBridge_Candidate_R2/README.md`. Para verificar o estado (sem criar registro humano, abrir jogo ou treinar):

```
cd Coach_Supervisor_Candidate
python -B supervisor.py status
```

As suítes unittest em cada diretório podem rodar separadamente. Os dois testes de supervisor que verificam a fonte congelada e o teste de integridade E1 dependem da instalação original, não de arquivos distribuídos. O replay de verificação pública é inteiramente inventado, não derivado de uma partida pessoal.

## Limites

O Coach é tecnicamente implementado; origem humana, estabilidade do baseline, diagnóstico individual e retenção/generalização necessitam dados prospectivos de sessões genuínas. Não se declara eficácia humana verificada. Recomendações automáticas não são liberadas, movimento causal não é inferido de estatísticas agregadas e P0 estacionário permanece HOLD. HUD, observação e cálculos não substituem essa evidência. Não use os leitores em servidores públicos para automação de gameplay.

Os manifestos dos componentes registram hashes e testes de origem. O manifesto de distribuição lista exatamente os arquivos que integram este ZIP. As provas agregadas não incluem identidades, logs brutos, demos ou bancos pessoais. Todo uso humano deve ocorrer localmente, sob controle e consentimento do jogador.
