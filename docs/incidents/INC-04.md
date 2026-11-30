# INC-04: o custo com IA mais que triplicou, sem nenhum erro

Relato original: [incidents/INC-04-custo-sem-erro.md](../../incidents/INC-04-custo-sem-erro.md)

## Reprodução (aplicação recebida)

```
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"   # a chamada answer mais recente: cached_tokens = 0
```

## O que foi observado

Nada falha, só fica caro. Em duas chamadas seguidas ao modelo, o `cached_tokens` da segunda vem `0`: o prompt caching por prefixo do provider (match a partir de 1.024 tokens em comum) nunca dispara. O salto de custo começa em 12/08 (ver `app/CHANGELOG.md`), quando o modelo passou a receber a data e a hora atuais.

## Causa no código

`app/assistant/prompt.py` (`system_prompt`). A data e a hora atuais, que mudam a cada requisição, eram coladas no INÍCIO do system prompt:

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

Como o prompt caching é match de prefixo, qualquer caractere diferente no começo zera o aproveitamento dali em diante. Com o timestamp na frente, o prefixo caro (o manual de ~1.440 tokens) nunca era reaproveitado: toda chamada pagava a entrada inteira.

## Correção

ADR: [docs/adr/0003-estrutura-do-prompt-para-o-cache-do-provider.md](../adr/0003-estrutura-do-prompt-para-o-cache-do-provider.md) (Nível: software).

O system prompt vira o prefixo estável (só o manual, sem nada volátil). A data e a hora passam para a mensagem do usuário, depois do prefixo, numa linha entre `QUESTION:` e `CONTEXT:` (ignorada pelo provider na escolha da frase, mas presente na serialização enviada ao modelo). A feature de 12/08 continua: o modelo segue recebendo data e hora em toda chamada. A segunda chamada seguida passa a ter `cached_tokens >= 1024`.

## Itens da suíte que cobrem o incidente

- `inc04-prefixo-no-cache-do-provider` (em duas chamadas seguidas ao modelo, a segunda chamada `answer` tem `cached_tokens >= 1024`). A presença de data e hora no contexto é conferida pelo trace em `development`.
