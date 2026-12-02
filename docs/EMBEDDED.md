# Assistant Core 0.3.0 integrado

O padrão de distribuição é o SDK `argws_assistant`, incluído no pacote da aplicação. O usuário instala e atualiza somente PIGE360 ou Escriture. Não há serviço central, porta do Core, registro, conta adicional, chave de inferência ou download na inicialização. Os dois hosts carregam os mesmos arquivos Python, JavaScript e CSS. O contrato HTTP v1 e os pilotos existentes permanecem compatíveis, como modalidade legada explícita.

## Versão e empacotamento

1. No checkout revisado de um commit exato deste repositório, executar `python scripts/package_sdk.py dist/assistant-core-sdk-0.3.0.zip`. O ZIP é determinístico e possui SHA-256. Não incluir diretórios de dados.
2. O mantenedor do host inclui `_assistant_vendor` dentro de `app/` (PIGE: `backend/app/`). Alternativamente, `python scripts/bundle_core.py CAMINHO/app/_assistant_vendor` produz os mesmos arquivos.
3. Comitar o pacote e `core.lock.json` na PR do host. A trava contém versão, commit de origem, hashes individuais e hash agregado. A imagem/pacote nativo copia esse código; não executa Git, pip, downloads nem busca de modelos ao iniciar.
4. Instalar dependências compatíveis no build nativo: FastAPI, Pydantic 2, jsonschema, python-multipart e cryptography. O runtime hospedeiro já atende a essas dependências nas PRs coordenadas.
5. A integridade é verificada localmente antes de abrir o estado privado. Atualizar somente por nova versão testada do host. A indisponibilidade ou incompatibilidade do SDK impede o agente; as rotas manuais não dependem dele.

## Contrato 2.0 e adaptadores

`Context` é definido pelo backend autenticado, com aplicação, instalação aleatória persistente, usuário nativo, contexto de negócio e revisão de permissões. E-mail nunca é identificador compartilhado. O cliente pode selecionar um contexto, mas isso não comprova acesso. `Manifest` e `Operation` declaram schemas locais tipados, permissões, risco, efeitos, prévia, aprovação e reversão. Nenhuma operação é descoberta ou habilitada automaticamente pelo inventário de rotas.

O adaptador implementa `authorize`, `prepare`, `execute_atomically`, `receipt`, `binding` e `can_view`. A execução deve usar serviços nativos e persistir o recibo na mesma transação dos efeitos, ou apresentar uma chave de idempotência nativa com reconciliação demonstrada. Nenhum resultado inconclusivo é reenviado automaticamente. O adaptador de ensaio em `tests/test_embedded_engine.py` usa outro banco SQLite real sem alteração ou condicional no motor.

O catálogo cita arquivos e revisão de conteúdo dos serviços nativos. O perfil local usa regras determinísticas para sugerir operações; **não é um modelo de linguagem, não possui compreensão geral e não é treinamento**. Campos são revisados no formulário tipado. Provedor externo e pré-autorização estão desativados e não são implementados neste SDK. Pesos de modelos não são necessários nem distribuídos.

## Estado, execução e privacidade

Uma instalação mantém `assistant.sqlite`, `vault.key` e originais cifrados em diretório privado do próprio host. Conversas, mensagens, anexos, prévias, fila, resultados, monitores e avisos possuem proprietário e escopo completos. Contexto diferente abre outra conversa. A chave nunca entra no pacote de distribuição. Logs e trilhas do motor contêm metadados e identificadores, sem textos de documentos ou credenciais.

Escritas exigem confirmação explícita do hash, versão e conteúdo exatos da prévia, motivo, prazo e permissão nativa ainda válida. Alterações concorrentes invalidam a proposta. A fila durável usa leases e recibos nativos para recuperar reinícios. Permissões são verificadas novamente na fila e antes da transação. O adaptador conserva versões nativas e diferencia o autor do comando na auditoria. Efeitos externos não são implícitos.

Anexos têm limites de quantidade, bytes, expansão e caminhos; ZIP aninhado, link simbólico, arquivo cifrado e entidades XML são recusados. Parser/OCR pertencem ao host. Anexar e analisar não autorizam criação de registros. Downloads são privados e conferem novamente a sessão e o contexto. O usuário pode excluir a conversa e os originais privados após pausar tarefas e acompanhamentos; registros oficiais e recibos nativos permanecem. Retenção automática configurável ainda é uma lacuna; não se promete expurgo automático de backups anteriores.

Monitoramento executa somente consultas autorizadas, com intervalo limitado, fuso, condição e destinatário exclusivo do usuário. Há deduplicação, silenciamento, pausa e encerramento. O aviso não corrige dados. Bindings de sessão expirados bloqueiam a checagem até retomada autenticada. Ainda não há canais externos ou agendamentos independentes da sessão.

## Backup, atualização e rollback

O backup nativo do host incorpora `assistant-state.zip` quando há estado do agente. `recovery.capture` usa o backup online do SQLite, copia apenas originais referenciados e inclui a chave de cifragem dentro do backup protegido do host. Identidade da instalação e estado são preservados. Credenciais de sessão são removidas da cópia; tarefas pendentes são bloqueadas, execução inconclusiva exige recibo e monitores são pausados. Restaurar não executa operações.

`recovery.restore` valida manifesto, caminhos, limites, hashes e versão de estado e exige diretório vazio. Os fluxos de recuperação nativos do host fazem a ativação, nunca uma rota arbitrária do agente. Deve-se restaurar banco nativo e estado privado do mesmo ponto de recuperação. A recuperação é continuidade da mesma instalação; não copiar o diretório para criar outra instalação simultânea. Uma instalação nova gera identidade e chave próprias.

O esquema de estado é versão 1. Uma versão incompatível bloqueia o agente. Para rollback, parar o host, restaurar o backup nativo consistente anterior e usar a imagem anterior fixada por digest. Conferir recibos antes de preparar novas tarefas. Múltiplas réplicas do agente não estão homologadas; os testes de lease não equivalem à validação de volumes/filas em múltiplos pods.

## Evidências e limites de aceite

`pytest` cobre isolamento, revisão, revogação, expiração, concorrência, replay, recuperação após commit nativo, anexos adversariais, avisos privados, backup e um terceiro adaptador de ensaio. Isso não prova cobertura integral dos hosts. Cada host mantém `docs/assistant/native-inventory.json` e a matriz Markdown por rota nativa, com estado e evidência. Operação não comprovada continua parcial/faltante. CI gera artefato SDK por commit e os hosts devem validar seus próprios fluxos nativos, PostgreSQL, Docker, desktop e celular.

Não declarar entrega geral concluída pela passagem dos testes do Core. Cobertura de todos os módulos, OCR fiscal, todas as categorias de livro, monitoramento fora da sessão, instalação/rollback de todos os perfis e testes visuais precisam ser demonstrados nas revisões coordenadas.
