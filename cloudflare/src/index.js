// Worker do agente de atendimento da Quantum Commerce (Cloudflare Workers + Workers AI).
//   GET  /        → saúde: ambiente, versão do prompt, modelo
//   GET  /ui      → front para consumir o agente (página única, sem dependências)
//   POST /chamado → {"texto": "..."} → {categoria, documento, resposta, ...}
// Configuração por ambiente (vars no wrangler.toml, que vêm do gitops/): MODELO, PROMPT_VERSAO, AMBIENTE.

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
        modelo: `workers-ai:${env.MODELO}`,
      });
    }

    if (request.method === "POST" && pathname === "/chamado") {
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
            temperature: 0,
            seed: 42, // mesmo papel do LLM_SEED no llm.py: reduz ruído entre execuções
          }),
        );

      try {
        const resultado = await agente.atender(texto, llm, {
          promptVersao: env.PROMPT_VERSAO,
          modelo: `workers-ai:${env.MODELO}`,
        });
        return json(resultado);
      } catch (erro) {
        return json({ erro: "falha ao consultar o modelo", detalhe: String(erro?.message ?? erro) }, 502);
      }
    }

    return json({ erro: "rota não encontrada" }, 404);
  },
};
