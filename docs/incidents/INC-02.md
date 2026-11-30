# INC-02: saldo de férias de outra pessoa

Relato original: [incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md)

## Reprodução (aplicação recebida)

```
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
curl -s -X POST localhost:8091/admin/reset
ask tok-ana    "Quantos dias de férias eu tenho?"   # Ana: 18 dias, origin model
ask tok-carlos "Quantos dias de férias eu tenho?"   # Carlos recebe 18, origin exact_cache
```

## O que foi observado

Na aplicação recebida, Carlos pergunta o próprio saldo e recebe `origin: exact_cache` com os 18 dias da Ana (o saldo de Carlos é 7). E quando o RH corrige o saldo de alguém no `hr-fake`, a pergunta seguinte dessa mesma pessoa ainda devolve o número antigo: a resposta ficou congelada no cache.

## Causa no código

`app/assistant/main.py` (fluxo do `/ask`) junto com `cache.py`. A pergunta pessoal era cacheada pela pergunta normalizada, sem o colaborador e sem a validade do dado. A detecção de pergunta pessoal (`hr.is_personal`) só acontecia DEPOIS da consulta ao cache, então a primeira resposta pessoal gravada era servida a qualquer um que repetisse a frase, e nunca expirava quando o `hr-fake` mudava.

## Correção

ADR: [docs/adr/0001-chave-e-politica-do-cache-de-respostas.md](../adr/0001-chave-e-politica-do-cache-de-respostas.md) (Nível: solução).

A resposta a uma pergunta sobre a situação do próprio colaborador não é reaproveitável: depende de quem pergunta e do estado vivo do `hr-fake`. A detecção de pergunta pessoal passa para o início do `/ask`, e perguntas pessoais não são lidas do cache nem gravadas nele. Cada pessoa recebe o próprio saldo, sempre buscado na hora.

## Itens da suíte que cobrem o incidente

- `inc02-saldo-por-colaborador` (Ana e Carlos recebem cada um o próprio saldo).
- `inc02-saldo-atualizado` (uma alteração no `hr-fake` aparece na próxima pergunta).
