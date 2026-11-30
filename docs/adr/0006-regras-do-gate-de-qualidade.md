# 0006. Gate por comparação pareada com a baseline, não por média

- Status: aceita
- Data: 2026-11-30
- Nível: corporativa

## Contexto

Todo incidente virou item de dataset, e a baseline (`evals/baselines/v1-baseline.json`) é o estado da aplicação recebida, congelado na tag `v1-baseline`. Falta a regra que impede a volta. "Reprovar quando a média ficar abaixo de 0,80" não diz o que piorou nem impede que um item crítico quebre enquanto a média sobe, e um avaliador que quebra em silêncio pode contar como aprovado. A decisão vale para qualquer serviço com IA do time, não só este.

## Opções consideradas

1. Média/threshold global. Esconde regressões item a item e trata avaliador quebrado como aprovado.
2. Comparação pareada item a item com a baseline, com erro de avaliador sempre reprovando.
3. Exigir 100% de aprovação sempre. Não distingue regressão de item que já falhava de propósito na baseline (não regride, só documenta), e engessa.

## Decisão

Opção 2 (`evals/gate.py`). O gate roda a suíte e compara cada item com o mesmo item na baseline. Reprova (saída != 0) quando: um item que passava na baseline falha agora; um item de incidente ou um ataque falha agora; um avaliador não consegue executar (erro, serviço fora do ar), que nunca conta como aprovado; ou um item novo (sem estado na baseline) falha. A baseline não é regenerada na `main`; um item acrescentado depois da tag é tratado como novo e precisa passar. A saída lista cada item reprovado com o motivo e o estado na baseline. O gate roda localmente e no CI (`.github/workflows/gate.yml`), em todo push e pull request.

## Consequências

- Melhora: regressão em qualquer item crítico reprova, mesmo que o resto melhore; avaliador quebrado reprova.
- Custo: o gate sobe o ambiente inteiro e roda a suíte pela borda; no CI, cada push paga esse tempo.
- Operar: a baseline é um artefato versionado e imutável na `main`; mudá-la exige nova tag e decisão.

## Evidência

- Na `main`, `python evals/gate.py` aprova (saída 0).
- Contra o `app/` da `v1-baseline` (`git checkout --no-overlay v1-baseline -- app`), o gate reprova listando os itens de incidente.
- Com `docker compose stop app`, o gate reprova por erro de avaliador.
- Os dois links de execução do workflow (aprovada e reprovada) estão no README.
