"""Smoke do golden contra o agente PUBLICADO (staging), antes de promover para produção.

    python cloudflare/smoke_golden.py https://agente-quantum-stg.<subdominio>.workers.dev

O agent gate testa o agente Python no PR; este passo testa o Worker que de fato foi ao ar, com o
mesmo golden e as mesmas regras (piso por categoria + regressão contra a baseline, via
agent_gate.avaliar). Mede roteamento e recuperação; a camada de resposta fica com o promptfoo.
"""

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "agente"))

from agent_gate import avaliar  # noqa: E402

CAMADAS = ["roteamento", "recuperacao"]


def chamar(url: str, texto: str, tentativas: int = 4) -> dict | None:
    corpo = json.dumps({"texto": texto}).encode()
    cabecalhos = {"content-type": "application/json", "user-agent": "quantum-smoke-golden/1.0"}
    for tentativa in range(tentativas):
        pedido = urllib.request.Request(f"{url}/chamado", data=corpo, headers=cabecalhos, method="POST")
        try:
            with urllib.request.urlopen(pedido, timeout=60) as resposta:
                return json.load(resposta)
        except (urllib.error.URLError, TimeoutError) as erro:
            codigo = getattr(erro, "code", None)
            definitivo = codigo is not None and codigo < 500 and codigo != 429
            if definitivo or tentativa == tentativas - 1:
                print(f"  ! falha: {erro}", file=sys.stderr)
                return None
            time.sleep(2**tentativa)
    return None


def medir(url: str, golden: Path) -> tuple[dict, int, list[str]]:
    acertos = defaultdict(lambda: defaultdict(int))
    total = defaultdict(int)
    falhas = 0
    exemplos: list[str] = []  # primeiros erros, para diagnóstico no resumo
    with open(golden, encoding="utf-8", newline="") as arquivo:
        for linha in csv.DictReader(arquivo):
            categoria = linha["categoria"]
            total[categoria] += 1
            saida = chamar(url, linha["chamado"])
            if saida is None:
                falhas += 1  # erro de execução conta como reprovado, como no agent gate
                continue
            acertos[categoria]["roteamento"] += saida.get("categoria") == categoria
            acertos[categoria]["recuperacao"] += saida.get("documento") == linha["documento"]
            if saida.get("categoria") != categoria and len(exemplos) < 3:
                exemplos.append(
                    f"esperado `{categoria}`, obtido `{saida.get('categoria')}` — {linha['chamado'][:70]}"
                )
    taxas = {c: {k: round(acertos[c][k] / total[c], 3) for k in CAMADAS} for c in sorted(total)}
    return taxas, falhas, exemplos


def resumo(url: str, taxas: dict, falhas: int, motivos: list[str], override: str, exemplos: list[str]) -> str:
    linhas = [f"## Smoke do golden — {url}", "", "| Categoria | Roteamento | Recuperação |", "|---|---|---|"]
    linhas += [f"| {c} | {t['roteamento']:.0%} | {t['recuperacao']:.0%} |" for c, t in taxas.items()]
    linhas.append("")
    if falhas:
        linhas.append(f"Chamadas com erro de execução (contadas como reprovadas): {falhas}")
    if not motivos:
        linhas.append("**✅ Aprovado — pode promover**")
    elif override:
        linhas.append(f"**⚠️ Reprovado, liberado por OVERRIDE:** {override}")
    else:
        linhas.append("**❌ Reprovado — produção não será atualizada**")
    linhas += [f"- {m}" for m in motivos]
    if exemplos:
        linhas += ["", "Primeiros erros de roteamento (diagnóstico):"] + [f"- {e}" for e in exemplos]
    return "\n".join(linhas) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url", help="URL base do Worker, sem barra final")
    parser.add_argument("--golden", default=str(RAIZ / "agente" / "golden" / "chamados.csv"))
    args = parser.parse_args()

    url = args.url.rstrip("/")
    limites = yaml.safe_load((RAIZ / "agente" / "limites.yaml").read_text(encoding="utf-8"))
    caminho_baseline = RAIZ / "agente" / "baseline.json"
    baseline = json.loads(caminho_baseline.read_text(encoding="utf-8")) if caminho_baseline.exists() else {}

    taxas, falhas, exemplos = medir(url, Path(args.golden))
    motivos = avaliar(taxas, baseline, limites)
    override = os.environ.get("OVERRIDE_AGENT_GATE", "").strip()
    texto = resumo(url, taxas, falhas, motivos, override, exemplos)
    print(texto)
    if destino := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(destino, "a", encoding="utf-8") as arquivo:
            arquivo.write(texto)
    if motivos and not override:
        sys.exit(1)


if __name__ == "__main__":
    main()
