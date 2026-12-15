"""Gera cloudflare/src/bundle.js: prompts e políticas que o Worker embute.

    python cloudflare/build_bundle.py                       # tudo da árvore de trabalho (o que o gate testou)
    python cloudflare/build_bundle.py --roteador-ref prompts-v1 --especialista-ref prompts-v1 \
                                      --politicas-ref politicas-2026-12

Fonte única da verdade: agente/prompts/*.txt e agente/politicas/*.md. Cada parte pode vir de um ref do Git
(tag ou commit): é assim que a produção fica fixada numa versão imutável enquanto o staging acompanha o HEAD
(gitops/<ambiente>/agents.yaml). "HEAD" ou ausência de ref = árvore de trabalho. O bundle não é versionado
(.gitignore): a esteira o gera antes de cada deploy.
"""

import argparse
import json
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = Path(__file__).resolve().parent / "src" / "bundle.js"


def _git(*args: str, raiz: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=raiz, capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout


def _arvore(ref: str | None) -> bool:
    return ref in (None, "", "HEAD")


def _listar(pasta: str, sufixo: str, ref: str | None, raiz: Path) -> list[str]:
    # ordem alfabética = a mesma de atendimento.politicas() (desempate do RAG)
    if _arvore(ref):
        return sorted(a.name for a in (raiz / pasta).glob(f"*{sufixo}"))
    nomes = _git("ls-tree", "--name-only", ref, f"{pasta}/", raiz=raiz).splitlines()
    return sorted(Path(n).name for n in nomes if n.endswith(sufixo))


def _ler(caminho: str, ref: str | None, raiz: Path) -> str:
    if _arvore(ref):
        return (raiz / caminho).read_text(encoding="utf-8")
    return _git("show", f"{ref}:{caminho}", raiz=raiz)


def gerar(roteador_ref=None, especialista_ref=None, politicas_ref=None, raiz: Path = RAIZ) -> dict:
    refs_prompt = {"roteador": roteador_ref, "especialista": especialista_ref}
    return {
        "prompts": {n: _ler(f"agente/prompts/{n}.txt", r, raiz) for n, r in sorted(refs_prompt.items())},
        "politicas": {
            n: _ler(f"agente/politicas/{n}", politicas_ref, raiz)
            for n in _listar("agente/politicas", ".md", politicas_ref, raiz)
        },
    }


def escrever(bundle: dict, destino: Path = SAIDA) -> None:
    destino.write_text(
        "export default " + json.dumps(bundle, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--roteador-ref")
    parser.add_argument("--especialista-ref")
    parser.add_argument("--politicas-ref")
    args = parser.parse_args()
    bundle = gerar(args.roteador_ref, args.especialista_ref, args.politicas_ref)
    escrever(bundle)
    print(f"bundle: {len(bundle['prompts'])} prompts, {len(bundle['politicas'])} políticas → {SAIDA}")
