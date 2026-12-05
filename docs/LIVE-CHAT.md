# Conversa progressiva e contexto compartilhado — SDK 0.6.0

O painel do Core é compartilhado pelos hospedeiros. Pode ser movido pelo cabeçalho, redimensionado pelo canto inferior e expandido/restaurado. Alt + setas move ou redimensiona pelo controle correspondente; Esc fecha. A geometria é a única preferência armazenada no navegador, separada por usuário e instalação. Mensagens, anexos e credenciais não ficam no localStorage.

## Transporte e recuperação

`POST /turns` recebe a mesma entrada de `/messages` e devolve 202 com identificador e revisão. A mensagem aparece imediatamente. O worker do hospedeiro faz a inferência fora da requisição do navegador. `GET /turns/{id}?after={revision}&wait=15` acompanha revisões; toda entrega revalida usuário, contexto, permissões nativas e consentimento. `POST /turns/{id}/cancel` interrompe próximos passos e preserva propostas já criadas.

O Core OCI transmite deltas de texto pela rota interna autenticada `/internal/ai/stream`; o SDK persiste as revisões privadas para a interface. A rede externa usa Responses com `stream: true`. Raciocínio e argumentos parciais não são exibidos. Ferramentas somente são consideradas após resposta completa e validação de schema. A rota síncrona `/messages` e o protocolo 1.0 permanecem compatíveis.

Fechar, reabrir ou perder conexão apenas retoma a leitura. Não repete o POST nem a inferência. A chave do envio garante deduplicação persistente. Só há uma resposta ativa por conversa; duas conversas podem avançar em paralelo, em workers separados da fila de operações. Um processo morto durante inferência deixa uma resposta interrompida após expiração da concessão de 180 segundos; ela não é repetida automaticamente. Pedidos ainda em fila podem iniciar após reinício. O usuário confere resultados existentes antes de um novo pedido. Não se declara suporte a múltiplas réplicas sem validação do armazenamento compartilhado.

O campo de mensagem permanece editável durante a resposta. Não é preciso fechar a janela entre mensagens. Acompanhar respostas não aprova propostas nem cancela gravações nativas já iniciadas; cada uma segue seus controles próprios.

## Seleção de destino no núcleo

`argws_assistant.scope.ScopePolicy` aplica a precedência destino explicitamente pedido → destino derivado de registro nativo → contexto de navegação → opção livre. Divergência entre destino explícito e registro é erro, nunca substituição silenciosa. `select_months` normaliza competência única, intervalo limitado e ano livre, sem usar o relógio como fallback. Essas regras não conhecem produtos.

O adaptador resolve nomes/códigos em registros reais e revalida ACL e regras de negócio no destino antes da prévia, aprovação e execução. O destino não muda a identidade nem o contexto privado da conversa. Credenciais e links continuam sob controle do hospedeiro. Esta versão não declara cobertura de operações ainda não integradas nos catálogos nativos.

## Evidências reproduzíveis

- `tests/test_live_chat.py`: três envios HTTP consecutivos, leitura parcial durante inferência, reabertura, deduplicação, cancelamento, reinício, autorização/consentimento/configuração revogados, isolamento de usuário e unidade; política de destino no Escriture, PIGE360 e terceiro adaptador.
- `tests/test_ai_gateway.py`: protocolo progressivo entre processos com HMAC, separação de instalação e rejeição de replay.
- `scripts/live-chat-browser.mjs`: desktop/celular, edição durante resposta, três envios, reconexão, reabertura sem reenvio, cancelamento, texto sem execução de HTML, movimento/redimensionamento/expansão e limites da janela.
- `scripts/operator-browser.mjs`: compatibilidade do transporte síncrono, anexos, privacidade e avatar.

Os provedores nesses testes são fixtures de protocolo, sem chave real ou cobrança. A execução nativa continua coberta pelos testes de cada hospedeiro. As capturas da interface são evidências de UI, não comprovação de escrituração ou matrícula.
