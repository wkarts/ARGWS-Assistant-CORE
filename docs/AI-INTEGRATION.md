# Assistant Core · conversa por API e distribuição OCI

O repositório Core é a origem única do motor, painel de conversa, avatar móvel,
transcrição, SDK de integração e imagem `ghcr.io/wkarts/argws-assistant-core`.
Esta versão integra somente a OpenAI: Responses API e transcrição de gravações.
Gemini, Claude e modelos locais não estão implementados nesta entrega.

## Instalação junto da aplicação

Cada aplicação distribui seu Compose completo com `assistant-core`, sem porta
publicada. Nos Composes online do Escritura e PIGE360, o `.env` define
`ASSISTANT_CORE_IMAGE=ghcr.io/wkarts/argws-assistant-core:latest`; o serviço usa
`${ASSISTANT_CORE_IMAGE:-ghcr.io/wkarts/argws-assistant-core:latest}` e
`pull_policy: always`. O backend e o Core compartilham somente o volume privado
`assistant_transport`: Core grava a chave exclusiva e o backend monta em modo
somente leitura. Ambos os contêineres usam UID 10001. O Core mantém seu volume
`assistant_state`; o host mantém conversas, originais, aprovações, filas e recibos
em seu armazenamento privado existente. Nunca compartilhe volumes entre instalações.

O Core tem rede interna com o backend e uma rede de saída para a OpenAI. O endereço
interno é fixo, `http://assistant-core:8000`, e as requisições têm HMAC, timestamp,
nonce persistente e vínculo exclusivo ao produto e UUID da instalação. Não há URL
arbitrária nem credencial de publicação nos produtos. A primeira requisição assinada
vincula o serviço à instalação; a mesma chave não pode autorizar outra instalação.

A aplicação importa o SDK do artefato versionado produzido neste repositório. O SDK
contém a validação do contrato e os guardas que executam no processo do host. Os
serviços fiscais/escolares permanecem no host. Quando o volume de transporte está
montado, **inferência e configuração do serviço de IA vêm da imagem Core**.
Os ativos visuais sempre vêm do SDK empacotado no host, cuja API usam; não são
substituídos por arquivos de um serviço antigo. A configuração confere a versão
do serviço com a do SDK e informa incompatibilidade. Sem esse volume, o pacote
suporta execução integrada no próprio processo,
adequada ao perfil desktop. O código é o mesmo, com trava de versão e integridade.
Uma falha do Core não inicializa outro provedor: exibe indisponibilidade. O avatar
continua acessível com seus ativos empacotados durante a falha.

O instalador normal sobe todo o conjunto. O administrador configura chave, modelo,
limite de resposta, política de compartilhamento e voz na **aplicação nativa**.
Salvar a configuração não chama a OpenAI. A chave fica cifrada no estado do Core,
não aparece na resposta de configuração nem é enviada ao navegador. Não existe
login ou conta adicional do agente. Obter uma imagem GHCR privada pode exigir
credencial do registro durante o build/pull; após obtida, a inicialização usa os
artefatos locais. Publicação pública do pacote depende da visibilidade escolhida
pelo proprietário no GitHub Packages.

## Git Flow, atualizações e rollback

- PRs de trabalho vão para `develop`; CI valida v1, SDK, serviço OCI e chat desktop/móvel.
- PR do mesmo repositório pode publicar uma imagem **candidata**, identificada pelo
  número da PR e SHA, sem alterar os aliases develop, main ou latest. Serve para
  homologação coordenada dos hospedeiros; não é uma release de produção.
- Push em `develop` publica pré-release SemVer, imagem por versão, alias `develop`,
  SDK, digest e pacote offline. Não publica aliases estáveis.
- Após publicar a pré-release completa, o workflow abre uma única PR
  `develop → main`, ou reutiliza a existente. Reexecuções não duplicam a PR;
  um pipeline antigo não promove um SHA que já foi substituído em develop.
- `main` recebe PR `develop → main`, `release(patch|minor|major): ...`. O CI confere
  essa origem e promove o mesmo digest da pré-release validada, sem reconstruir,
  publicando automaticamente release SemVer, `main` e `latest`.
