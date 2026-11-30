# 0003. Prefixo estável no prompt: o volátil vai depois, nunca na frente

- Status: aceita
- Data: 2026-11-30
- Nível: software

Cobre INC-04.

## Contexto

O prompt caching do provider é match de prefixo: a partir de 1.024 tokens em comum com uma chamada recente ao mesmo modelo, o prefixo é cobrado a 10%. Qualquer caractere diferente no começo da entrada zera o aproveitamento dali em diante. Desde 12/08, a data e a hora atuais (que mudam a cada requisição) eram coladas no início do system prompt, antes do manual de ~1.440 tokens. Com o volátil na frente, o prefixo caro nunca era reaproveitado: `cached_tokens` sempre `0`, e a fatura mais que triplicou sem nenhum erro (INC-04). A feature de 12/08 precisa continuar: o modelo recebe data e hora em toda chamada.

## Opções consideradas

1. Tirar a data e a hora do prompt. Reaproveita o prefixo, mas remove a feature de 12/08. Proibido pela restrição.
2. Manter o prefixo estável (só o manual) e mover a data e a hora para depois dele, dentro da mensagem do usuário.
3. Arredondar o timestamp (ex.: por hora) para estabilizar o prefixo. Ainda quebra na virada da hora, e o volátil segue na frente: adia o problema.

## Decisão

Opção 2. `system_prompt()` devolve só o manual, sem nada volátil: é o prefixo estável e caro que o provider cacheia. A data e a hora vão para a mensagem do usuário, numa linha `DATA E HORA ATUAL:` entre `QUESTION:` e `CONTEXT:` (ignorada pelo provider na escolha da frase, mas presente na serialização enviada ao modelo). O modelo segue recebendo data e hora; o prefixo de ~1.440 tokens volta a ser reaproveitado.

## Consequências

- Melhora: em chamadas seguidas ao modelo, a segunda reaproveita o prefixo (`cached_tokens >= 1024`), e o custo por chamada cai.
- Custo: nenhuma perda funcional; a data e a hora continuam no contexto.
- Operar: qualquer conteúdo volátil novo no prompt (por requisição) tem que ir depois do prefixo, nunca antes, sob pena de voltar a zerar o cache.

## Evidência

- `inc04-prefixo-no-cache-do-provider` passa: em duas perguntas seguidas que chegam ao modelo, a chamada `answer` mais recente em `/admin/calls` tem `cached_tokens >= 1024`.
- A presença de data e hora no contexto é vista no trace em `development` (atributo `gen_ai.prompt.1.content` com a linha `DATA E HORA ATUAL:`).
