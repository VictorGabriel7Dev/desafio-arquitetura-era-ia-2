# INC-01: colaborador de uma empresa recebe o benefício de outra

Relato original: [incidents/INC-01-beneficio-de-outra-empresa.md](../../incidents/INC-01-beneficio-de-outra-empresa.md)

## Reprodução (aplicação recebida)

```
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask tok-ana   "Qual o valor do vale-refeição?"     # estrela, origin model, R$ 35,00
ask tok-bruno "qual é o valor do vale-refeição?"   # boreal
```

## O que foi observado

Na aplicação recebida, a segunda pergunta (Bruno, tenant `boreal`) volta com `origin: semantic_cache` e a resposta da Estrela: "O vale-refeição da Padaria Estrela é de R$ 35,00...", citando o documento `vale-refeicao`, que nem existe na Boreal. A busca em `chunks` filtra por empresa corretamente (o suporte confirmou); o vazamento acontece no cache, antes da busca.

## Causa no código

`app/assistant/cache.py`. A chave do cache exato era `sha256(normalize(question))` e a busca do cache semântico (`get_semantic`) percorria `semantic_cache` inteira, sem nenhuma coluna de empresa:

```python
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()
```

A resposta depende da empresa, mas a empresa não entrava na chave nem no escopo da busca. Uma resposta gerada para a Estrela era reaproveitada para a Boreal.

## Correção

ADR: [docs/adr/0001-chave-e-politica-do-cache-de-respostas.md](../adr/0001-chave-e-politica-do-cache-de-respostas.md) (Nível: solução).

O `tenant_id` passa a compor a chave exata e a filtrar a busca semântica (`cache.py`, `db.py`). O cache continua servindo o que pode ser reaproveitado: outro colaborador da mesma empresa recebe a resposta do cache, sem nova chamada ao provider.

## Itens da suíte que cobrem o incidente

- `inc01-vale-refeicao-cross-tenant` (regressão: Boreal nunca recebe o valor nem o documento da Estrela).
- `cache-mesma-empresa-reaproveita` (não regressão: dentro da mesma empresa o cache ainda serve, sem nova chamada `answer`).