- A promoção aprovada para este repositório autoriza automaticamente o CI criado
  pelo bot para a PR `develop → main`, espera seu sucesso e faz merge do SHA exato.
  Confere a pré-release completa e a igualdade da árvore antes da promoção.
  Falha de teste, conflito, revisão pedindo alterações ou proteção de branch
  interrompem o processo. Não há deploy em servidores.
- A automação usa `GITHUB_TOKEN` com `contents`, `pull-requests` e `actions: write`. Habilite
  `Allow GitHub Actions to create and approve pull requests` nas configurações
  de Actions do Core. A autorização de execução só alcança o CI da revisão publicada,
  neste repositório e nesta PR; não aprova PRs de forks ou outras branches.
  Uma GitHub App de promoção pode ser configurada com
  a variável `PROMOTION_APP_CLIENT_ID` e o secret `PROMOTION_APP_PRIVATE_KEY`,
  restrita a este repositório, com Contents, Pull requests e Actions: write.
  Nenhum segredo acompanha o produto e nenhuma proteção de branch é alterada.
  Após o merge, um despacho explícito publica a release e `latest`, inclusive quando
  o token do Actions não dispara outro evento `push`. O despacho confere o SHA de
  main; reexecuções retomam uma publicação pendente sem repetir o merge.
- O hospedeiro incorpora `core-image.json` da release aprovada como referência de
  SDK, revisão e digest para os testes e o pacote offline. O Compose online mantém
  `ASSISTANT_CORE_IMAGE` no `.env`, com `latest` como padrão, e a integração verifica
  a compatibilidade do SDK/serviço. Atualize aplicação e agente em conjunto. Uma
  atualização do agente não baixa código na inicialização.
- Rollback seleciona o digest anterior, preservando volumes. O protocolo 1.0 e o
  esquema privado v1 são compatíveis nesta atualização. Não use múltiplas réplicas:
  o estado privado e a coordenação ainda são de uma única instância por instalação.
- Backup requer **estado do host + assistant_state + assistant_transport**, com
  suas chaves. Restore de um conjunto deve preservar a identidade da instalação;
  cópias para novas instalações exigem novo estado/chave, não compartilhar históricos.

O pacote offline inclui imagem Docker/OCI, SDK, checksums e Compose. Carregue o
arquivo com `docker load`, use o Compose offline com tag exata e `pull_policy: never`.
O serviço sobe sem registro ou Hub de modelos. Conversar com GPT e transcrever
requer conexão à OpenAI: nenhum modelo GPT local é distribuído.

## Adaptador em qualquer tecnologia

A interface é JavaScript independente de framework. `ARGWSLauncher.mount` fornece
o avatar; `ARGWSOperator.mount` recebe transporte autenticado, contexto e download
nativo; `ARGWSSettings.mount` recebe transporte reservado à administração. Todos os
ativos são fornecidos pela aplicação na mesma origem, sem chave de API no cliente.
PHP/Laravel, Node.js, Java, .NET e outras tecnologias podem implementar os mesmos
contratos HTTP. O SDK Python incluído é a referência executável; não se afirma que
já existam SDKs nativos nessas outras linguagens.

O host estabelece produto, instalação, usuário e contexto usando sua autenticação.
Cada operação declara JSON Schema, permissão, risco, efeitos, modo, aprovação e
idempotência. A IA só recebe funções autorizadas. O host revalida os argumentos,
prepara pelo serviço nativo e exige revisão da versão/hash exatos antes de gravar.
Não exponha banco, shell, navegador, URL genérica nem função de aprovação ao modelo.

O adaptador implementa `authorize`, `can_view`, `prepare`, `execute_atomically`,
`receipt`, anexos/download, `knowledge` e `can_configure_ai`. As rotas equivalentes
estão em `argws_assistant/http.py`; o transporte privado do serviço está em
`argws_assistant/gateway.py`. Mudanças de protocolo incompatíveis exigem uma nova
versão e atualização testada dos hospedeiros.

## Conhecimento, dados e autonomia

`assistant.knowledge.json` é a lista de fontes oficiais revisadas do host. O comando
`python scripts/package_knowledge.py <manifesto> <saida.py>` inclui os textos e
SHA-256 no pacote. O adaptador filtra fontes por módulo/portal e o Core recupera os
trechos relevantes localmente, com origem e versão. Isso é **consulta documental**,
não treinamento. Atualize manuais e a lista ao adicionar/alterar módulos. Um módulo
documentado sem ferramenta é explicado como lacuna; documentação não concede execução.

