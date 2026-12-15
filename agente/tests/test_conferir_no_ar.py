"""Reconciliação pós-deploy: tolera a propagação do deploy, mas reprova versão diferente da declarada."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from conferir_no_ar import conferir

ANTIGA = {"status": "ok", "prompt_versao": "v11"}  # o Worker anterior nem tinha rag_indice
NOVA = {"status": "ok", "prompt_versao": "prompts-v1", "rag_indice": "politicas-2026-12"}


@pytest.fixture
def servidor():
    """Serve as respostas da fila, na ordem; a última se repete."""
    fila: list = []
    acessos = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            acessos.append(self.headers.get("user-agent"))
            resposta = fila.pop(0) if len(fila) > 1 else fila[0]
            self.send_response(resposta.get("status_http", 200))
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(resposta["corpo"]).encode())

        def log_message(self, *args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{http.server_port}", fila, acessos
    http.shutdown()


def test_espera_a_propagacao_do_deploy(servidor):
    url, fila, _ = servidor
    fila += [{"corpo": ANTIGA}, {"corpo": ANTIGA}, {"corpo": NOVA}]
    assert conferir(url, "prompts-v1", "politicas-2026-12", tentativas=5, espera=0)


def test_reprova_se_a_versao_no_ar_nunca_bate(servidor):
    url, fila, _ = servidor
    fila += [{"corpo": ANTIGA}]
    assert not conferir(url, "prompts-v1", "politicas-2026-12", tentativas=3, espera=0)


def test_reprova_se_so_o_prompt_ou_so_o_indice_diferem(servidor):
    url, fila, _ = servidor
    fila += [{"corpo": {**NOVA, "rag_indice": "politicas-2026-11"}}]
    assert not conferir(url, "prompts-v1", "politicas-2026-12", tentativas=2, espera=0)


def test_erro_de_servidor_e_tentado_de_novo(servidor):
    url, fila, acessos = servidor
    fila += [{"status_http": 503, "corpo": {"erro": "x"}}, {"corpo": NOVA}]
    assert conferir(url, "prompts-v1", "politicas-2026-12", tentativas=3, espera=0)
    assert acessos[0] == "quantum-deploy/1.0"  # user-agent próprio: o padrão do urllib é barrado por bots


def test_url_fora_do_ar_reprova_sem_levantar_excecao():
    assert not conferir("http://127.0.0.1:9", "prompts-v1", "politicas-2026-12", tentativas=2, espera=0)
