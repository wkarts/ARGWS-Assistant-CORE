# ARGWS Assistant CORE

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
