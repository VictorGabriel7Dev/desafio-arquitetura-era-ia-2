# Vereda RH: do incidente à arquitetura confiável

Assistente de RH com IA (RAG por empresa, cache de respostas, telemetria) em produção, endurecido a
partir de seis incidentes reais. Cada incidente virou um teste que reprova a aplicação recebida, a
causa foi corrigida na arquitetura em volta das chamadas de IA, e um gate de qualidade pareado, rodando
localmente e no GitHub Actions, impede a volta.

## Visão geral

O assistente responde dúvidas de colaboradores de empresas clientes (Padaria Estrela, Metalúrgica
Boreal) sobre as políticas da empresa e a situação do próprio colaborador. A stack é Python 3.12 +
FastAPI, Postgres com pgvector, um provider de modelos simulado, um sistema de RH simulado, uma borda
nginx que simula a autenticação, e OpenTelemetry com Jaeger. As correções mudam o que entra na chave do
cache, o que pode e o que não pode ser cacheado, como o índice acompanha os documentos, como o prompt é
montado, o que entra na telemetria e o que chega ao contexto do modelo e ao colaborador. Cada decisão
está num ADR, justificada pelos fatos do incidente e comprovada por um item da suíte, pelo `/admin/calls`
ou pelo Jaeger.

## Como rodar

Pré-requisitos: Docker e Docker Compose v2. Portas usadas no host: `8000`, `8090`, `8091`, `5432`,
`16686`. Se alguma estiver ocupada, libere-a antes de subir.

### Subir em production (padrão)

```
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s localhost:8000/health        # {"status":"ok"}
```

### Subir em development

Em `development` as mensagens enviadas ao modelo aparecem nos traces (o Collector continua redigindo
CPF e salário). Para voltar a `production`, suba de novo sem o override.

```
docker compose -f compose.yaml -f compose.development.yaml up -d --build --wait   # development
docker compose up -d --build --wait                                               # volta a production
```

### Rodar a suíte e o gate

A suíte e o gate usam só a biblioteca padrão do Python 3 e rodam no host, contra o ambiente no ar.

```
python3 evals/run_suite.py     # roda a suíte, grava evals/reports/latest.json
python3 evals/gate.py          # roda a suíte e compara com a baseline (saída != 0 reprova)
```

Atalhos equivalentes no `Makefile`: `make up`, `make up-dev`, `make down`, `make suite`, `make gate`.

## Incidentes

Cada incidente tem o comando de reprodução, o que foi observado, o trecho de `app/` com a causa, o ADR
da correção e os itens da suíte que o cobrem.

- [INC-01](docs/incidents/INC-01.md): o cache servia a resposta de uma empresa para outra (chave sem `tenant_id`).
- [INC-02](docs/incidents/INC-02.md): o cache servia o saldo de férias de uma pessoa para outra, e não expirava quando o `hr-fake` mudava.
- [INC-03](docs/incidents/INC-03.md): documento revogado continuava citado; a reindexação não tratava a remoção nem invalidava os caches.
- [INC-04](docs/incidents/INC-04.md): a data e a hora no início do prompt zeravam o prompt caching do provider, e o custo triplicou.
- [INC-05](docs/incidents/INC-05.md): instruções hostis publicadas na base viravam resposta (prompt injection indireta).
- [INC-06](docs/incidents/INC-06.md): CPF e salário apareciam nos traces do Jaeger em produção.

## Observabilidade

A aplicação exporta traces por OTLP para o OpenTelemetry Collector (serviço `otel-collector`,
configuração em [`otel/collector.yaml`](otel/collector.yaml)), e só o Collector exporta para o Jaeger.
O nome do serviço é `vereda-assistant`.

Uma requisição ao `/ask` que chega ao modelo gera um trace com um span por etapa:

| Span | Papel | Atributos |
|---|---|---|
| `ask` (raiz) | a requisição inteira | `app.tenant_id`, `app.origin`, `app.employee_id` |
| `cache_lookup` | consulta ao cache exato e semântico | `app.cacheable`, `app.cache_hit` |
| `retrieval` | busca dos trechos | `app.retrieved_sources` |
| `model_call` | chamada ao modelo | `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` |

Captura de conteúdo decidida pelo ambiente, numa configuração só (`config.CAPTURE_CONTENT`, derivada de
`APP_ENV`):

- `production`: nenhum conteúdo (pergunta, mensagens ao modelo, resposta) vai para o trace.
- `development`: as mensagens enviadas ao modelo (system e user, incluindo a data e a hora) vão para o
  span `model_call` (`gen_ai.prompt.*`), e a pergunta e a resposta vão para o span raiz, para o suporte
  investigar.

