# Assistant Core

Primeira entrega: núcleo FastAPI independente com catálogo fixo,
leituras sintéticas e rascunhos que só um segundo operador autorizado
pode confirmar. Não modifica nem se conecta ao Escriture ou ao PIGE.

## Rodar no laboratório

Requer Python 3.12 ou Docker Compose V2. Sem chave de IA; o provedor é
deliberadamente local. O padrão `locked` não permite autenticar ou operar.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m pytest -q
python scripts/smoke.py
```

Para usar o Docker, copie `.env.example` a `.env` (0600) e
rode `docker compose up --build --wait`. Escuta apenas em **127.0.0.1:48160**.
Em laboratório, mude `CORE_MODE=demo` e gere três tokens individuais por
`python -c 'import secrets; print(secrets.token_urlsafe(36))'`.
Preencha as variáveis do operador, revisor e segundo tenant; não use
credenciais reais nem coloque os tokens em URLs, logs, commits ou prints.
Recrie o contêiner após mudar o ambiente. A documentação HTTP local fica em `/docs`.

## Exercício da API com dados sintéticos

Use o header `Authorization: Bearer <token>`.

| HTTP | Papel e resultado |
|---|---|
| GET /health/live | Sinal de vida, sem dados |
| GET /v1/tools | Lista somente ferramentas com permissão |
| GET /v1/read/escriture.work_queue_summary | Totais fictícios da fila, apenas no tenant vinculado |
| GET /v1/read/pige.enrollment_summary | Totais fictícios de matrículas, sem nomes |
| POST /v1/drafts | Operador envia `{"tool":"core.record_review","topic":"pige","decision":"revisar_resumo"}` |
| GET /v1/drafts/{id} | Prévia do rascunho para autor ou revisor autorizado |
| POST /v1/drafts/{id}/confirm | Revisor distinto envia `{"confirm":true}`, após ler a prévia |

O servidor define a identidade, o tenant e as permissões. O cliente não
pode escolher o tenant. A confirmação revalida a identidade, o escopo,
a permissão específica e a validade de 15 minutos. Uma confirmação
repetida durante a validade não gera efeito adicional. O resultado é um
evento **somente em memória** e `external_write: false`. O conteúdo some ao
reiniciar, não serve como trilha durável e não é uma implantação de produção.
Não há comandos, navegador, rede para conectores, dados de clientes,
cobrança, alteração fiscal, ações autônomas ou fornecedor real de IA.

## Fluxo Git

A CI de PR testa autorização, fluxo HTTP e container em modo fechado,
com token GitHub somente leitura e sem credenciais de serviços. Mudanças
entram por PR em `develop`; só a `develop` do mesmo repo pode promover a
`main`. A partir das branches protegidas, o workflow de canal valida o
commit real, reaplica o gate de promoção na main e prepara uma imagem
offline: pré-release em `develop` e SemVer estável em `main`. Use os
artefatos com `sha256sum -c SHA256SUMS`, `docker load -i
argws-assistant-core.docker.tar.gz` e `docker compose -f
compose.offline.yaml up --wait`. Ele não publica no GHCR, cria tag/release
pública ou instala em servidores. Proteja as branches e marque a CI
como obrigatória antes de promover. O passo de publicação pode ser
implantado separadamente com autorização operacional explícita.


## Contrato de integração 1.0 e painel

Abra `/panel` na mesma origem (iframe só na mesma origem). O nome de exibição
é **Assistant Core**; o host cadastra o nome e avatar (`spark`, `circle`,
`grid`) de cada aplicação. O painel demo mantém o token de teste em memória,
não grava em storage e não serve URL/JS indicada por catálogo ou usuário.

`GET /v1/contracts` devolve catálogo filtrado, esquemas JSON e exemplos. Um
host confiável registra `ApplicationContract` com `contract_version: "1.0"`,
`app`, `name`, `avatar` e lista `actions`. Cada ação define `id`, `label`,
`mode`, `input_schema`, `output_schema` e `example`. Veja `core/contracts.py`
e `test_catalog_is_not_a_grant_and_scoped_action_uses_session` para exemplos.
Ações de leitura precisam de `HostRead` tipado e de política independente
por tenant, principal autenticado e aplicação. O host resolve os perfis ao
montar essa política; catálogo não concede acesso. Não se aceita importar
contratos ou funções pelo browser. Novos hosts em produção devem usar sua
própria autenticação server-to-server e voltar a validar usuário e escopo
na execução da ação; os tokens demo não são credenciais de produção.

Somente os conectores fictícios Escriture/PIGE360 têm o fluxo de rascunho:
prévia expira em 15 minutos, revisão explícita de outro usuário e registro
local, sem efeito externo. Não há integração real, cobrança, escrita fiscal,
automação ou autorização prévia ativa nesta versão. Uma implantação futura
de autorizações prévias exige política persistente, consentimento, limite,
expiração, revogação e auditoria durável; não é simulada como pronta. A
telemetria de leitura da demo fica limitada em memória, sem valores do payload.

## Instalação central ou nativa

A mesma imagem serve os dois modos. Em modo central, mantenha a porta em loopback e
proteja a origem com TLS no proxy; mais de um host pode se autenticar com segredos
independentes. Em modo nativo, execute
`docker compose -f compose.yaml -f compose.native.yaml up -d`: não há porta publicada,
e só o backend host deve entrar na rede privada `assistant`. O pacote offline
também pode receber o mesmo override. A rede interna impede chamadas externas:
use recuperação local nesse perfil. Não monte socket do Docker nem banco do host.
Quando integrar o painel, o host pode servi-lo por proxy de mesma origem. O painel
demo não implementa login SSO; os adaptadores reais usam sua sessão e frontend nativos.

### Contrato server-to-server

O host verifica sessão, tenant ativo, perfil e permissão antes de emitir JWT HS256 de
uso único. Os segredos de 32+ bytes são exclusivos por host e chegam apenas ao backend
Core, via env/secret store. O deploy administrador declara `CORE_HOSTS_JSON` em
arquivo privado de ambiente (adicione-o com `env_file` em override privado, não
publique o arquivo). Exemplo sem segredo:

```json
{"pige":{"secret_env":"CORE_HOST_PIGE_SECRET","tenants":{"escola-sintetica":{"secretary":["catalog","knowledge","action:summary"]}}}}
```

Claims exatas: `iss` app; `aud` fixo `assistant-core`; `sub`, `tenant`, `role`
identificadores do backend (podem ser pseudônimos); `scope` é `catalog`,
`knowledge` ou `action:<id>`; `iat`, `exp` inteiros Unix com validade máxima
de 60s; `jti` UUID v4 diferente por chamada. Não reutilize em retries. O Core
revalida assinatura, finalidade, validade, replay e política por app/tenant/perfil.
O nonce em memória exige **um processo único**; múltiplas réplicas exigem store
compartilhado e não são suportadas neste recorte.

- `GET /v1/contracts`, scope `catalog`: devolve somente os descritores autorizados.
- `POST /v1/knowledge/{app}/answer`, scope `knowledge`: aceita `{"question":"…"}`,
  busca fontes aprovadas, versionadas e escopadas; retorna `answer`, `sources`
  e `provider`. Não envia pergunta livre, PII, ou fontes privadas a um provedor.
- `POST /v1/actions/{app}/{action}`, scope `action:<id>`: ações com
  `execution:"host"` retornam HTTP 409 se autorizadas; o backend do host executa
  a operação com a ACL local, sem mandar documentos ao Core. O catálogo
  contém esquemas de resumo e simulação de cobrança **sem emissão** no PIGE,
  contagens de XML pendente e prévia **sem escrituração** no Escriture.
- Acesso por catálogo não concede autorização; ações ausentes permanecem
  proibidas. Nenhum mecanismo de autorização automática está habilitado.

### Conhecimento e provedor

`core/knowledge.json` tem manuais/FAQ/exemplos fictícios aprovados para a demo.
A implementação recupera trechos por palavras-chave e mostra ID/revisão da fonte;
não houve treinamento nem fine-tuning. O modo padrão responde localmente com
trechos e informa quando não encontra evidência. No modo central, para usar a
[Responses API oficial](https://developers.openai.com/api/reference/resources/responses/methods/create),
configure `CORE_KNOWLEDGE_PROVIDER=openai`, `CORE_OPENAI_MODEL` e
`OPENAI_API_KEY` no mesmo ambiente privado do backend. Vai apenas texto global
explicitamente aprovado, sem pergunta livre, ferramenta, link de fonte ou dado
por tenant. `store: false` desativa o armazenamento do objeto de resposta para
reutilização na API, não constitui promessa geral de retenção zero. Em falha,
retorna os trechos locais sem expor segredo. O CI simula o contrato HTTP sem
chave real. Antes de uso real, substitua/valide as fontes por manuais aprovados.

**Estado opcional em disco:** para preservar replay/revogação entre reinícios,
monte um diretório SQLite dedicado em disco local, com dono UID/GID 10001,
e configure `CORE_STATE_FILE=/state/core.sqlite` no ambiente privado.
O estado em disco registra a decisão de autenticação por app, tenant, sujeito e
escopo (últimos 10.000 registros), sem bearer, payload ou resposta. Um operador
do host com acesso ao volume pode revogar um sujeito com
`python -m core.state /state/core.sqlite revoke APP TENANT SUB`. Sem esse volume,
o nonce é volátil e não há revogação persistente; é modo de piloto.
SQLite não é solução multi-host/replicada. Cada emissor `iss` corresponde a uma
instalação confiável com uma chave. Para duas instalações independentes do
mesmo produto, use duas instâncias Core nesta versão. Revogar aqui não substitui
remover a permissão no sistema de origem. A trilha do Core cobre o acesso ao
contrato (não a execução de operações locais dos hosts).
