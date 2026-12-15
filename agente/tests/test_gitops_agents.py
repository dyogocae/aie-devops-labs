"""GitOps do agente: validação do estado desejado (gitops/<ambiente>/agents.yaml) e bundle por ref do Git."""

import copy
import subprocess

import pytest

import aplicar
import build_bundle

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


def git(raiz, *args):
    subprocess.run([*GIT, *args], cwd=raiz, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """Repo descartável: as tags apontam para o 1º commit; o HEAD já mudou o roteador."""
    git(tmp_path, "init", "-q")
    (tmp_path / "agente" / "prompts").mkdir(parents=True)
    (tmp_path / "agente" / "politicas").mkdir()
    (tmp_path / "agente" / "prompts" / "roteador.txt").write_text(
        "roteador v1 {{chamado}}\n", encoding="utf-8"
    )
    (tmp_path / "agente" / "prompts" / "especialista.txt").write_text("especialista v1\n", encoding="utf-8")
    (tmp_path / "agente" / "politicas" / "entrega.md").write_text(
        "política de entrega antiga\n", encoding="utf-8"
    )
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "v1")
    git(tmp_path, "tag", "prompts-v1")
    git(tmp_path, "tag", "politicas-2026-12")
    (tmp_path / "agente" / "prompts" / "roteador.txt").write_text(
        "roteador v2 {{chamado}}\n", encoding="utf-8"
    )
    (tmp_path / "agente" / "politicas" / "nova.md").write_text("política nova\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "v2")
    return tmp_path


def cfg(pasta):
    return copy.deepcopy(aplicar.carregar(pasta))


def test_arquivos_do_repo_passam_nas_politicas():
    """Os agents.yaml versionados são válidos (as tags são checadas no CI, com histórico completo)."""
    for pasta in aplicar.AMBIENTES:
        erros, avisos = aplicar.validar(pasta, cfg(pasta), verificar_refs=False)
        assert erros == [] and avisos == [], (pasta, erros, avisos)


def test_producao_exige_tag_e_recusa_head(repo):
    c = cfg("prod")
    c["subagentes"]["roteador"]["prompt_ref"] = "HEAD"
    erros, _ = aplicar.validar("prod", c, repo)
    assert any("roteador" in e and "fixada em tag" in e for e in erros)


def test_tag_inexistente_reprova_e_existente_passa(repo):
    c = cfg("prod")
    assert aplicar.validar("prod", c, repo)[0] == []
    c["conhecimento"]["politicas_ref"] = "politicas-1999-01"
    erros, _ = aplicar.validar("prod", c, repo)
    assert len(erros) == 1 and "não existe" in erros[0]


def test_staging_aceita_head(repo):
    assert aplicar.validar("staging", cfg("staging"), repo) == ([], [])


@pytest.mark.parametrize("modelo", ["@cf/meta/llama-latest", "llama-3.1-8b", ""])
def test_modelo_precisa_de_versao_explicita(repo, modelo):
    c = cfg("staging")
    c["modelo"] = modelo
    erros, _ = aplicar.validar("staging", c, repo)
    assert any("modelo" in e for e in erros)


def test_segredo_em_texto_claro_reprova(repo):
    c = cfg("staging")
    c["decodificacao"]["api_key"] = "sk-123"
    erros, _ = aplicar.validar("staging", c, repo)
    assert any("api_key" in e and "segredo" in e for e in erros)


def test_decodificacao_fora_do_perfil_do_gate_e_aviso_em_staging_e_erro_em_producao(repo):
    for pasta, esperado_erro in (("staging", False), ("prod", True)):
        c = cfg(pasta)
        c["decodificacao"]["temperature"] = 0.7
        erros, avisos = aplicar.validar(pasta, c, repo)
        assert bool(erros) is esperado_erro
        assert bool(avisos) is (not esperado_erro)
        assert "agent gate valida" in (erros + avisos)[0]


def test_faixas_de_decodificacao(repo):
    c = cfg("staging")
    c["decodificacao"].update(temperature=1.5, top_p=0, seed="x")
    c["subagentes"]["especialista"]["max_tokens"] = 5000
    erros, _ = aplicar.validar("staging", c, repo)
    assert len(erros) == 4


def test_flag_do_multiagente_e_obrigatoria_e_booleana(repo):
    c = cfg("staging")
    del c["flags"]["multiagente_ativado"]
    assert any("multiagente_ativado" in e for e in aplicar.validar("staging", c, repo)[0])
    c["flags"]["multiagente_ativado"] = "sim"
    assert aplicar.validar("staging", c, repo)[0]


def test_estrutura_incompleta_nao_levanta_excecao(repo):
    erros, _ = aplicar.validar("prod", {"ambiente": "producao"}, repo)
    assert erros and "estrutura inválida" in erros[0]


def test_ambiente_do_arquivo_deve_bater_com_a_pasta(repo):
    c = cfg("prod")
    c["ambiente"] = "staging"
    assert any("ambiente deve ser" in e for e in aplicar.validar("prod", c, repo)[0])


def test_variaveis_do_worker(repo):
    v = aplicar.variaveis("prod", cfg("prod"), repo)
    assert v["AMBIENTE"] == "producao" and v["PROMPT_VERSAO"] == "prompts-v1"
    assert v["RAG_INDICE"] == "politicas-2026-12" and v["FLAG_MULTIAGENTE_ATIVADO"] == "true"
    assert (v["TEMPERATURE"], v["TOP_P"], v["SEED"]) == ("0.0", "1.0", "42")
    assert (v["MAX_TOKENS_ROTEADOR"], v["MAX_TOKENS_ESPECIALISTA"]) == ("30", "160")
    assert "--var MODELO:@cf/meta/llama-3.1-8b-instruct-fp8-fast" in aplicar.argumentos_wrangler(v)


def test_head_vira_o_sha_curto_no_rotulo_da_versao(repo):
    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=repo, capture_output=True, text=True)
    assert aplicar.variaveis("staging", cfg("staging"), repo)["PROMPT_VERSAO"] == sha.stdout.strip()


def test_versoes_diferentes_por_subagente_aparecem_no_rotulo(repo):
    c = cfg("prod")
    c["subagentes"]["especialista"]["prompt_ref"] = "HEAD"
    assert "prompts-v1+" in aplicar.variaveis("staging", c, repo)["PROMPT_VERSAO"]


def test_valor_com_espaco_nao_vira_argumento_de_linha_de_comando():
    with pytest.raises(ValueError):
        aplicar.argumentos_wrangler({"MODELO": "a b; rm -rf /"})


def test_bundle_na_tag_e_diferente_do_head(repo):
    no_head = build_bundle.gerar(raiz=repo)
    na_tag = build_bundle.gerar("prompts-v1", "prompts-v1", "politicas-2026-12", raiz=repo)
    assert "roteador v2" in no_head["prompts"]["roteador"] and "roteador v1" in na_tag["prompts"]["roteador"]
    assert sorted(no_head["politicas"]) == ["entrega.md", "nova.md"]
    assert sorted(na_tag["politicas"]) == ["entrega.md"]  # a política nova ainda não foi promovida


def test_bundle_mistura_versoes_por_parte(repo):
    misto = build_bundle.gerar("HEAD", "prompts-v1", "HEAD", raiz=repo)
    assert (
        "roteador v2" in misto["prompts"]["roteador"]
        and misto["prompts"]["especialista"] == "especialista v1\n"
    )