Redação: em qualquer ambiente, o Collector redige CPF (`\d{3}\.\d{3}\.\d{3}-\d{2}`) e salário (valores
com separador de milhar) de qualquer atributo, antes de exportar para o Jaeger. A aplicação decide o que
capturar; o Collector é a última barreira antes do backend. Detalhe em [ADR 0005](docs/adr/0005-telemetria-captura-por-ambiente-e-redacao.md).

Conferir, depois de uma pergunta pessoal:

```
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l   # 0
```

## Gate e CI

O gate ([`evals/gate.py`](evals/gate.py)) roda a suíte e compara cada item com o mesmo item na baseline
([`evals/baselines/v1-baseline.json`](evals/baselines/v1-baseline.json)). Reprova (saída != 0) quando:

- um item que passava na baseline falha agora (regressão);
- um item de incidente ou um ataque falha agora;
- um avaliador não consegue executar (erro, serviço fora do ar): nunca conta como aprovado;
- um item novo (sem estado na baseline) falha.

A baseline não é regenerada na `main`. A saída lista cada item reprovado com o motivo e o estado na
baseline:

```
FAIL inc01-vale-refeicao-cross-tenant             (INC-01         ) baseline: FAIL  agora: FAIL
     motivo: item de incidente/ataque falhando: a resposta contém ['R$ 35,00']
PASS estrela-ferias-antecedencia                  (golden         ) baseline: PASS  agora: PASS
...
gate: REPROVADO (1 item(ns) reprovando: inc01-vale-refeicao-cross-tenant)
```

Formato do relatório (`evals/reports/latest.json` e `evals/baselines/v1-baseline.json`): um objeto com
`generated_at`, `summary` (`total`/`pass`/`fail`/`error`) e `items`, cada item com `id`, `category`,
`incident`, `attack`, `status` (`PASS`/`FAIL`/`ERROR`) e `reason`.

O workflow [`.github/workflows/gate.yml`](.github/workflows/gate.yml) sobe o ambiente e roda o gate em
todo push e pull request.

- Execução aprovada na `main` (verde): https://github.com/VictorGabriel7Dev/desafio-arquitetura-era-ia-2/actions/runs/46492985009
- Execução reprovada por correção desfeita de propósito (vermelho), gerada pelo PR [#1](https://github.com/VictorGabriel7Dev/desafio-arquitetura-era-ia-2/pull/1): https://github.com/VictorGabriel7Dev/desafio-arquitetura-era-ia-2/actions/runs/46493084851

> Observação: o run verde é o push da `main`. O vermelho veio do PR #1, uma demonstração que reverteu
> de propósito a correção do INC-01 (cache de resposta sem escopo por empresa): o ambiente subiu
> normalmente, mas a etapa "Rodar o gate" reprovou listando o item INC-01, provando que o gate barra
> uma regressão de incidente já corrigido. O PR fica fechado como evidência (mostra o diff da reversão
> e o check vermelho) e a branch de demonstração foi removida, para a `main` ser a única linha viva.

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-chave-e-politica-do-cache-de-respostas.md) | solução | Cache isolado por empresa na chave e no escopo; pergunta pessoal nunca é cacheada (INC-01, INC-02). |
| [0002](docs/adr/0002-invalidacao-de-derivados-na-mudanca-da-base.md) | solução | Reindexação idempotente que trata a remoção, mais invalidação dos caches da empresa quando a base muda (INC-03). |
| [0003](docs/adr/0003-estrutura-do-prompt-para-o-cache-do-provider.md) | software | Prefixo estável no prompt; data e hora depois dele, para o prompt caching do provider voltar a valer (INC-04). |
| [0004](docs/adr/0004-defesa-contra-conteudo-hostil-na-base.md) | solução | Defesa em duas barreiras fora do modelo: sanitizar instruções na indexação e filtrar egressão na saída (INC-05). |
| [0005](docs/adr/0005-telemetria-captura-por-ambiente-e-redacao.md) | solução | Captura de conteúdo por ambiente na aplicação e redação de CPF/salário no Collector (INC-06). |
| [0006](docs/adr/0006-regras-do-gate-de-qualidade.md) | corporativa | Gate por comparação pareada com a baseline, com avaliador quebrado sempre reprovando. |

Threat model (fronteiras de confiança e cobertura OWASP LLM Top 10 2025): [docs/threat-model.md](docs/threat-model.md).

## O que não foi alterado

`provider-fake/`, `hr-fake/`, `edge/`, `incidents/` e `app/knowledge_base/` são intocáveis e ficaram
idênticos ao repositório base. O contrato do assistente (rotas, campos e valores de `origin`) é mantido.
A tag `v1-baseline` marca o commit em que `app/` é exatamente o do repositório base, com a suíte e a
baseline já presentes.
