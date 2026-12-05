# Parâmetros do agente — 0.7.0

O administrador informa a chave da API, consulta a lista, seleciona o modelo do
agente e salva. O identificador escolhido é persistido na configuração cifrada e
usado exatamente nas próximas respostas, inclusive após reinício. Alterar a
configuração invalida o consentimento anterior e respostas ainda em andamento.
Não há substituição automática de modelo ou provedor.

A lista consulta o catálogo real da credencial, sem uma relação estática de
modelos. É possível consultar uma chave em edição sem salvá-la. A busca filtra a
lista localmente. Um modelo previamente salvo que não foi retornado permanece
selecionado e identificado; uma falha de consulta não altera a configuração.
A API de catálogo não informa compatibilidade com ferramentas ou transcrição:
essa escolha continua explícita, e uma operação incompatível informa erro.
Consultar a lista não executa inferência nem ativa a IA.

O contrato administrativo é `POST /models`, com `revision` e `api_key` opcional
no corpo. A resposta contém somente `items: [{id}]` e `revision`, com
`Cache-Control: no-store`. A credencial salva nunca retorna ao navegador. No modo
OCI o transporte HMAC usa `/internal/ai/models`; permanecem o vínculo com a
instalação, prevenção de replay e autorização administrativa nativa do host.

`providers.Provider` isola catálogo, resposta, eventos e transcrição. O adaptador
atual conserva o protocolo existente; novos adaptadores entram no registro local
`installed_providers()`. Não há URLs arbitrárias nem instalação dinâmica. Um
adaptador de ensaio independente verifica o contrato em testes; somente a
integração atual é distribuída. O orquestrador usa respostas de ferramenta neutras
e repassa itens opacos de continuação somente na mesma revisão da configuração.

Interface, consentimento, transcrição e mensagens de falha usam termos neutros.
Os identificadores oficiais dos modelos são preservados na lista. O chat
progressivo, a janela móvel/redimensionável, os anexos e as aprovações nativas
continuam usando os mesmos controles e regras de contexto.

Validação: testes de catálogo, sigilo, ACL, revisão concorrente, escolha exata,
reinício, streaming, segundo adaptador de ensaio e navegador desktop/celular.
As provas usam transporte controlado; não consomem uma API real.

## Envio e gravação em tempo real

A mensagem aparece imediatamente com estado de envio e é reconciliada pelo
`client_key` quando chega ao histórico. Um snapshot atrasado não remove a mensagem
pendente; confirmar o envio e falhar ao atualizar o histórico não restaura o texto
para um novo envio. O acompanhamento ignora revisões antigas, preserva rascunhos
e retoma após interrupção de rede. As consultas privadas não usam cache.

Anexos mostram nomes, tempo decorrido e bytes/percentual reais do transporte. O
host fornece a sessão, CSRF e contexto à transferência na mesma origem. Depois do
envio, a tela distingue validação dos arquivos e confirmação dos anexos.

O microfone mostra permissão, gravação, duração, finalização, transcrição e texto
pronto. **Concluir gravação** transcreve automaticamente e insere o resultado no
campo de mensagem, preservando o texto digitado. O envio continua sendo uma ação
do usuário. Descartar durante a gravação não envia áudio; descartar durante a
transcrição cancela o acompanhamento e impede inserir um resultado tardio.
