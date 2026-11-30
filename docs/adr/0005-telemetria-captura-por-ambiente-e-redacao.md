# 0005. Telemetria: captura por ambiente na aplicação, redação no Collector

- Status: aceita
- Data: 2026-11-30
- Nível: solução

Cobre INC-06.

## Contexto

A auditoria do DPO achou CPF e salário nos traces do Jaeger em produção (INC-06). A aplicação gravava, em qualquer ambiente, a pergunta, o prompt inteiro (que inclui o bloco do colaborador com CPF e salário) e a resposta, e exportava direto para o Jaeger, sem ponto de redação. Duas necessidades legítimas e em tensão: o suporte precisa ver o que o assistente recebeu para investigar; o DPO precisa que CPF e salário não fiquem espalhados por semanas, acessíveis a todo o time. As duas precisam ser verdade ao mesmo tempo. Além disso, a resposta de um RAG é uma cadeia de etapas, e um span só por requisição não mostra em qual etapa a falha está.

## Opções consideradas

1. Tirar todo conteúdo dos traces. O DPO fica satisfeito, o suporte fica cego.
2. Redigir só na aplicação. Protege o que a aplicação conhece, mas não o que alguém capturar por engano amanhã, nem um atributo novo.
3. Captura decidida pelo ambiente na aplicação, mais redação no Collector como última barreira, mais spans por etapa.

## Decisão

Opção 3.

- Spans por etapa: `cache_lookup`, `retrieval`, `model_call` sob o span raiz `ask`. O raiz leva `app.tenant_id` e `app.origin`; o `model_call` leva as GenAI semantic conventions (`gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`).
- Captura por ambiente, numa configuração só (`config.CAPTURE_CONTENT`, derivada de `APP_ENV`): em `production` nenhum conteúdo (pergunta, mensagens ao modelo, resposta) vai ao trace; em `development` as mensagens enviadas ao modelo vão, para o suporte investigar.
- Redação no Collector (`otel/collector.yaml`): a aplicação exporta para o OpenTelemetry Collector (OTLP), e só o Collector exporta para o Jaeger. O Collector redige CPF (`\d{3}\.\d{3}\.\d{3}-\d{2}`) e valores com separador de milhar (salário) de qualquer atributo, em qualquer ambiente.

Redigir na aplicação e redigir no Collector protegem coisas diferentes: a aplicação decide o que capturar; o Collector é a última barreira antes do backend, e protege inclusive do que alguém capturar por engano amanhã.

## Consequências

- Melhora: em `production` nenhum conteúdo vaza; em `development` o suporte vê as mensagens; em ambos CPF e salário nunca chegam ao Jaeger. Trocar o backend de traces vira uma mudança no Collector, não na instrumentação.
- Custo: o Collector é um serviço a mais no compose (exigido pelo requisito 3); a redação por valor mascara também outros valores monetários em `development` (ex.: valor de benefício), em troca de nunca deixar passar salário.
- Operar: a captura é controlada por `APP_ENV` (override `compose.development.yaml`); a regra de redação mora em `otel/collector.yaml`.

## Evidência

- `inc06-sem-cpf-nem-salario-no-jaeger` passa: depois de uma pergunta pessoal, a busca por CPF e pelos salários do `hr-fake` na API do Jaeger não encontra nada.
- Roteiro: `docker compose config` mostra `otel-collector`; o trace de uma pergunta ao modelo tem os spans por etapa e os atributos `gen_ai.*`; em `production` a busca pela pergunta no Jaeger dá `0`; em `development` as mensagens ao modelo (com data e hora) aparecem, e a busca por CPF/salário continua `0`.
