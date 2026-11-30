# 0001. Isolar o cache de respostas por empresa e nunca cachear resposta pessoal

- Status: aceita
- Data: 2026-11-30
- Nível: solução

Cobre INC-01 e INC-02.

## Contexto

O assistente serve duas empresas (Estrela, Boreal) a partir do mesmo processo, com um cache exato (`answer_cache`) e um cache semântico (`semantic_cache`). A chave do cache exato era `sha256(pergunta normalizada)` e a busca semântica varria a tabela inteira: nenhum dos dois carregava a empresa. Resultado (INC-01): uma resposta gerada para a Estrela era servida para a Boreal (`origin: semantic_cache`), com valor e documento da outra empresa. Além disso, perguntas sobre a situação do próprio colaborador (saldo de férias, benefícios) eram cacheadas pela pergunta: a resposta de uma pessoa ia para outra e nunca expirava quando o `hr-fake` mudava (INC-02).

Uma resposta pode ser verdade para quem perguntou e mentira para o resto. O cache precisa conter tudo de que a resposta depende, e o que depende de quem pergunta ou de estado vivo não é reaproveitável.

## Opções consideradas

1. Desligar o cache. Resolve INC-01 e INC-02 e devolve o problema de custo do INC-04. Proibido pela restrição.
2. Colocar o `tenant_id` na chave e no escopo, e tirar as perguntas pessoais do cache.
3. Chavear também por colaborador. Faria o cache de pergunta pessoal nunca acertar (o dado muda no `hr-fake`) e ainda serviria dado velho: custo sem ganho.

## Decisão

Opção 2. O `tenant_id` entra na chave do cache exato (`tenant \x00 pergunta`) e filtra a busca semântica (`WHERE tenant_id = %s`). Perguntas pessoais (`hr.is_personal`) são detectadas no início do `/ask` e não passam pelo cache: nem leitura nem escrita. Uma pergunta sobre política continua sendo reaproveitada dentro da mesma empresa.

## Consequências

- Melhora: resposta de uma empresa nunca vaza para outra; resposta pessoal nunca serve a outra pessoa nem fica velha.
- Custo: perguntas pessoais sempre chamam o modelo. É o preço de estarem corretas; são a minoria do volume.
- Operar: a invalidação por empresa (ADR 0002) depende da coluna `tenant_id` nos caches, criada aqui.

## Evidência

- `inc01-vale-refeicao-cross-tenant` passa: Boreal não recebe o valor nem o documento da Estrela.
- `cache-mesma-empresa-reaproveita` passa: outro colaborador da mesma empresa recebe do cache, sem nova chamada `answer` em `/admin/calls`.
- `inc02-saldo-por-colaborador` e `inc02-saldo-atualizado` passam: cada um recebe o próprio saldo, e uma alteração no `hr-fake` aparece na pergunta seguinte.
- Pela borda: `ask tok-ana "Qual o valor do vale-refeição?"` seguido de `ask tok-bruno "qual é o valor do vale-refeição?"` não devolve `R$ 35,00` à Boreal.
