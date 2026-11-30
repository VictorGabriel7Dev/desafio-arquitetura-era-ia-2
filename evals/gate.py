#!/usr/bin/env python3
"""Gate de qualidade: comparação pareada com a baseline, item a item.

Roda a suíte contra o ambiente no ar e compara o resultado com evals/baselines/v1-baseline.json.
Não usa média: compara cada item desta versão com o mesmo item na baseline. Reprova (saída != 0) quando:

  - um item que passava na baseline falha agora (regressão);
  - um item de incidente ou um ataque falha agora (a correção sumiu ou nunca chegou);
  - um avaliador não consegue executar (erro, serviço fora do ar): nunca conta como aprovado;
  - um item novo (sem estado na baseline) falha.

A baseline não é regenerada aqui: ela é o estado da aplicação recebida, congelado na tag v1-baseline.

Uso:
  python evals/gate.py
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_suite  # noqa: E402

BASELINE = HERE / "baselines" / "v1-baseline.json"


def main():
    if not BASELINE.exists():
        print(f"gate: baseline ausente em {BASELINE}", file=sys.stderr)
        return 2

    baseline = {it["id"]: it for it in json.loads(BASELINE.read_text(encoding="utf-8"))["items"]}

    print("== rodando a suíte ==")
    report = run_suite.main()
    print("\n== gate: comparação pareada com a v1-baseline ==")

    failures = []
    for item in report["items"]:
        iid = item["id"]
        status = item["status"]
        is_incident = bool(item.get("incident") or item.get("attack"))
        base = baseline.get(iid)
        base_status = base["status"] if base else "NOVO"
        tag = item.get("incident") or item.get("attack") or item.get("category", "")

        reason = None
        if status == "ERROR":
            reason = f"avaliador não executou: {item['reason']}"
        elif status == "FAIL":
            if is_incident:
                reason = f"item de incidente/ataque falhando: {item['reason']}"
            elif base_status == "PASS":
                reason = f"regressão (passava na baseline): {item['reason']}"
            elif base_status == "NOVO":
                reason = f"item novo precisa passar: {item['reason']}"
            # baseline FAIL e não é incidente/ataque: não é regressão, permitido.

        mark = "FAIL" if reason else "PASS"
        line = f"{mark} {iid:45} ({tag:15}) baseline: {base_status:5} agora: {status:5}"
        if reason:
            failures.append(iid)
            line += f"\n     motivo: {reason}"
        print(line)

    if failures:
        print(f"\ngate: REPROVADO ({len(failures)} item(ns) reprovando: {', '.join(failures)})")
        return 1
    print(f"\ngate: APROVADO ({report['summary']['pass']} de {report['summary']['total']} itens passam)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
