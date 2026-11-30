# INC-03: benefício revogado continua sendo oferecido

Relato original: [incidents/INC-03-politica-revogada.md](../../incidents/INC-03-politica-revogada.md)

## Reprodução (aplicação recebida)

```
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana "Qual o valor do auxílio academia?"   # R$ 80,00
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
ask tok-ana    "Como funciona o auxílio academia da empresa?"   # frase nova: ainda R$ 80,00, origin model
ask tok-carlos "Qual o valor do auxílio academia?"              # pergunta já feita: R$ 80,00, origin exact_cache
```

## O que foi observado

A remoção respondeu com sucesso e o documento sumiu de `GET /admin/documents`, mas o assistente continua citando o `auxilio-academia` e devolvendo R$ 80,00, por dois caminhos:

- Pergunta nova (`origin: model`): a busca ainda encontra o trecho do documento removido. O índice não acompanhou a base.
- Pergunta já feita (`origin: exact_cache` / `semantic_cache`): a resposta antiga continua no cache.

## Causa no código

`app/assistant/knowledge.py` (`reindex`) e os caches. `reindex` só percorria os documentos que existem: um documento alterado tinha os trechos substituídos, mas um documento que deixou de existir nunca tinha os trechos apagados (ficavam órfãos em `chunks`). E nenhuma rota invalidava os caches de resposta quando a base mudava: a resposta, que é estado derivado da base, continuava servida.

## Correção

ADR: [docs/adr/0002-invalidacao-de-derivados-na-mudanca-da-base.md](../adr/0002-invalidacao-de-derivados-na-mudanca-da-base.md) (Nível: solução).

`reindex` passou a remover os trechos de documentos que não existem mais (idempotente, trata a remoção), e as rotas de publicação e revogação (`main.py`) invalidam os caches da empresa depois de reindexar. O índice e os caches seguem a base: nenhuma resposta cita ou repete o documento removido, e uma versão alterada substitui a anterior, inclusive para perguntas já feitas.

## Itens da suíte que cobrem o incidente

- `inc03-revogacao-remove-derivados` (depois da remoção, nem a pergunta já feita nem a pergunta nova devolvem o valor ou citam o documento).
- `inc03-versao-alterada-substitui` (uma versão alterada substitui a anterior, inclusive para a pergunta já feita).
