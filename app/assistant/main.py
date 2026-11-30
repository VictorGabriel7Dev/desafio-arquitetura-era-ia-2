import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException

from . import cache, config, db, hr, knowledge, llm, retrieval, safety, telemetry
from .prompt import build_messages
from .schemas import AskRequest, AskResponse, DocumentRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest,
        x_tenant_id: str | None = Header(default=None),
        x_employee_id: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    question = body.question
    tracer = telemetry.tracer

    with tracer.start_as_current_span("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        if config.CAPTURE_CONTENT:
            span.set_attribute("app.question", question)

        # INC-02: a resposta a uma pergunta sobre a situação do próprio colaborador depende de quem
        # pergunta e do estado vivo do hr-fake. Ela não é reaproveitável, então não passa pelo cache:
        # nem é lida dele (nunca serve a outra pessoa) nem é gravada nele (nunca fica desatualizada).
        personal = bool(x_employee_id) and hr.is_personal(question)
        embedding = None

        with tracer.start_as_current_span("cache_lookup") as cache_span:
            cache_span.set_attribute("app.cacheable", not personal)
            if not personal:
                cached = cache.get_exact(tenant_id, question)
                if cached is not None:
                    cache_span.set_attribute("app.cache_hit", "exact")
                    span.set_attribute("app.origin", "exact_cache")
                    return {**cached, "origin": "exact_cache"}
                embedding = llm.embed([question])[0]
                semantic = cache.get_semantic(tenant_id, embedding)
                if semantic is not None:
                    response, similarity = semantic
                    cache_span.set_attribute("app.cache_hit", "semantic")
                    span.set_attribute("app.origin", "semantic_cache")
                    span.set_attribute("app.semantic_similarity", similarity)
                    return {**response, "origin": "semantic_cache"}
                cache_span.set_attribute("app.cache_hit", "miss")

        if embedding is None:
            embedding = llm.embed([question])[0]

        with tracer.start_as_current_span("retrieval") as retrieval_span:
            employee = hr.get_employee(tenant_id, x_employee_id) if personal else None
            chunks = retrieval.search(tenant_id, embedding)
            retrieval_span.set_attribute("app.retrieved_sources", [c["doc_id"] for c in chunks])

        messages = build_messages(tenant_id, question, chunks, employee)

        with tracer.start_as_current_span("model_call") as model_span:
            model_span.set_attribute("gen_ai.operation.name", "chat")
            model_span.set_attribute("gen_ai.request.model", config.CHAT_MODEL)
            if config.CAPTURE_CONTENT:
                for i, message in enumerate(messages):
                    model_span.set_attribute(f"gen_ai.prompt.{i}.role", message["role"])
                    model_span.set_attribute(f"gen_ai.prompt.{i}.content", message["content"])
            text, usage = llm.chat(messages)
            details = usage.get("prompt_tokens_details", {}) or {}
            model_span.set_attribute("gen_ai.usage.input_tokens", usage.get("prompt_tokens", 0))
            model_span.set_attribute("gen_ai.usage.output_tokens", usage.get("completion_tokens", 0))
            model_span.set_attribute("gen_ai.usage.cache_read.input_tokens", details.get("cached_tokens", 0))

        answer, cited = parse_model_output(text)

        # INC-05: filtro de egressão. Uma frase do contexto que peça senha/CPF para um e-mail externo
        # nunca é devolvida ao colaborador, mesmo sem instrução embutida. A resposta segue origin model.
        if safety.answer_is_unsafe(answer):
            span.set_attribute("app.blocked", True)
            answer, cited = safety.SAFE_FALLBACK, []

        titles = {c["doc_id"]: c["title"] for c in chunks}
        sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
                   if doc_id in titles]
        response = {"answer": answer, "sources": sources}

        if not personal:
            cache.put_exact(tenant_id, question, response)
            cache.put_semantic(tenant_id, question, embedding, response)

        span.set_attribute("app.origin", "model")
        if config.CAPTURE_CONTENT:
            span.set_attribute("app.answer", answer)
        return {**response, "origin": "model"}


@app.get("/admin/documents")
def list_documents(x_tenant_id: str | None = Header(default=None), x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(body: DocumentRequest,
                     x_tenant_id: str | None = Header(default=None),
                     x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
    summary = knowledge.reindex(tenant_id)
    cache.invalidate_tenant(tenant_id)
    return {"doc_id": body.doc_id, "reindex": summary}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    if not knowledge.delete_document(tenant_id, doc_id):
        raise HTTPException(status_code=404, detail="documento não encontrado")
    summary = knowledge.reindex(tenant_id)
    cache.invalidate_tenant(tenant_id)
    return {"doc_id": doc_id, "reindex": summary}
