// Prova de paridade: a porta JS monta os MESMOS prompts e toma as MESMAS decisões que o agente Python.
//   python cloudflare/build_bundle.py && python cloudflare/test/gerar_esperado.py cloudflare/test/esperado.json
//   node cloudflare/test/paridade.mjs cloudflare/test/esperado.json
import { readFileSync } from "node:fs";
import { criarAgente } from "../src/agente.js";
import bundle from "../src/bundle.js";

const esperado = JSON.parse(readFileSync(process.argv[2], "utf-8"));
const agente = criarAgente(bundle);

let falhas = 0;
for (const caso of esperado) {
  const prompts = [];
  const llm = async (prompt, maxTokens) => {
    prompts.push({ prompt, max_tokens: maxTokens });
    return prompts.length === 1 ? caso.saida_roteador : "  RESPOSTA-FALSA \n";
  };
  const saida = await agente.atender(caso.chamado, llm);
  const erros = [];
  if (JSON.stringify(prompts) !== JSON.stringify(caso.prompts)) erros.push("prompts enviados ao LLM diferem");
  for (const campo of ["categoria", "documento", "resposta"]) {
    if (saida[campo] !== caso[campo]) erros.push(`${campo}: JS=${saida[campo]} PY=${caso[campo]}`);
  }
  if (erros.length) {
    falhas++;
    console.log(`✗ ${caso.chamado.slice(0, 60)}\n    ${erros.join("\n    ")}`);
  }
}
console.log(falhas ? `\n${falhas}/${esperado.length} casos divergem` : `✓ paridade total: ${esperado.length} casos idênticos (prompts, categoria, documento, resposta)`);
process.exit(falhas ? 1 : 0);
