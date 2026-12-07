"""Gera cloudflare/src/bundle.js a partir dos MESMOS arquivos que o agent gate testa.

    python cloudflare/build_bundle.py

Fonte única da verdade: agente/prompts/*.txt e agente/politicas/*.md. O bundle não é
versionado (.gitignore); a esteira o gera antes de cada deploy, então prompt e política
publicados são sempre os que passaram no gate.
"""

import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = Path(__file__).resolve().parent / "src" / "bundle.js"


def gerar() -> dict:
    return {
        "prompts": {
            a.stem: a.read_text(encoding="utf-8") for a in sorted((RAIZ / "agente" / "prompts").glob("*.txt"))
        },
        # ordem alfabética = a mesma de atendimento.politicas() (desempate do RAG)
        "politicas": {
            a.name: a.read_text(encoding="utf-8")
            for a in sorted((RAIZ / "agente" / "politicas").glob("*.md"))
        },
    }


if __name__ == "__main__":
    bundle = gerar()
    SAIDA.write_text(
        "export default " + json.dumps(bundle, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8"
    )
    print(f"bundle: {len(bundle['prompts'])} prompts, {len(bundle['politicas'])} políticas → {SAIDA}")
