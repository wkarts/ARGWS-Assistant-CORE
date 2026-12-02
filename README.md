# Assistant Core · IA integrada

A versão 0.4 acrescenta conversa com GPT pela API OpenAI, avatar móvel, anexos no
compositor e transcrição opcional. O Core é distribuído em imagem própria no GHCR,
com SDK e contratos versionados para os hospedeiros. Leia [instalação, contrato e
limites desta entrega](docs/AI-INTEGRATION.md). O contrato v1 permanece compatível.

# Assistant Core 0.3.0

Núcleo genérico para aplicações com sessão e permissões próprias. Os adaptadores publicam ações tipadas; o Core autentica a instalação e autoriza cada ação. O host prepara a prévia, obtém a confirmação do operador e executa seu serviço de negócio. Dados fiscais, escolares e financeiros permanecem no host.

## Distribuição integrada (padrão)

O Core vem incluído na imagem/pacote do PIGE360 e do Escriture, com versão e integridade fixadas. Não exige servidor central, instalação avulsa, conta adicional ou acesso ao registro após obter o pacote. O SDK 2.0 mantém estado privado por instalação, contexto e usuário, propostas, aprovação explícita, fila recuperável, anexos e avisos privados. Consulte [contrato, instalação, backup e limites de aceite](docs/EMBEDDED.md). Os testes dos hosts e suas matrizes determinam a cobertura; não há declaração de conclusão integral.

## Integrações legadas v1

| Adaptador | Consultas | Operação confirmada |
|---|---|---|
| Escriture | Pendências de XML e prévia de escrituração | Escrituração fiscal de documentos conferidos, com prévia persistente, expiração, ACL, bloqueios, controle de versão e idempotência nativos |
| PIGE360 | Matrículas, pendências documentais e simulação de cobrança | Cobrança interna ou enfileiramento Pix/boleto pelo serviço nativo, com prévia persistente, confirmação, revalidação de pagador/configuração, auditoria e idempotência |
| Outras aplicações | Catálogo JSON ou implementação de `ApplicationAdapter` | Mesmo contrato; o adaptador do host deve implementar suas regras, confirmação e transação |

Registrar um contrato não implementa a integração de uma aplicação nova e não concede acesso. A execução não aceita SQL, shell, URLs, importação de funções, nomes de módulos ou credenciais fornecidas pelo navegador. O Core não abre conexões aos bancos dos hosts.

## Instalação separada legada v1 (opcional)

Python 3.12 ou Docker Compose V2. Copie `.env.example` para `.env`, proteja suas permissões e configure uma política explícita. Execute `docker compose up --build -d --wait`. O volume `core_state` preserva nonces, revogações e auditoria; a imagem executa como UID 10001 e o sistema de arquivos é somente leitura. Sem hosts configurados, o serviço permanece fechado.

O modo central publica somente `127.0.0.1:48160`; a origem acessada pelos hosts deve ter TLS válido. O modo privado usa `docker compose -f compose.yaml -f compose.native.yaml up -d`, sem porta publicada, na rede interna `assistant`. Conecte somente os backends autorizados. No Escriture o alias é `core`; no PIGE360 configure o alias `assistant-core` nessa rede. Não disponibilize o endpoint do Core diretamente ao navegador.

`GET /health/live` verifica o processo. `GET /health/ready` exige hosts e estado persistente acessível. Operações de escrita não são autorizadas sem persistência. O arquivo SQLite deve estar em disco local; réplicas em máquinas diferentes exigem um backend de estado compartilhado, que não faz parte desta implementação.

## Identidade por aplicação e instalação

A política `CORE_HOSTS_JSON` fica no ambiente privado do servidor. Cada instalação usa um segredo independente de 32 a 512 bytes, referenciado por uma variável `CORE_HOST_*_SECRET`. Exemplo de estrutura, sem segredo:

```json
{"escriture":{"installations":{"escritorio-a":{"secret_env":"CORE_HOST_ESCRITURA_A_SECRET","tenants":{"escritorio-a:1":{"admin":["catalog","knowledge","action:xml_pending","action:bookkeeping_preview","action:book_document"]}}}}},"pige":{"installations":{"escola-a":{"secret_env":"CORE_HOST_PIGE_A_SECRET","tenants":{"escola-a:ALIAS_DA_ESCOLA":{"admin":["catalog","knowledge","action:summary","action:charge_preview","action:create_charge"]}}}}}}
```

O JWT HS256 leva `kid` com o identificador da instalação. `tenant` e `sub` devem começar por `<instalação>:`. Claims: `iss` aplicação, `aud=assistant-core`, `sub`, `tenant`, `role`, `scope`, `iat`, `exp`, `jti` UUID v4. Validade máxima de 60 segundos; novo `jti` por chamada. O Core verifica assinatura, instalação, tenant, papel, finalidade, expiração e replay. Escopos não aceitam curingas. A política legada com `secret_env` e `tenants` diretamente sob a aplicação continua válida para JWT sem `kid`.

