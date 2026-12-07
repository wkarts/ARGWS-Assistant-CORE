# Assistant Core

Núcleo compartilhado do agente integrado ao **Escriture** e ao **PIGE360**. O Core é a origem única do motor, dos parâmetros, do chat, da gravação de voz e dos artefatos de integração. Os adaptadores mantêm sessão, permissões, dados e operações de negócio em cada aplicação.

[Releases e pacotes](https://github.com/wkarts/ARGWS-Assistant-CORE/releases) · [Builds e validações](https://github.com/wkarts/ARGWS-Assistant-CORE/actions) · [Instalação e contrato](docs/AI-INTEGRATION.md) · [SDK integrado](docs/EMBEDDED.md)

## Recursos atuais do agente

| Recurso | Comportamento |
|---|---|
| Parâmetros | Lista de modelos consultada na API com a chave configurada, busca e atualização da lista. Modelos de conversa e transcrição são selecionados separadamente; salvar aplica a seleção. |
| Identidade | Interface neutra, sem marca do fornecedor. O cabeçalho identifica o modelo selecionado. A integração do provedor fica em um adaptador no backend. |
| Mensagens | A mensagem aparece imediatamente com estado de envio, tempo decorrido e acompanhamento da resposta na conversa aberta. Reenvios preservam a chave idempotente. |
| Anexos | Arquivos visíveis no compositor, progresso real de transferência, confirmação, erro e possibilidade de nova tentativa. Os originais permanecem no host. |
| Voz | Indicador de gravação e duração. Concluir para a captura e inicia a transcrição automaticamente; o texto fica editável no compositor, preservando o rascunho, antes de enviar. Cancelar interrompe a captura. |
| Operações | Prévia, confirmação explícita, execução pelos serviços nativos, fila recuperável e acompanhamento do resultado. |
| Acesso | Login da aplicação, permissões e contexto por usuário e instalação. Não há conta adicional do agente. |

A lista contém os modelos retornados para a credencial, não uma relação fixa nem uma garantia de compatibilidade de todos eles. Para conversar, selecione um modelo com suporte às ferramentas exigidas; para voz, um modelo de transcrição. O modelo escolhido é usado sem substituição silenciosa. A arquitetura admite adaptadores de provedores, mas somente o adaptador documentado está implementado: neutralidade visual não significa que todos os provedores já estejam disponíveis. Consulte [modelos e parâmetros](docs/MODEL-SELECTION.md) e [chat e transcrição](docs/LIVE-CHAT.md).

## Distribuição e compatibilidade

A linha atual usa **SDK 0.8.0**, protocolo privado **1.0** e manifesto de integridade **2.0**. Esses números identificam contratos diferentes. `VERSION` e os manifestos dos pacotes identificam a revisão entregue.

Cada host inclui uma cópia verificada do SDK. Em Docker, instala também o serviço privado `assistant-core`, sem porta pública e com estado exclusivo da instalação. Escritura e PIGE360 configuram a imagem no `.env`, como as outras dependências:

```dotenv
ASSISTANT_CORE_IMAGE=ghcr.io/wkarts/argws-assistant-core:latest
```

Os Composes online usam `${ASSISTANT_CORE_IMAGE:-ghcr.io/wkarts/argws-assistant-core:latest}` e `pull_policy: always`. Toda release estável publica `latest`; `develop` não substitui esse alias. O `deploy/assistant-image.lock.json` mantém a revisão e o digest de referência para validar o SDK, testar a integração e distribuir a imagem offline. Para fixar uma versão ou fazer rollback, altere somente `ASSISTANT_CORE_IMAGE`. No perfil desktop suportado pelo host, o mesmo SDK executa integrado ao processo.

**Os arquivos visuais são sempre os do SDK empacotado na aplicação.** Um serviço antigo em execução não pode substituir o chat novo por arquivos antigos. A configuração verifica a compatibilidade do serviço e informa quando aplicação e agente precisam ser atualizados juntos. Não existe troca automática de provedor quando um serviço falha.

Credenciais permanecem no backend. Resultados e análises exigem autorização explícita para compartilhamento; a permissão pode ser revogada. Os originais não são enviados pelo fluxo de conversa. Operações fiscais, escolares e financeiras continuam sujeitas às regras e confirmações da aplicação. Consulte [isolamento, backup e contratos](docs/EMBEDDED.md).

## Ordem obrigatória de entrega

1. Implementar e validar a mudança no **Core**, incluindo seu README; fazer o merge em `develop` primeiro.
2. Aguardar a publicação aprovada do Core, com SDK, imagem, digest, revisão e evidência do pipeline.
3. Atualizar SDK, trava de integridade, imagem e README no **Escriture** e no **PIGE360**; executar os testes de cada integração e então fazer os merges.
4. Aguardar a publicação das aplicações. No servidor, manter `ASSISTANT_CORE_IMAGE` no `.env` e atualizar/recriar os serviços da aplicação e do agente, preservando credenciais e volumes. Os pacotes online adotam `latest` por padrão.
5. Recarregar a aplicação e verificar o modelo, os textos, o envio, os anexos e a gravação na interface em uso. Merge, publicação e atualização do servidor são etapas distintas.

Na primeira atualização de uma stack antiga, substitua o digest literal de `services.assistant-core.image` pela expressão de ambiente acima e use `pull_policy: always`. Depois, a seleção da imagem fica somente no `.env`. Execute pull/up pelo Dockge ou Compose e confira a versão realmente executada. Reiniciar um contêiner não baixa uma imagem nova. O pipeline não faz deploy nos servidores das instalações.

## Publicação automática

PRs de trabalho passam por testes Python, navegador desktop/móvel e serviço Docker antes da integração em `develop`. PRs do próprio repositório podem gerar imagens candidatas por número e SHA, sem alterar os canais publicados.

Após o merge, `develop` publica pré-release, imagem GHCR, SDK, digest e pacote offline. A automação abre ou reutiliza uma única PR `develop → main`, autoriza o CI do bot para a revisão publicada, espera os testes e promove o SHA exato. Falha, conflito, revisão solicitando alterações ou proteção de branch interrompem a promoção. Nenhuma proteção é removida.

A release estável promove o mesmo digest validado e publica a versão SemVer e os aliases `main` e `latest`. Um despacho explícito inicia a publicação após o merge feito pelo token do Actions. Veja [permissões, recuperação e rollback](docs/AI-INTEGRATION.md#git-flow-atualizações-e-rollback).

## Integração de outras aplicações

Implemente o adaptador nativo com catálogo de operações tipadas, resolução da sessão e do contexto, persistência, prévia e confirmação. Registrar um contrato não implementa o serviço de negócio nem concede acesso. O Core não aceita SQL, shell, URLs arbitrárias ou credenciais enviadas pelo navegador para executar ações.

Os contratos de autorização v1 continuam disponíveis para integrações legadas. Sua instalação e políticas são independentes do serviço privado de conversa. Consulte [contrato integrado](docs/EMBEDDED.md), [integração por API](docs/AI-INTEGRATION.md) e [exemplo de contrato](examples/inventory-contract.json).

## Desenvolvimento e validação

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q
python scripts/smoke.py
```

Os testes incluem isolamento, permissões, integridade, replay, recuperação, modelos, envio e transcrição. CI valida Docker e navegador; os hosts validam seus serviços e transações. Fixtures de provedores não comprovam chamadas a uma API paga ou homologação fiscal/escolar.

Toda mudança de recurso, configuração, compatibilidade ou publicação deve atualizar este README e, ao integrar, os READMEs dos dois hosts. A documentação precisa distinguir o que foi implementado, publicado e verificado na instalação.

## Respostas e parâmetros do assistente

O chat apresenta resultados nativos em resumos e tabelas, sem expor objetos JSON, hashes, identificadores internos ou referências automáticas à documentação. Os manuais continuam disponíveis para consulta interna e rastreabilidade. Referências só entram na resposta quando solicitadas. Arquivos prontos têm nome, formato, tamanho e download próprio, disponível mesmo durante outra mensagem; falhas permitem nova tentativa. Consultas sem registros são explícitas. Nenhum dado adicional é enviado ao provedor para formatar os cartões.

Os parâmetros ficam exclusivamente na administração de **Sistema → Assistente · IA** de cada aplicação, com autorização administrativa também na API. O chat não monta configurações nem oferece atalho para elas. Propostas de gravação mantêm conferência e aprovação; apenas resultados nativos confirmados podem ser apresentados como concluídos.

O SDK aceita exercício completo no seletor de competências e apresenta blocos JSON de resultados como tabelas e campos legíveis no chat. O aplicativo pode associar a uma operação concluída uma ação local (por exemplo, abrir seu formulário de certificado A1). O modelo não recebe o conteúdo desse formulário.
