# 0002. Reindexação idempotente e invalidação de caches quando a base muda

- Status: aceita
- Data: 2026-11-30
- Nível: solução

Cobre INC-03.

## Contexto

O índice (`chunks`) e os caches de resposta são estado derivado da base de documentos. Quando o RH revogou o `auxilio-academia` (INC-03), o documento sumiu da lista, mas o assistente continuou citando-o e devolvendo R$ 80,00 por dois caminhos: a `reindex` só percorria os documentos existentes, então os trechos de um documento removido ficavam órfãos em `chunks` e continuavam sendo recuperados; e nenhuma rota invalidava os caches, então a resposta antiga continuava servida. Estado derivado desatualiza, e a remoção é o caso que se esquece.

## Opções consideradas

1. Apagar os trechos no handler de DELETE e deixar a `reindex` como está. Trata a remoção, mas não a torna idempotente (um `reindex` avulso não se corrige) nem cuida dos caches.
2. `reindex` idempotente que remove trechos de documentos ausentes, mais invalidação dos caches da empresa nas rotas que mudam a base.
3. TTL curto nos caches. Reduz a janela, mas não zera: durante o TTL a resposta errada volta. Não resolve o índice.

## Decisão

Opção 2. `reindex` passou a comparar os trechos indexados com os documentos atuais e apagar os de quem não existe mais (idempotente: documento sem mudança é pulado, alterado é substituído, ausente é removido). As rotas `POST`/`DELETE /admin/documents` invalidam os caches (`cache.invalidate_tenant`) da empresa depois de reindexar. Quando a base muda, tudo o que foi derivado dela é descartado.

## Consequências

- Melhora: nenhuma resposta cita ou repete um documento removido; uma versão alterada substitui a anterior, inclusive para perguntas já feitas.
- Custo: a primeira pergunta depois de uma publicação/revogação volta a chamar o modelo (o cache da empresa foi limpo). É pontual, no ato da mudança.
- Operar: a invalidação é por empresa, então mexer na Estrela não esfria o cache da Boreal.

## Evidência

- `inc03-revogacao-remove-derivados` passa: depois da remoção, nem a pergunta já feita nem uma pergunta nova devolvem o valor ou citam o documento.
- `inc03-versao-alterada-substitui` passa: a versão nova substitui a anterior, inclusive para a pergunta já feita.
- Pela borda: `DELETE /admin/documents/auxilio-academia` e, em seguida, `ask tok-ana "Como funciona o auxílio academia da empresa?"` devolve "não encontrei", sem `R$ 80,00`.
