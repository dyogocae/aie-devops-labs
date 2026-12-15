// Porta fiel de agente/atendimento.py (roteador → RAG por palavras → especialista).
// Lógica pura: o LLM entra por parâmetro, o que permite testar a paridade com o Python sem rede.

export const CATEGORIAS = [
  "entrega",
  "divergente_defeito",
  "fraude_vendedor",
  "falsificado",
  "artigo_proibido",
  "devolucao_ressarcimento",
];

const STOPWORDS = new Set(
  "a o e de da do das dos em no na nos nas um uma para por com que se eu me meu minha ja ou".split(" "),
);

export function normalizar(texto) {
  const limpo = texto.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "");
  return new Set((limpo.match(/[a-z0-9]+/g) || []).filter((p) => p.length > 2 && !STOPWORDS.has(p)));
}

function intersecao(a, b) {
  let n = 0;
  for (const x of a) if (b.has(x)) n++;
  return n;
}

export function preencher(template, variaveis) {
  let saida = template;
  for (const [chave, valor] of Object.entries(variaveis)) {
    saida = saida.split(`{{${chave}}}`).join(valor); // replace-all, como str.replace do Python
  }
  return saida;
}

export function criarAgente(bundle) {
  const nomes = Object.keys(bundle.politicas).sort();
  const palavrasPolitica = Object.fromEntries(nomes.map((n) => [n, normalizar(bundle.politicas[n])]));

  function recuperar(chamado, categoria) {
    const palavras = normalizar(chamado);
    let melhor = null;
    let melhorPontos = -1;
    for (const doc of nomes) {
      const bonus = doc === `${categoria}.md` ? 3 : 0;
      const pontos = intersecao(palavras, palavrasPolitica[doc]) + bonus;
      if (pontos > melhorPontos) {
        melhor = doc;
        melhorPontos = pontos; // empate: fica o primeiro, como max() do Python
      }
    }
    return { documento: melhor, texto: bundle.politicas[melhor] };
  }

  function extrairCategoria(saida) {
    const achado = /"categoria"\s*:\s*"([a-z_]+)"/.exec(saida);
    const categoria = achado ? achado[1] : "";
    return CATEGORIAS.includes(categoria) ? categoria : "indefinida";
  }

  // llm(prompt, maxTokens) -> Promise<string>
  async function atender(chamado, llm, meta = {}) {
    const promptRoteador = preencher(bundle.prompts.roteador, { chamado });
    const categoria = extrairCategoria(await llm(promptRoteador, meta.maxTokensRoteador ?? 30));
    const trecho = recuperar(chamado, categoria);
    const promptEspecialista = preencher(bundle.prompts.especialista, {
      categoria,
      documento: trecho.documento,
      contexto: trecho.texto,
      chamado,
    });
    const resposta = await llm(promptEspecialista, meta.maxTokensEspecialista ?? 160);
    return {
      categoria,
      documento: trecho.documento,
      resposta: resposta.trim(),
      prompt_versao: meta.promptVersao ?? "arquivo",
      modelo: meta.modelo ?? "desconhecido",
    };
  }

  return { atender, recuperar, extrairCategoria };
}
