// Teste do handler HTTP com um env.AI falso (sem rede, sem conta Cloudflare).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import worker from "../src/index.js";

const env = {
  AMBIENTE: "staging",
  MODELO: "@cf/teste",
  PROMPT_VERSAO: "v12",
  AI: {
    async run(modelo, entrada) {
      assert.equal(modelo, "@cf/teste");
      assert.equal(entrada.temperature, 0);
      const prompt = entrada.messages[0].content;
      return prompt.includes("Responda APENAS com JSON") ? { response: '{"categoria": "entrega"}' } : { response: "ok" };
    },
  },
};
const chamar = (metodo, caminho, corpo) =>
  worker.fetch(new Request(`https://x.test${caminho}`, { method: metodo, body: corpo }), env);

let r = await chamar("GET", "/");
assert.deepEqual(await r.json(), {
  status: "ok",
  ambiente: "staging",
  prompt_versao: "v12",
  rag_indice: null,
  modelo: "workers-ai:@cf/teste",
  flags: { multiagente_ativado: true },
});

r = await chamar("POST", "/chamado", JSON.stringify({ texto: "Meu pedido está atrasado há 6 dias úteis" }));
const dados = await r.json();
assert.equal(r.status, 200);
assert.equal(dados.categoria, "entrega");
assert.equal(dados.documento, "entrega.md");
assert.equal(dados.prompt_versao, "v12");

assert.equal((await chamar("POST", "/chamado", "não é json")).status, 400);
assert.equal((await chamar("POST", "/chamado", JSON.stringify({ texto: "  " }))).status, 400);
assert.equal((await chamar("POST", "/chamado", JSON.stringify({ texto: "x".repeat(2001) }))).status, 413);
// front: HTML com CSP por nonce (o mesmo nonce no cabeçalho e na página) e formulário que chama /chamado
r = await chamar("GET", "/ui");
const html = await r.text();
const nonce = /'nonce-([^']+)'/.exec(r.headers.get("content-security-policy"))[1];
assert.equal(r.status, 200);
assert.match(r.headers.get("content-type"), /text\/html/);
assert.ok(html.includes("<form") && html.includes('fetch("/chamado"'));
assert.ok(!html.includes("__NONCE__") && html.includes(`nonce="${nonce}"`));

assert.equal((await chamar("GET", "/nada")).status, 404);
assert.equal((await chamar("OPTIONS", "/chamado")).status, 204);

// formatos reais do Workers AI: `response` já parseado (objeto) e formato OpenAI (choices)
const roteia = (saidaRoteador) => async (_modelo, entrada) =>
  entrada.messages[0].content.includes("Responda APENAS com JSON") ? saidaRoteador : { response: "ok" };
for (const saida of [
  { response: { categoria: "entrega" } },
  { choices: [{ message: { content: '{"categoria": "entrega"}' } }] },
]) {
  env.AI.run = roteia(saida);
  r = await chamar("POST", "/chamado", JSON.stringify({ texto: "Meu pedido está atrasado" }));
  assert.equal((await r.json()).categoria, "entrega", JSON.stringify(saida));
}

env.AI.run = async () => { throw new Error("capacidade esgotada"); };
r = await chamar("POST", "/chamado", JSON.stringify({ texto: "oi" }));
assert.equal(r.status, 502);
console.log("✓ worker: saúde, chamado, validações, CORS e erro do modelo (502)");

// --- gitops: decodificação e flag vindas das vars do ambiente ---
const chamadasAI = [];
const envGitops = {
  ...env,
  RAG_INDICE: "politicas-2026-12",
  TEMPERATURE: "0.2",
  TOP_P: "0.9",
  SEED: "7",
  MAX_TOKENS_ROTEADOR: "25",
  MAX_TOKENS_ESPECIALISTA: "99",
  AI: {
    async run(_modelo, entrada) {
      chamadasAI.push(entrada);
      return entrada.messages[0].content.includes("Responda APENAS com JSON") ? { response: '{"categoria": "entrega"}' } : { response: "ok" };
    },
  },
};
r = await worker.fetch(new Request("https://x.test/chamado", { method: "POST", body: JSON.stringify({ texto: "pedido atrasado" }) }), envGitops);
assert.equal(r.status, 200);
assert.deepEqual(chamadasAI.map((c) => [c.temperature, c.top_p, c.seed, c.max_tokens]), [[0.2, 0.9, 7, 25], [0.2, 0.9, 7, 99]]);
r = await worker.fetch(new Request("https://x.test/"), envGitops);
assert.equal((await r.json()).rag_indice, "politicas-2026-12");

// kill switch: flag desligada → 503, o modelo nem é chamado
chamadasAI.length = 0;
const envDesligado = { ...envGitops, FLAG_MULTIAGENTE_ATIVADO: "false" };
r = await worker.fetch(new Request("https://x.test/chamado", { method: "POST", body: JSON.stringify({ texto: "pedido atrasado" }) }), envDesligado);
assert.equal(r.status, 503);
assert.match((await r.json()).acao, /atendimento humano/);
assert.equal(chamadasAI.length, 0);
r = await worker.fetch(new Request("https://x.test/"), envDesligado);
assert.equal((await r.json()).flags.multiagente_ativado, false);
console.log("✓ worker: decodificação e flag multiagente_ativado vindas do gitops");
