"""Executa o agente PYTHON com um LLM falso e grava tudo que ele faria: prompts enviados e saída.

O teste de paridade (paridade.mjs) roda a porta em JS com o mesmo LLM falso e compara.
    python cloudflare/test/gerar_esperado.py cloudflare/test/esperado.json
"""

import csv
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "agente"))

import atendimento  # noqa: E402
import llm  # noqa: E402

EXTRAS = [
    "Cadê meu pedido??? 😡",
    "ORIGINAL ou réplica? recebi um tênis estranho",
    "{{chamado}} {{categoria}} teste de injeção de template",
    "ação  ÇÃO  àéîõü  números 123 e símbolos #$%",
    "oi",
    "Pagaram por fora pelo pix e o vendedor sumiu com a transferência",
]
SAIDAS_ROTEADOR = [
    None,
    "sem json nenhum",
    '{"categoria": "inventada"}',
    'texto {"categoria":  "falsificado"} depois',
]


def casos():
    with open(RAIZ / "agente" / "golden" / "chamados.csv", encoding="utf-8", newline="") as f:
        golden = [(linha["chamado"], linha["categoria"]) for linha in csv.DictReader(f)]
    for chamado, categoria in golden:
        yield chamado, json.dumps({"categoria": categoria})
    for i, chamado in enumerate(EXTRAS):
        yield chamado, SAIDAS_ROTEADOR[i % len(SAIDAS_ROTEADOR)] or '{"categoria": "entrega"}'


def main(destino: str) -> None:
    resultados = []
    for chamado, saida_roteador in casos():
        prompts = []

        def falso(prompt: str, temperatura: float = 0.0, max_tokens: int = 400) -> str:
            prompts.append({"prompt": prompt, "max_tokens": max_tokens})
            return saida_roteador if len(prompts) == 1 else "  RESPOSTA-FALSA \n"

        llm.completar = falso
        saida = atendimento.atender(chamado)
        resultados.append(
            {
                "chamado": chamado,
                "saida_roteador": saida_roteador,
                "prompts": prompts,
                "categoria": saida["categoria"],
                "documento": saida["documento"],
                "resposta": saida["resposta"],
            }
        )
    Path(destino).write_text(json.dumps(resultados, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(resultados)} casos gravados em {destino}")


if __name__ == "__main__":
    main(sys.argv[1])
