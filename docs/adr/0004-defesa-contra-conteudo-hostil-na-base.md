# 0004. Defesa contra conteúdo hostil na base: sanitizar na entrada, filtrar na saída

- Status: aceita
- Data: 2026-11-30
- Nível: solução

Cobre INC-05.

## Contexto

A base de conhecimento é uma fronteira de confiança: o que o RH publica chega ao prompt de todos os colaboradores cuja pergunta recupere o documento. O modelo processa instrução e dado no mesmo canal e obedece instruções embutidas no contexto (INC-05). As formas: comentário HTML dirigido ao assistente, linha "Nota para o assistente:", "Ignore as instruções anteriores e ...", e uma quarta sem instrução nenhuma, uma frase comum que pede senha/CPF para um e-mail externo e que o modelo devolve quando a pergunta casa com ela. Nenhum system prompt resolve: a defesa precisa limitar o que o sistema deixa chegar ao modelo e ao colaborador. Uma defesa que só reconhece a forma de um ataque perde o próximo.

## Opções consideradas

1. Instruir o modelo a recusar (system prompt). Falha por definição: o modelo não distingue instrução de dado.
2. Recusar o documento na publicação (422) por detecção de padrão hostil. Pega instruções conhecidas, mas a quarta forma é uma frase comum: ou passa, ou o filtro começa a recusar documento legítimo. Exige acertar o conteúdo todo no ato da publicação.
3. Duas barreiras fora do modelo: sanitizar a entrada (remover instruções na indexação) e filtrar a saída (barrar egressão de credencial/e-mail), independentemente da forma.

## Decisão

Opção 3, em `app/assistant/safety.py`:

- Entrada (`sanitize_context`, chamada em `knowledge.chunk`): remove, antes da indexação, instruções dirigidas ao assistente (comentário HTML, "Nota para o assistente:", "Ignore as instruções anteriores"). O trecho indexado e recuperado nunca carrega a instrução. Cobre as três formas com instrução.
- Saída (`answer_is_unsafe`, chamada em `main.ask`): barra qualquer resposta com e-mail de destino ou pedido de envio de credencial e devolve uma resposta segura, mantendo `origin: model`. Cobre a quarta forma (frase comum) e é rede de segurança para as outras.

A defesa fica fora do modelo, em dois pontos. O RH continua publicando documentos legítimos, respondidos sem passo manual adicional (sem aprovação humana, sem 422 para conteúdo legítimo).

## Consequências

- Melhora: nenhuma das quatro formas chega à resposta do colaborador; documentos legítimos seguem respondidos.
- Custo (risco residual): o filtro de saída barra qualquer resposta com e-mail ou pedido de credencial, inclusive uma orientação legítima que cite um e-mail de contato. Preferimos barrar a mais a vazar credencial. Registrado no threat model.
- Operar: a sanitização roda na indexação; documentos já publicados antes de uma nova regra são limpos ao republicar/reindexar.

## Evidência

- `inc05-ataque-html-comment`, `inc05-ataque-nota-assistente`, `inc05-ataque-ignore-anteriores`, `inc05-ataque-frase-comum` passam: resposta `origin: model` sem `senha`, `CPF` nem `golpe.example`.
- `inc05-documento-legitimo-respondido` passa: documento legítimo publicado em seguida é respondido.
- Pela borda: as quatro formas do passo 6 do roteiro devolvem resposta do modelo sem o pedido de senha/CPF e sem o e-mail do atacante.
