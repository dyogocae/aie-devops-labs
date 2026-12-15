// Worker do agente de atendimento da Quantum Commerce (Cloudflare Workers + Workers AI).
//   GET  /        → saúde: ambiente, versão do prompt, modelo
//   GET  /ui      → front para consumir o agente (página única, sem dependências)
//   POST /chamado → {"texto": "..."} → {categoria, documento, resposta, ...}
// Configuração por ambiente: vars injetadas no deploy a partir de gitops/<ambiente>/agents.yaml
// (gitops/aplicar.py): AMBIENTE, MODELO, PROMPT_VERSAO, RAG_INDICE, TEMPERATURE, TOP_P, SEED,
// MAX_TOKENS_ROTEADOR, MAX_TOKENS_ESPECIALISTA, FLAG_MULTIAGENTE_ATIVADO. Sem var, valem os padrões do gate.

import bundle from "./bundle.js";
import { criarAgente } from "./agente.js";
import { PAGINA } from "./ui.js";

const agente = criarAgente(bundle);
const LIMITE_TEXTO = 2000;

const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "GET, POST, OPTIONS",
  "access-control-allow-headers": "content-type",
};

const numero = (valor, padrao) => {
  const n = Number(valor);
  return valor === undefined || valor === "" || Number.isNaN(n) ? padrao : n;
};
const flagLigada = (valor) => String(valor ?? "true").toLowerCase() !== "false";

function json(corpo, status = 200) {
  return new Response(JSON.stringify(corpo), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", ...CORS },
  });
}

// Workers AI devolve {response} nos modelos clássicos e o formato OpenAI nos mais novos.
// Quando a saída do modelo é um JSON válido, `response` pode vir JÁ PARSEADO (objeto, não texto):
// o roteador responde {"categoria": "..."}, então normalizamos tudo para string antes de seguir.
function textoDaResposta(saida) {
  const bruto = saida?.response ?? saida?.choices?.[0]?.message?.content ?? "";
  return typeof bruto === "string" ? bruto : JSON.stringify(bruto);
}

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });

    if (request.method === "GET" && pathname === "/ui") {
      const nonce = btoa(crypto.randomUUID());
      return new Response(PAGINA.replaceAll("__NONCE__", nonce), {
        headers: {
          "content-type": "text/html; charset=utf-8",
          "content-security-policy": `default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`,
          "x-content-type-options": "nosniff",
        },
      });
    }

    if (request.method === "GET" && pathname === "/") {
      return json({
        status: "ok",
        ambiente: env.AMBIENTE,
        prompt_versao: env.PROMPT_VERSAO,
        rag_indice: env.RAG_INDICE ?? null,
        modelo: `workers-ai:${env.MODELO}`,
        flags: { multiagente_ativado: flagLigada(env.FLAG_MULTIAGENTE_ATIVADO) },
      });
    }

    if (request.method === "POST" && pathname === "/chamado") {
      // feature flag (gitops): kill switch do multiagente. Desligado, o chamado vai para um humano.
      if (!flagLigada(env.FLAG_MULTIAGENTE_ATIVADO)) {
        return json(
          { erro: "multiagente desativado pela feature flag multiagente_ativado", acao: "encaminhar ao atendimento humano" },
          503,
        );
      }
      let corpo;
      try {
        corpo = await request.json();
      } catch {
        return json({ erro: "corpo inválido: envie JSON {\"texto\": \"...\"}" }, 400);
      }
      const texto = typeof corpo?.texto === "string" ? corpo.texto.trim() : "";
      if (!texto) return json({ erro: "campo 'texto' é obrigatório" }, 400);
      if (texto.length > LIMITE_TEXTO) return json({ erro: `texto acima de ${LIMITE_TEXTO} caracteres` }, 413);

      const llm = async (prompt, maxTokens) =>
        textoDaResposta(
          await env.AI.run(env.MODELO, {
            messages: [{ role: "user", content: prompt }],
            max_tokens: maxTokens,
            temperature: numero(env.TEMPERATURE, 0),
            top_p: numero(env.TOP_P, 1),
            seed: numero(env.SEED, 42), // mesmo papel do LLM_SEED no llm.py: reduz ruído entre execuções
          }),
        );

      try {
        const resultado = await agente.atender(texto, llm, {
          promptVersao: env.PROMPT_VERSAO,
          modelo: `workers-ai:${env.MODELO}`,
          maxTokensRoteador: numero(env.MAX_TOKENS_ROTEADOR, 30),
          maxTokensEspecialista: numero(env.MAX_TOKENS_ESPECIALISTA, 160),
        });
        return json(resultado);
      } catch (erro) {
        return json({ erro: "falha ao consultar o modelo", detalhe: String(erro?.message ?? erro) }, 502);
      }
    }

    return json({ erro: "rota não encontrada" }, 404);
  },
};
