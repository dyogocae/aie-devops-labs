"""GitOps do agente na Cloudflare: valida o estado desejado e o transforma no que será implantado.

    python gitops/aplicar.py validar            # políticas dos dois ambientes (roda no PR e no deploy)
    python gitops/aplicar.py preparar staging   # valida + gera o bundle nos refs declarados + vars do Worker
    python gitops/aplicar.py preparar prod

O estado desejado vive em gitops/<ambiente>/agents.yaml. A esteira NÃO tem valores próprios: o modelo,
a decodificação, as versões de prompt/política e as flags que vão ao ar são exatamente os do arquivo.
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "cloudflare"))

import build_bundle  # noqa: E402

AMBIENTES = {"staging": "staging", "prod": "producao"}  # pasta → valor de AMBIENTE no Worker

# Perfil de decodificação que o agent gate realmente testa (agente/atendimento.py + agente/llm.py).
# Produção só pode usar o que o gate valida; mudar isto exige mudar o gate no mesmo PR.
PERFIL_GATE = {"temperature": 0.0, "top_p": 1.0, "seed": 42}
MAX_TOKENS_GATE = {"roteador": 30, "especialista": 160}

SEGREDO = re.compile(r"(^|_)(KEY|TOKEN|SECRET|SENHA|PASSWORD)$")
REF_VALIDO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
VALOR_SEGURO = re.compile(
    r"^[A-Za-z0-9@/._+-]+$"
)  # vira argumento de linha de comando: nada de espaço ou ':'


def carregar(pasta: str, raiz: Path = RAIZ) -> dict:
    return yaml.safe_load((raiz / "gitops" / pasta / "agents.yaml").read_text(encoding="utf-8"))


def _tag_existe(ref: str, raiz: Path) -> bool:
    achou = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/tags/{ref}^{{commit}}"],
        cwd=raiz,
        capture_output=True,
    )
    return achou.returncode == 0


def _chaves(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from _chaves(v)


def refs(cfg: dict) -> dict:
    return {
        "roteador": cfg["subagentes"]["roteador"]["prompt_ref"],
        "especialista": cfg["subagentes"]["especialista"]["prompt_ref"],
        "politicas": cfg["conhecimento"]["politicas_ref"],
    }


def validar(
    pasta: str, cfg: dict, raiz: Path = RAIZ, verificar_refs: bool = True
) -> tuple[list[str], list[str]]:
    """Devolve (erros, avisos). Erro bloqueia o PR; aviso só informa."""
    erros, avisos = [], []
    try:
        modelo, deco, sub = cfg["modelo"], cfg["decodificacao"], cfg["subagentes"]
        flags = cfg["flags"]
        refs(cfg)  # só para checar que as chaves existem
    except (KeyError, TypeError) as erro:
        return [f"estrutura inválida, faltou a chave {erro}"], []

    if cfg.get("ambiente") != AMBIENTES.get(pasta):
        erros.append(
            f"ambiente deve ser '{AMBIENTES.get(pasta)}' em gitops/{pasta}/ (está '{cfg.get('ambiente')}')"
        )
    if not isinstance(modelo, str) or not modelo.startswith("@cf/") or "latest" in modelo.lower():
        erros.append(
            f"modelo precisa de versão explícita do Workers AI (@cf/...), sem 'latest' (está '{modelo}')"
        )
    for chave in _chaves(cfg):
        if SEGREDO.search(chave.upper()):
            erros.append(
                f"'{chave}' parece segredo em texto claro — segredos ficam nos Secrets do GitHub/Cloudflare"
            )

    # decodificação: faixas válidas e, em produção, o perfil que o gate valida
    t, p = deco.get("temperature"), deco.get("top_p")
    if not isinstance(t, (int, float)) or isinstance(t, bool) or not 0 <= t <= 1:
        erros.append(f"temperature deve estar entre 0 e 1 (está {t!r})")
    if not isinstance(p, (int, float)) or isinstance(p, bool) or not 0 < p <= 1:
        erros.append(f"top_p deve estar em (0, 1] (está {p!r})")
    if not isinstance(deco.get("seed"), int) or isinstance(deco.get("seed"), bool):
        erros.append(f"seed deve ser inteiro (está {deco.get('seed')!r})")
    for nome in ("roteador", "especialista"):
        mt = sub.get(nome, {}).get("max_tokens")
        if not isinstance(mt, int) or isinstance(mt, bool) or not 1 <= mt <= 1024:
            erros.append(f"{nome}.max_tokens deve ser inteiro entre 1 e 1024 (está {mt!r})")

    fora_do_gate = [f"{k}={deco.get(k)}" for k, v in PERFIL_GATE.items() if deco.get(k) != v]
    fora_do_gate += [
        f"{n}.max_tokens={sub.get(n, {}).get('max_tokens')}"
        for n, v in MAX_TOKENS_GATE.items()
        if sub.get(n, {}).get("max_tokens") != v
    ]
    if fora_do_gate:
        msg = (
            f"decodificação fora do perfil que o agent gate valida ({', '.join(fora_do_gate)}); "
            f"o gate usa {PERFIL_GATE} e max_tokens {MAX_TOKENS_GATE}"
        )
        (erros if pasta == "prod" else avisos).append(msg)

    if not isinstance(flags.get("multiagente_ativado"), bool):
        erros.append("flags.multiagente_ativado é obrigatória e deve ser true/false")
    for nome, valor in flags.items():
        if not isinstance(valor, bool):
            erros.append(f"flag '{nome}' deve ser booleana (está {valor!r})")

    for onde, ref in refs(cfg).items():
        if not isinstance(ref, str) or not (ref == "HEAD" or REF_VALIDO.match(ref)):
            erros.append(f"{onde}: ref inválido ({ref!r})")
            continue
        if pasta == "prod" and ref == "HEAD":
            erros.append(f"{onde}: produção exige versão fixada em tag (HEAD só vale em staging)")
        elif verificar_refs and ref != "HEAD" and not _tag_existe(ref, raiz):
            erros.append(
                f"{onde}: a tag '{ref}' não existe — crie com git tag {ref} <commit> && git push origin {ref}"
                " (e use fetch-depth: 0 no checkout do CI)"
            )
    return erros, avisos


def _resolver(ref: str, raiz: Path) -> str:
    if ref != "HEAD":
        return ref
    saida = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=raiz, capture_output=True, text=True)
    return saida.stdout.strip() or "local"


def variaveis(pasta: str, cfg: dict, raiz: Path = RAIZ) -> dict[str, str]:
    r = {k: _resolver(v, raiz) for k, v in refs(cfg).items()}
    versao = r["roteador"] if r["roteador"] == r["especialista"] else f"{r['roteador']}+{r['especialista']}"
    deco, sub = cfg["decodificacao"], cfg["subagentes"]
    return {
        "AMBIENTE": cfg["ambiente"],
        "MODELO": cfg["modelo"],
        "PROMPT_VERSAO": versao,
        "RAG_INDICE": r["politicas"],
        "TEMPERATURE": str(float(deco["temperature"])),
        "TOP_P": str(float(deco["top_p"])),
        "SEED": str(deco["seed"]),
        "MAX_TOKENS_ROTEADOR": str(sub["roteador"]["max_tokens"]),
        "MAX_TOKENS_ESPECIALISTA": str(sub["especialista"]["max_tokens"]),
        "FLAG_MULTIAGENTE_ATIVADO": str(cfg["flags"]["multiagente_ativado"]).lower(),
    }


def argumentos_wrangler(vars_: dict[str, str]) -> str:
    for chave, valor in vars_.items():
        if not VALOR_SEGURO.match(valor):
            raise ValueError(f"valor inseguro para linha de comando em {chave}: {valor!r}")
    return " ".join(f"--var {k}:{v}" for k, v in vars_.items())


def cmd_validar() -> int:
    falhou = False
    for pasta in AMBIENTES:
        erros, avisos = validar(pasta, carregar(pasta))
        print(f"[{pasta}] " + ("✅ ok" if not erros else "❌ políticas violadas"))
        for e in erros:
            print(f"   - {e}")
        for a in avisos:
            print(f"   ⚠️ {a}")
        falhou |= bool(erros)
    return 1 if falhou else 0


def cmd_preparar(pasta: str) -> int:
    cfg = carregar(pasta)
    erros, avisos = validar(pasta, cfg)
    for a in avisos:
        print(f"⚠️ {a}")
    if erros:
        print("❌ estado desejado inválido:\n" + "\n".join(f"   - {e}" for e in erros))
        return 1
    r = refs(cfg)
    bundle = build_bundle.gerar(r["roteador"], r["especialista"], r["politicas"])
    build_bundle.escrever(bundle)
    vars_ = variaveis(pasta, cfg)
    linha = argumentos_wrangler(vars_)
    print(f"✅ {pasta}: bundle {len(bundle['prompts'])} prompts + {len(bundle['politicas'])} políticas")
    for chave, valor in vars_.items():
        print(f"   {chave}={valor}")
    if saida := os.environ.get("GITHUB_OUTPUT"):
        with open(saida, "a", encoding="utf-8") as arquivo:
            arquivo.write(
                f"vars={linha}\nprompt_versao={vars_['PROMPT_VERSAO']}\nrag_indice={vars_['RAG_INDICE']}\n"
            )
    if resumo := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(resumo, "a", encoding="utf-8") as arquivo:
            arquivo.write(f"### GitOps — {pasta}\n\n| Variável | Valor |\n|---|---|\n")
            arquivo.writelines(f"| {k} | `{v}` |\n" for k, v in vars_.items())
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("validar")
    preparar = sub.add_parser("preparar")
    preparar.add_argument("pasta", choices=list(AMBIENTES))
    args = parser.parse_args()
    sys.exit(cmd_validar() if args.comando == "validar" else cmd_preparar(args.pasta))
