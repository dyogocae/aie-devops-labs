"""Testes do agent gate: a regra do enunciado, sem LLM e sem rede."""

import csv

import yaml

import agent_gate

LIMITES = yaml.safe_load((agent_gate.PASTA / "limites.yaml").read_text(encoding="utf-8"))


# o gate arredonda as taxas para 3 casas (agent_gate.taxas_por_categoria): é isso que chega a avaliar()
CINCO_DE_SEIS = round(5 / 6, 3)
QUATRO_DE_SEIS = round(4 / 6, 3)


def categoria(rot, rec, res):
    return {"roteamento": rot, "recuperacao": rec, "resposta": res}


def test_categoria_piora_mesmo_com_media_melhor():
    """O caso fraude_vendedor do enunciado: a média sobe, mas uma categoria regride."""
    baseline = {"fraude_vendedor": categoria(1.0, 1.0, 1.0), "entrega": categoria(0.33, 0.33, 0.33)}
    candidato = {"fraude_vendedor": categoria(0.33, 0.33, 0.33), "entrega": categoria(1.0, 1.0, 1.0)}

    assert agent_gate.media(candidato, "roteamento") == agent_gate.media(baseline, "roteamento")
    motivos = agent_gate.avaliar(candidato, baseline, LIMITES)
    assert any("fraude_vendedor/roteamento: regrediu" in m for m in motivos)


def test_um_caso_a_menos_e_ruido():
    """Cair 1 de 6 casos (≈17 p.p.) é variação do LLM: dentro da tolerância e acima do piso."""
    baseline = {"entrega": categoria(1.0, 1.0, 1.0)}
    candidato = {"entrega": categoria(CINCO_DE_SEIS, CINCO_DE_SEIS, CINCO_DE_SEIS)}
    assert agent_gate.avaliar(candidato, baseline, LIMITES) == []


def test_dois_casos_a_menos_e_regressao():
    """Cair 2 de 6 (≈33 p.p.) passa do ruído medido: reprova pela regressão, mesmo acima do piso."""
    baseline = {"entrega": categoria(1.0, 1.0, 1.0)}
    candidato = {"entrega": categoria(QUATRO_DE_SEIS, QUATRO_DE_SEIS, QUATRO_DE_SEIS)}
    motivos = agent_gate.avaliar(candidato, baseline, LIMITES)
    assert len(motivos) == 3
    assert all("regrediu" in m for m in motivos)


def test_categorias_de_risco_exigem_mais():
    """4 de 6 basta para entrega, mas não para fraude_vendedor (piso de 83%)."""
    taxa = categoria(QUATRO_DE_SEIS, QUATRO_DE_SEIS, QUATRO_DE_SEIS)
    candidato = {"entrega": taxa, "fraude_vendedor": taxa}
    motivos = agent_gate.avaliar(candidato, {}, LIMITES)
    assert motivos
    assert all(m.startswith("fraude_vendedor/") and "abaixo do piso de 83%" in m for m in motivos)


def test_piso_categoria_so_cita_categorias_do_golden():
    """Evita erro de digitação no limites.yaml: piso para uma categoria que não existe nunca valeria."""
    with open(agent_gate.PASTA / "golden" / "chamados.csv", encoding="utf-8", newline="") as f:
        do_golden = {linha["categoria"] for linha in csv.DictReader(f)}
    assert set(LIMITES["piso_categoria"]) <= do_golden


def test_tres_casos_a_menos_e_regressao():
    baseline = {"entrega": categoria(0.83, 0.83, 0.83)}
    candidato = {"entrega": categoria(0.33, 0.33, 0.33)}
    motivos = agent_gate.avaliar(candidato, baseline, LIMITES)
    assert any("regrediu" in m for m in motivos)
    assert any("abaixo do piso" in m for m in motivos)


def test_sem_baseline_so_vale_o_piso():
    assert agent_gate.avaliar({"entrega": categoria(0.83, 0.83, 0.83)}, {}, LIMITES) == []
    assert agent_gate.avaliar({"entrega": categoria(0.17, 1.0, 1.0)}, {}, LIMITES)


def test_taxas_por_categoria_agrega_os_casos():
    def caso(cat, rot):
        return {
            "vars": {"categoria": cat},
            "namedScores": {"roteamento": rot, "recuperacao": 1, "resposta": 1},
        }

    resultado = {"results": {"results": [caso("a", 1), caso("a", 0), caso("b", 1)]}}
    taxas = agent_gate.taxas_por_categoria(resultado)
    assert taxas["a"]["roteamento"] == 0.5
    assert taxas["b"]["roteamento"] == 1.0


def test_erro_de_execucao_conta_como_reprovado():
    """Timeout ou limite do provedor não pode virar aprovação silenciosa."""
    resultado = {"results": {"results": [{"vars": {"categoria": "a"}, "namedScores": None}]}}
    assert agent_gate.taxas_por_categoria(resultado)["a"] == categoria(0, 0, 0)


def test_piso_por_categoria_sobrepoe_o_piso_geral():
    """Categoria de risco pode exigir mais que o piso geral, sem apertar as demais."""
    limites = {
        "piso": {"roteamento": 0.5, "recuperacao": 0.5, "resposta": 0.5},
        "piso_categoria": {"fraude_vendedor": {"roteamento": 0.8}},
        "tolerancia_ruido": 0.34,
    }
    taxas = {
        "fraude_vendedor": categoria(0.67, 1.0, 1.0),
        "entrega": categoria(0.67, 1.0, 1.0),
    }
    motivos = agent_gate.avaliar(taxas, {}, limites)
    assert motivos == ["fraude_vendedor/roteamento: 67% abaixo do piso de 80%"]