No Escriture, `ESCRITURA_ASSISTANT_KEY_ID` deve ser igual a `ESCRITURA_ASSISTANT_INSTALLATION` quando usar chaves por instalação. No PIGE360 use `python -m app.assistant_core_admin provision ... --installation-id escola-a` e obtenha os aliases pelo comando `aliases`. Nunca envie o segredo por chat ou argumento de linha de comando.

## Contrato de execução

1. `GET /v1/contracts`, token `scope=catalog`: descobre somente ações concedidas.
2. `POST /v1/authorizations/{app}/{action}`, corpo `{}`, token `scope=action:<id>`: autoriza uma ação específica. Retorna `authorized`, `mode`, `execution=host` e `confirmation`.
3. O host revalida sessão, contexto e ACL após a chamada. Para `mode=write`, a prévia e a confirmação são etapas distintas. A confirmação usa o mesmo identificador e hash, exige consentimento explícito e verifica novamente permissões, expiração e estado dos registros.
4. O host grava a alteração e o recibo idempotente na mesma transação. Efeitos externos são enfileirados pelo mecanismo nativo. **Enfileiramento não significa emissão concluída.**

`POST /v1/actions/...` continua devolvendo 409 para ações de host. O catálogo não substitui a autorização por ação. O Core recebe apenas identidade e escopo; nenhum conteúdo da prévia é enviado. A auditoria de autenticação registra app, tenant, sujeito, escopo e decisão, limitada aos últimos 10.000 eventos; o histórico de negócio fica nos hosts. Não se trata de um arquivo permanente de auditoria fiscal.

Para revogar um sujeito: `python -m core.state /state/core.sqlite revoke APP TENANT SUB`. Revogue também no sistema de origem. A proteção contra replay permanece após reinícios.

## Adicionar uma aplicação

Implemente `ApplicationAdapter.describe()` ou monte um JSON com uma lista de `ApplicationContract` e configure `CORE_CONTRACTS_FILE` com seu caminho no contêiner. O exemplo [estoque](examples/inventory-contract.json) publica uma leitura. A política precisa liberar `catalog` e `action:summary` separadamente. Implemente a leitura no backend da aplicação e valide sua saída contra o esquema publicado.

Contratos são provisionados no servidor, nunca por HTTP ou pelo browser. IDs duplicados, esquemas inválidos, exemplos inválidos, referências externas e ações de escrita sem `confirmation=required` impedem a inicialização. Um adaptador novo não exige alterar o roteamento ou a autenticação do Core. Para adicionar arquivos ao contêiner, use mounts somente para leitura.

## Conhecimento e IA

`core/operational-knowledge.json` contém instruções sobre os fluxos implementados, com ID e revisão. Uma base própria pode ser montada via `CORE_KNOWLEDGE_FILE`. A recuperação local filtra aplicação e tenant. Ausência de evidência gera uma resposta explícita; não inventa orientação tributária. As fontes operacionais incluídas não são enviadas a provedores externos.

O provedor opcional `CORE_KNOWLEDGE_PROVIDER=openai` usa `CORE_OPENAI_MODEL` e `OPENAI_API_KEY` no backend. Somente trechos globais marcados `provider_allowed=true` são enviados à Responses API. A pergunta livre e fontes de tenant ficam locais. `store:false` não é promessa de retenção zero. Falhas e respostas inválidas retornam os trechos locais; não executam ferramentas. O perfil de rede privada não permite chamadas externas.

## Validação e compatibilidade

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q
python scripts/smoke.py
```

Os testes cobrem uma terceira aplicação sem mudança no Core, chaves por instalação, replay e revogação após reinício, escopos, esquemas, confirmação obrigatória e o modo demonstrativo isolado. Os repositórios Escriture e PIGE360 executam testes de seus serviços, transações, interfaces e interoperabilidade. Os binários Docker e Chromium são validados na CI; não é feita implantação em servidores de clientes.

`CORE_MODE=demo` mantém somente o laboratório antigo, com três tokens distintos (`CORE_DEMO_OPERATOR_TOKEN`, `CORE_DEMO_REVIEWER_TOKEN`, `CORE_DEMO_OTHER_TENANT_TOKEN`) e dados fictícios. `/panel` é o painel desse laboratório. A interface operacional usa login e componentes nativos dos hosts. Tokens demo não autorizam operações reais.

O fluxo de empacotamento por canal exige branches protegidas. `develop` prepara artefato de pré-release; `main` exige promoção a partir de `develop`. Ele não publica GHCR nem instala em VPS. Para rollback, desative a integração nos hosts e revogue as chaves. Preserve os volumes e recibos de operações já confirmadas.