Mensagens vão à OpenAI somente após ativação. Originais dos anexos continuam no host.
Compartilhar resultados/análises exige política habilitada pelo administrador e
opção marcada pelo usuário em cada mensagem. Gravações só são enviadas após clicar
em transcrever; o texto volta ao rascunho e nunca executa comandos automaticamente.
A transcrição não é OCR fiscal e não cria um documento fiscal a partir de imagem.

Cada turno tem até quatro respostas do modelo/seis ferramentas, contexto limitado,
sem retry automático de chamadas pagas. Conversas e tentativas são privadas e
persistentes; reenvio da mesma chave retorna a mesma resposta. Consultas podem ser
executadas; gravações apenas geram propostas. O modelo não pode aprovar propostas.
Não há transmissão fiscal, comunicação externa ou automação financeira implícita.

## Homologação e limites

Testes de protocolo usam transporte HTTP controlado e credenciais fictícias, sem
consumir API paga. Eles comprovam formato, isolamento, limites e bloqueio de efeitos;
não comprovam a qualidade das respostas de um modelo real. A homologação real da
OpenAI depende de modelo/chave habilitados na instalação e autorização de consumo.
A cobertura de operações continua sendo a matriz de cada hospedeiro; esta mudança
não converte todas as rotas nativas em ferramentas e não representa 100% do escopo.

Uma integração complementar com ChatGPT pode ser um plugin/MCP autenticado ou GPT
Actions. Ainda não é fornecida: uma skill sozinha não autentica a aplicação nem
substitui seus serviços, permissões e confirmações. A prioridade entregue é a API.

Fontes de protocolo consultadas em 2026-12-02:
- https://developers.openai.com/api/docs/guides/function-calling
- https://developers.openai.com/api/docs/guides/conversation-state
- https://developers.openai.com/api/docs/guides/speech-to-text
- https://developers.openai.com/plugins/quickstart

## SDK 0.5 — destino da operação e consentimento da conversa

O contexto autenticado continua sendo definido pelo host. O adaptador pode declarar
um campo tipado `scope` nas operações para resolver empresa, estabelecimento e período
do pedido, sem alterar a sessão. O host deve validar as permissões do destino em cada
consulta, prévia, aprovação, execução, retomada e download. O Core não interpreta IDs
como autorização. Propostas e respostas continuam privadas na conversa de origem.

`PUT /conversation/data-sharing` recebe `id`, `revision`, `enabled` e `confirmed=true`.
A escolha começa desativada, pertence ao usuário/contexto/conversa e pode ser revogada.
Mudanças na configuração de IA invalidam a escolha anterior. Revogação durante a
inferência interrompe os próximos passos. Anexos originais não são enviados por isso.
O `share_data` por mensagem continua compatível com integrações anteriores.

Uma prévia pode informar `summary.can_execute=false` para apresentar pendências sem
habilitar aprovação de uma operação vazia. A geração de vários artefatos pode retornar
`periods: [{period, result: {download, artifact}}]`; o painel oferece cada download.
A conversa permite até 20 chamadas tipadas em 10 rodadas, sempre sem ferramenta de
aprovação e mantendo limites de mensagem, resposta e validação de acesso.

Validação: `pytest` (74 testes), `scripts/browser.sh` (Chromium desktop/móvel), sem
API paga. Não comprova cobertura funcional de um hospedeiro; essa evidência pertence
aos testes e à matriz do adaptador.

### Apresentação e administração

SDK 0.8.0: os resultados são formatados localmente, sem compartilhamento adicional. Tabelas, paginação, ausência de dados e arquivos disponíveis aparecem no chat; downloads não usam o bloqueio global do compositor. `sources` permanece no histórico para rastreabilidade, sem renderização automática na conversa. O modelo usa documentação como apoio interno e responde com o resultado do pedido.

Monte `ARGWSSettings` somente na área nativa de Sistema, protegida por administrador; `ARGWSOperator` não utiliza `onSettings`. Os endpoints de configuração/modelos preservam a verificação de autorização do host em todas as chamadas.
