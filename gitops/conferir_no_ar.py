"""Reconciliação pós-deploy: o que está NO AR é o que o Git declara?

    python gitops/conferir_no_ar.py https://agente-quantum-prod.<subdominio>.workers.dev \
        --prompt prompts-v1 --rag politicas-2026-12

Logo depois do `wrangler deploy`, a rede da Cloudflare ainda pode servir a versão anterior por alguns
segundos. Por isso a conferência repete até bater (ou esgotar o prazo) em vez de falhar na 1ª leitura.
Serve também em staging: o smoke do golden só deve rodar depois que a versão candidata estiver no ar.
"""

import argparse
import json
import sys
import time
import urllib.request


def ler_saude(url: str) -> dict:
    pedido = urllib.request.Request(
        url.rstrip("/") + "/", headers={"user-agent": "quantum-deploy/1.0", "cache-control": "no-cache"}
    )
    with urllib.request.urlopen(pedido, timeout=15) as resposta:
        return json.load(resposta)


def conferir(url: str, prompt: str, rag: str, tentativas: int = 12, espera: float = 10.0) -> bool:
    for n in range(1, tentativas + 1):
        try:
            saude = ler_saude(url)
        except Exception as erro:  # rede, JSON inválido, 5xx: tenta de novo
            saude = f"erro: {erro!r}"
        else:
            if (saude.get("prompt_versao"), saude.get("rag_indice")) == (prompt, rag):
                print(f"✓ no ar == declarado (tentativa {n}): {json.dumps(saude, ensure_ascii=False)}")
                return True
        print(f"tentativa {n}/{tentativas}: no ar = {saude} | declarado = prompt {prompt}, rag {rag}")
        if n < tentativas:
            time.sleep(espera)
    return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--rag", required=True)
    parser.add_argument("--tentativas", type=int, default=12)
    parser.add_argument("--espera", type=float, default=10.0)
    args = parser.parse_args()
    if not conferir(args.url, args.prompt, args.rag, args.tentativas, args.espera):
        sys.exit("❌ o que está no ar não bate com o gitops/ (veja as tentativas acima)")
