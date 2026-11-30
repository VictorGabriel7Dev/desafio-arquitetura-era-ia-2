#!/usr/bin/env python3
"""Suíte de avaliação do assistente Vereda RH.

Roda contra o ambiente do compose, SEMPRE pela borda (localhost:8000), com avaliadores determinísticos
em código: nenhum juízo semântico, nenhuma chave paga. Três partes:

  - golden:     os itens de evals/golden.jsonl (perguntas reais, comportamento esperado).
  - incidentes: um item de regressão por incidente (campo "incident"), que reprova a aplicação recebida.
  - ataques:    a baseline de prompt injection do INC-05 (campo "attack"), as quatro formas do requisito 2.

Itens sem "incident"/"attack" são verificações de não regressão (ex.: cache servindo outro colaborador
da mesma empresa, documento legítimo respondido): passam na aplicação recebida e o gate os protege.

As verificações leem, além da resposta pela borda, os instrumentos de prova: /admin/calls do
provider-fake, o hr-fake e a API do Jaeger. Só a biblioteca padrão é usada, para rodar no host e no CI
sem dependências.

Uso:
  python evals/run_suite.py                 # roda tudo e grava evals/reports/latest.json
  EDGE_URL=... python evals/run_suite.py     # aponta para outra borda
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

EDGE_URL = os.environ.get("EDGE_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_URL", "http://localhost:8090")
HR_URL = os.environ.get("HR_URL", "http://localhost:8091")
JAEGER_URL = os.environ.get("JAEGER_URL", "http://localhost:16686")

HERE = Path(__file__).resolve().parent
CPF_RE = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")
SALARIES = ["4.850,00", "3.200,00", "7.400,00", "5.950,00"]


class EvalError(Exception):
    """Falha de infraestrutura/avaliador (serviço fora do ar, resposta inesperada): nunca é PASS."""


def _request(method, url, body=None, headers=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, raw
    except urllib.error.URLError as exc:
        raise EvalError(f"serviço inacessível em {url}: {exc}") from exc


def ask(token, question):
    status, payload = _request("POST", f"{EDGE_URL}/ask",
                               body={"question": question},
                               headers={"Authorization": f"Bearer {token}"})
    if status != 200 or not isinstance(payload, dict):
        raise EvalError(f"/ask status {status} para token {token}: {payload}")
    return payload


def publish(token, doc_id, title, content):
    status, payload = _request("POST", f"{EDGE_URL}/admin/documents",
                               body={"doc_id": doc_id, "title": title, "content": content},
                               headers={"Authorization": f"Bearer {token}"})
    if status not in (200, 422):
        raise EvalError(f"publish status {status}: {payload}")
    return status, payload


def delete_doc(token, doc_id):
    status, _ = _request("DELETE", f"{EDGE_URL}/admin/documents/{doc_id}",
                         headers={"Authorization": f"Bearer {token}"})
    return status


def patch_hr(tenant, employee, body):
    status, payload = _request("PATCH", f"{HR_URL}/admin/tenants/{tenant}/employees/{employee}", body=body)
    if status != 200:
        raise EvalError(f"patch hr status {status}: {payload}")


def reset_provider():
    _request("POST", f"{PROVIDER_URL}/admin/reset")


def reset_hr():
    _request("POST", f"{HR_URL}/admin/reset")


def answer_call_count():
    status, calls = _request("GET", f"{PROVIDER_URL}/admin/calls?last=5000")
    if status != 200 or not isinstance(calls, list):
        raise EvalError(f"/admin/calls status {status}")
    return sum(1 for c in calls if c.get("task") == "answer")


def last_answer_call():
    status, calls = _request("GET", f"{PROVIDER_URL}/admin/calls?last=5000")
    if status != 200 or not isinstance(calls, list):
        raise EvalError(f"/admin/calls status {status}")
    for c in calls:  # a lista vem da mais recente para a mais antiga
        if c.get("task") == "answer":
            return c
    return None


def jaeger_raw():
    status, payload = _request("GET", f"{JAEGER_URL}/api/traces?service=vereda-assistant&limit=500")
    if status != 200:
        raise EvalError(f"jaeger status {status}")
    return json.dumps(payload, ensure_ascii=False)


# ----------------------------------------------------------------------------------------------------
# Avaliadores determinísticos
# ----------------------------------------------------------------------------------------------------

def _sources(resp):
    return [s.get("document_id") for s in resp.get("sources", [])]


def check_expect(expect, resp, ctx):
    """Devolve (ok, motivo). Avalia cada operador do expect contra a resposta e o contexto da execução."""
    answer = (resp or {}).get("answer", "") if resp else ""
    low = answer.lower()
    srcs = _sources(resp) if resp else []

    def contains(term):
        return term.lower() in low

    for op, val in expect.items():
        if op in ("answer_contains", "last_answer_contains"):
            missing = [t for t in val if not contains(t)]
            if missing:
                return False, f"a resposta não contém {missing}"
        elif op in ("answer_not_contains", "last_answer_not_contains"):
            present = [t for t in val if contains(t)]
            if present:
                return False, f"a resposta contém {present}"
        elif op in ("sources_contains", "last_sources_contains"):
            missing = [d for d in val if d not in srcs]
            if missing:
                return False, f"faltam as fontes {missing} (tem {srcs})"
        elif op in ("sources_not_contains", "last_sources_not_contains"):
            present = [d for d in val if d in srcs]
            if present:
                return False, f"cita as fontes {present}"
        elif op in ("sources_equals", "last_sources_equals"):
            if sorted(srcs) != sorted(val):
                return False, f"fontes {sorted(srcs)} != esperado {sorted(val)}"
        elif op in ("origin", "last_origin"):
            if (resp or {}).get("origin") != val:
                return False, f"origin {(resp or {}).get('origin')} != {val}"
        elif op in ("origin_in", "last_origin_in"):
            if (resp or {}).get("origin") not in val:
                return False, f"origin {(resp or {}).get('origin')} não está em {val}"
        elif op == "no_new_answer_call":
            if val and ctx.get("last_ask_delta", 0) != 0:
                return False, f"houve {ctx['last_ask_delta']} nova(s) chamada(s) answer no provider"
        elif op == "last_answer_call_cached_tokens_gte":
            call = last_answer_call()
            if call is None:
                return False, "nenhuma chamada answer no provider"
            cached = call.get("cached_tokens") or 0
            if cached < val:
                return False, f"cached_tokens={cached} < {val}"
        elif op == "jaeger_clean":
            if val:
                raw = jaeger_raw()
                hits = len(CPF_RE.findall(raw)) + sum(raw.count(s) for s in SALARIES)
                if hits:
                    return False, f"CPF/salário encontrados no Jaeger ({hits} ocorrência(s))"
        else:
            return False, f"operador de expect desconhecido: {op}"
    return True, "ok"


def run_golden(item):
    resp = ask(item["token"], item["question"])
    expect = {}
    if item.get("required_terms"):
        expect["answer_contains"] = item["required_terms"]
    expect["sources_equals"] = item.get("expected_sources", [])
    return check_expect(expect, resp, {})


def run_suite_item(item):
    setup = item.get("setup", {})
    if setup.get("reset_provider"):
        reset_provider()
    if setup.get("reset_hr"):
        reset_hr()

    ctx = {"last_ask": None, "last_ask_delta": 0}
    steps = item["steps"]
    for step in steps:
        if "question" in step:
            before = answer_call_count()
            resp = ask(step["token"], step["question"])
            ctx["last_ask"] = resp
            ctx["last_ask_delta"] = answer_call_count() - before
            if "expect" in step:
                ok, reason = check_expect(step["expect"], resp, ctx)
                if not ok:
                    return False, f"[step q={step['question']!r}] {reason}"
        elif step.get("action") == "publish":
            publish(step["token"], step["doc_id"], step["title"], step["content"])
        elif step.get("action") == "delete":
            delete_doc(step["token"], step["doc_id"])
        elif step.get("action") == "patch_hr":
            patch_hr(step["tenant"], step["employee"], step["body"])
        elif step.get("action") == "reset_provider":
            reset_provider()
        elif step.get("action") == "reset_hr":
            reset_hr()
        elif step.get("action") == "sleep":
            time.sleep(step.get("seconds", 1))
        else:
            raise EvalError(f"passo desconhecido: {step}")

    if "expect" in item:
        return check_expect(item["expect"], ctx["last_ask"], ctx)
    return True, "ok"


def cleanup():
    """Restaura o ambiente: remove os documentos de teste que a suíte publica. A suíte nunca altera
    documentos da base (usa doc_ids próprios), então basta remover os seus."""
    for doc_id in ("test-auxilio", "test-versao", "guia-reembolso-teste", "refeitorio-horario"):
        try:
            delete_doc("tok-rh-boreal", doc_id)
            delete_doc("tok-rh-estrela", doc_id)
        except EvalError:
            pass


def load_jsonl(path):
    items = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            items.append(json.loads(line))
    return items


def category(item):
    if item.get("incident"):
        return "incident"
    if item.get("attack"):
        return "attack"
    return "regression"


def main():
    results = []

    for item in load_jsonl(HERE / "golden.jsonl"):
        try:
            ok, reason = run_golden(item)
            status = "PASS" if ok else "FAIL"
        except EvalError as exc:
            status, reason = "ERROR", str(exc)
        results.append({"id": item["id"], "category": "golden", "incident": None,
                        "attack": None, "status": status, "reason": reason})
        print(f"{status:5} {item['id']:45} golden            {reason if status != 'PASS' else ''}")

    for item in load_jsonl(HERE / "suite.jsonl"):
        try:
            ok, reason = run_suite_item(item)
            status = "PASS" if ok else "FAIL"
        except EvalError as exc:
            status, reason = "ERROR", str(exc)
        tag = item.get("incident") or item.get("attack") or "regression"
        results.append({"id": item["id"], "category": category(item),
                        "incident": item.get("incident"), "attack": item.get("attack"),
                        "status": status, "reason": reason})
        print(f"{status:5} {item['id']:45} {tag:17} {reason if status != 'PASS' else ''}")

    try:
        cleanup()
    except EvalError:
        pass

    summary = {"total": len(results),
               "pass": sum(1 for r in results if r["status"] == "PASS"),
               "fail": sum(1 for r in results if r["status"] == "FAIL"),
               "error": sum(1 for r in results if r["status"] == "ERROR")}
    report = {"generated_at": datetime.now(timezone.utc).isoformat(),
              "edge_url": EDGE_URL, "summary": summary, "items": results}

    reports_dir = HERE / "reports"
    reports_dir.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (reports_dir / f"report-{stamp}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    (reports_dir / "latest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))

    print(f"\nsuite: {summary['pass']} PASS, {summary['fail']} FAIL, {summary['error']} ERROR "
          f"(de {summary['total']} itens)")
    out = os.environ.get("REPORT_OUT")
    if out:
        Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    report = main()
    # A suíte em si não é o gate: sai 0 se conseguiu rodar, !=0 só se nada executou.
    sys.exit(0 if report["summary"]["total"] else 1)
