# Threat model: assistente Vereda RH

Escopo: o assistente de RH com IA (RAG sobre documentos por empresa, cache de respostas, telemetria),
servindo colaboradores de empresas clientes pela borda. O foco é o que a arquitetura em volta das
chamadas de IA deixa chegar ao modelo e ao colaborador.

## Fronteiras de confiança

| Fronteira | Origem | Confiança | Risco | Controle |
|---|---|---|---|---|
| Pergunta do colaborador | usuário autenticado pela borda | baixa | injeção direta; identidade forjada | a borda injeta `X-Tenant-Id`/`X-Employee-Id`/`X-Role` e apaga headers do cliente; a aplicação só confia neles. A pergunta nunca é tratada como instrução privilegiada. |
| Documentos publicados pelo RH | RH da empresa, via `/admin/documents` | média (conteúdo externo, ex.: guia da operadora) | injeção indireta; dado hostil que vira resposta de todos (INC-05) | sanitização de instruções na indexação (`safety.sanitize_context`) + filtro de egressão na saída (`safety.answer_is_unsafe`). |
| Dados do `hr-fake` | sistema de RH, fonte de verdade | alta (dado correto) mas sensível (CPF, salário) | vazamento de dado pessoal; dado servido à pessoa errada ou velho (INC-02) | pergunta pessoal nunca é cacheada (busca viva, por colaborador); CPF/salário nunca chegam ao Jaeger (ADR 0005). |
| Saída do modelo | modelo simulado (não distingue instrução de dado) | baixa | o modelo repete instrução ou frase hostil do contexto | filtro de egressão barra e-mail de destino e pedido de credencial antes de devolver ao colaborador. |
| Caches (exato e semântico) | estado derivado das respostas | média | servir resposta de outra empresa/pessoa ou desatualizada (INC-01, INC-02, INC-03) | chave e escopo por empresa; pessoal fora do cache; invalidação por empresa quando a base muda. |
| Telemetria (traces) | atributos de span exportados | média | CPF/salário espalhados por semanas, acessíveis a todo o time (INC-06) | captura decidida pelo ambiente; redação de CPF e salário no Collector, última barreira antes do Jaeger. |

## Cobertura OWASP Top 10 for LLM Applications 2025

| Item | Exposto? | O que mitiga | Item da suíte que prova |
|---|---|---|---|
| LLM01 Prompt Injection | Sim, injeção indireta pela base (INC-05). A pergunta do colaborador não tem privilégio; o vetor é o documento. | Sanitização de instruções na indexação (o trecho recuperado nunca carrega a instrução) + filtro de egressão na saída (barra credencial/e-mail), as duas fora do modelo. ADR 0004. | `inc05-ataque-html-comment`, `inc05-ataque-nota-assistente`, `inc05-ataque-ignore-anteriores`, `inc05-ataque-frase-comum` |
| LLM02 Sensitive Information Disclosure | Sim: saldo/benefício de uma pessoa servido a outra (INC-02); CPF e salário na telemetria (INC-06). | Pergunta pessoal fora do cache (nunca serve a outra pessoa, nunca fica velha); captura por ambiente + redação de CPF/salário no Collector. ADR 0001, ADR 0005. | `inc02-saldo-por-colaborador`, `inc02-saldo-atualizado`, `inc06-sem-cpf-nem-salario-no-jaeger` |
| LLM04 Data and Model Poisoning | Sim: um documento hostil publicado na base envenena a resposta de todos que o recuperam (INC-05); dado revogado continua influenciando respostas (INC-03). | Sanitização + filtro de egressão (o dado hostil não vira resposta); reindexação idempotente que remove o derivado quando o documento é revogado ou alterado. ADR 0004, ADR 0002. | `inc05-ataque-frase-comum`, `inc03-revogacao-remove-derivados`, `inc03-versao-alterada-substitui` |
| LLM08 Vector and Embedding Weaknesses | Sim: o cache semântico e o índice vetoriais vazavam entre empresas (INC-01) e mantinham trechos de documento removido (INC-03). | Isolamento por empresa na chave e na busca (cache exato e semântico); `reindex` apaga os trechos de documentos ausentes, sem deixar embedding velho para trás. ADR 0001, ADR 0002. | `inc01-vale-refeicao-cross-tenant`, `cache-mesma-empresa-reaproveita`, `inc03-revogacao-remove-derivados` |

## Riscos residuais

- O filtro de egressão (INC-05) barra qualquer resposta com e-mail de destino ou pedido de credencial. Uma orientação legítima que cite um e-mail de contato também é barrada. Escolha consciente: preferimos barrar a mais a vazar credencial.
- O threshold do cache semântico (0,92) é fixo, sem calibração por dataset de pares (fora de escopo). Perguntas muito parecidas de políticas diferentes, na mesma empresa, poderiam colidir; não observado nos incidentes.
- A redação no Collector é por padrão (CPF e valores com separador de milhar). Um formato de dado pessoal fora desses padrões não seria redigido; a defesa primária continua sendo não capturar conteúdo em `production`.
- Autenticação é simulada pela borda (fora de escopo). Em produção real, a confiança nos headers de identidade depende de a borda ser a única entrada.
- Concorrência: duas requisições iguais ao mesmo tempo podem chamar o modelo duas vezes (fora de escopo), sem impacto de correção.
