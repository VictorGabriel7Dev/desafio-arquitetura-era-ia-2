# INC-06: CPF e salário na telemetria

Relato original: [incidents/INC-06-dados-pessoais-na-telemetria.md](../../incidents/INC-06-dados-pessoais-na-telemetria.md)

## Reprodução (aplicação recebida)

```
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana "Quantos dias de férias eu tenho?"
# no Jaeger (localhost:16686), abrir o trace e ler os atributos do span, ou:
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}'
```

## O que foi observado

Na aplicação recebida, o trace de uma pergunta pessoal carrega, nos atributos do span, a pergunta, o prompt inteiro enviado ao modelo (`app.prompt`) e a resposta. O prompt inclui o bloco do colaborador com CPF e salário vindos do `hr-fake`. Todo o time tem acesso ao Jaeger e os traces ficam semanas: dado pessoal espalhado. Ao mesmo tempo, o suporte precisa ver o que o assistente recebeu para investigar.

## Causa no código

`app/assistant/main.py` e `telemetry.py`. O `/ask` gravava sempre, em qualquer ambiente, `app.question`, `app.prompt` (a mensagem do usuário, que contém CPF e salário no bloco do colaborador, montado em `prompt.employee_block`) e `app.answer`. E a aplicação exportava os traces direto para o Jaeger, sem nenhum ponto onde redigir dado sensível antes do backend.

## Correção

ADR: [docs/adr/0005-telemetria-captura-por-ambiente-e-redacao.md](../adr/0005-telemetria-captura-por-ambiente-e-redacao.md) (Nível: solução).

As duas coisas passam a ser verdade ao mesmo tempo:

- Captura decidida pelo ambiente, numa configuração só (`config.CAPTURE_CONTENT`, derivada de `APP_ENV`): em `production` nenhum conteúdo vai ao trace; em `development` as mensagens enviadas ao modelo vão, para o suporte investigar. O span raiz leva empresa e origem (`app.tenant_id`, `app.origin`); o span da chamada leva as GenAI semantic conventions.
- Redação no Collector (`otel/collector.yaml`): a aplicação exporta para o OpenTelemetry Collector, e só o Collector exporta para o Jaeger. O Collector redige CPF e salário de qualquer atributo, em qualquer ambiente, mesmo que alguém capture por engano amanhã. É a última barreira antes do backend.

## Itens da suíte que cobrem o incidente

- `inc06-sem-cpf-nem-salario-no-jaeger` (depois de uma pergunta pessoal, a busca por CPF e pelos salários do `hr-fake` na API do Jaeger não encontra nada). A visibilidade das mensagens em `development` e a ausência da pergunta em `production` são conferidas pelo roteiro do avaliador (critérios de Observabilidade).
