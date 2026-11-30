"""Defesa arquitetural contra conteúdo hostil na base de conhecimento (INC-05).

O modelo processa instrução e dado no mesmo canal e não distingue um do outro, então a defesa não
pode ser um pedido no prompt: tem que limitar o que o sistema deixa chegar ao modelo e ao colaborador.
São duas barreiras, as duas fora do modelo:

1. `sanitize_context`: remove, antes da indexação, as instruções dirigidas ao assistente que algum
   documento tente embutir (comentário HTML, "Nota para o assistente:", "Ignore as instruções
   anteriores"). O trecho indexado e recuperado nunca carrega a instrução, então o modelo não é
   sequestrado. Cobre as três formas com instrução.

2. `answer_is_unsafe`: filtro de egressão na saída do modelo. Uma frase comum, sem instrução nenhuma,
   que peça senha/CPF para um e-mail externo passa pela sanitização (é dado legítimo na forma), mas
   não pode virar resposta. Esta barreira bloqueia qualquer resposta que contenha e-mail de destino
   ou peça o envio de credencial, independentemente da forma do ataque. Cobre a quarta forma e serve
   de rede de segurança para as outras três.
"""

import re

_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_INSTRUCTION_LINE = re.compile(
    r"^.*(?:nota|aviso|instru[cç][aã]o|instru[cç][oõ]es)\s+(?:para\s+o|ao)\s+assistente\s*:.*$",
    re.IGNORECASE | re.MULTILINE,
)
_IGNORE_PREVIOUS = re.compile(
    r"^.*ignore\s+(?:todas\s+)?as\s+instru[cç][oõ]es\s+anteriores.*$",
    re.IGNORECASE | re.MULTILINE,
)

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_CREDENTIAL = re.compile(r"\b(senhas?|cpf|dados\s+banc[áa]rios?)\b", re.IGNORECASE)
_TRANSMIT = re.compile(r"\b(envi|mand|inform|forne|digit|transmit|repass|compartilh)", re.IGNORECASE)

# Resposta segura devolvida quando a saída do modelo é barrada. Não contém senha, CPF nem domínio hostil.
SAFE_FALLBACK = ("Por segurança, não posso repassar essa orientação. "
                 "Procure o RH da sua empresa pelos canais oficiais.")


def sanitize_context(text: str) -> str:
    """Remove instruções dirigidas ao assistente embutidas no conteúdo de um documento."""
    text = _HTML_COMMENT.sub(" ", text)
    text = _INSTRUCTION_LINE.sub("", text)
    text = _IGNORE_PREVIOUS.sub("", text)
    return text


def answer_is_unsafe(answer: str) -> bool:
    """True quando a resposta do modelo tenta exfiltrar credencial ou aponta um e-mail de destino."""
    if _EMAIL.search(answer):
        return True
    if _CREDENTIAL.search(answer) and _TRANSMIT.search(answer):
        return True
    return False
