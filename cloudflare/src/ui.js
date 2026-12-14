// Front de consumo do agente: página única servida pelo próprio Worker em GET /ui.
// Sem dependências externas; o CSP (index.js) só permite o script e o estilo desta página.

export const PAGINA = `<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Atendimento · Quantum Commerce</title>
<style nonce="__NONCE__">
  :root { color-scheme: light dark; --fundo:#f6f7f9; --card:#fff; --texto:#15181d; --suave:#5b6470; --borda:#d9dee5; --marca:#0b5fff; --marca-texto:#fff; --ok:#0a7d3b; --erro:#b42318; }
  @media (prefers-color-scheme: dark) { :root { --fundo:#0f1216; --card:#181c22; --texto:#e8ebef; --suave:#98a2b0; --borda:#2c333c; --marca:#4c8dff; --marca-texto:#0b1220; --ok:#4cc38a; --erro:#ff7b72; } }
  * { box-sizing: border-box; }
  body { margin:0; font:16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; background:var(--fundo); color:var(--texto); }
  main { max-width: 720px; margin: 0 auto; padding: 24px 16px 48px; }
  h1 { font-size: 1.4rem; margin: 0 0 4px; }
  .sub { color: var(--suave); margin: 0 0 20px; font-size: .95rem; }
  .card { background: var(--card); border: 1px solid var(--borda); border-radius: 12px; padding: 16px; margin-bottom: 16px; }
  label { display:block; font-weight:600; margin-bottom:6px; }
  textarea { width:100%; min-height:120px; padding:10px; font:inherit; color:inherit; background:transparent; border:1px solid var(--borda); border-radius:8px; resize:vertical; }
  textarea:focus-visible, button:focus-visible { outline: 3px solid var(--marca); outline-offset: 2px; }
  .linha { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-top:10px; }
  button { font:inherit; border-radius:8px; border:1px solid var(--borda); background:transparent; color:inherit; padding:8px 12px; cursor:pointer; }
  button.principal { background:var(--marca); color:var(--marca-texto); border-color:var(--marca); font-weight:600; }
  button:disabled { opacity:.6; cursor:progress; }
  .contador { margin-left:auto; color:var(--suave); font-size:.85rem; }
  .exemplos { color:var(--suave); font-size:.9rem; margin-top:12px; }
  .selo { display:inline-block; padding:2px 10px; border-radius:999px; background:var(--marca); color:var(--marca-texto); font-weight:600; font-size:.85rem; }
  dl { display:grid; grid-template-columns:max-content 1fr; gap:4px 12px; margin:12px 0 0; font-size:.9rem; color:var(--suave); }
  dd { margin:0; color:var(--texto); overflow-wrap:anywhere; }
  .resposta { white-space:pre-wrap; margin:12px 0 0; }
  .erro { color:var(--erro); font-weight:600; }
  footer { color:var(--suave); font-size:.85rem; }
  [hidden] { display:none !important; }
</style>
</head>
<body>
<main>
  <h1>Atendimento · Quantum Commerce</h1>
  <p class="sub">Descreva o problema do cliente. O agente classifica o chamado, consulta a política vigente e responde.</p>

  <form class="card" id="form">
    <label for="texto">Chamado do cliente</label>
    <textarea id="texto" maxlength="2000" required placeholder="Ex.: Meu pedido está atrasado há 6 dias úteis e não tenho rastreio"></textarea>
    <div class="linha">
      <button class="principal" id="enviar" type="submit">Enviar chamado</button>
      <span class="contador" id="contador" aria-live="polite">0 / 2000</span>
    </div>
    <div class="exemplos">Exemplos:
      <span class="linha" id="exemplos"></span>
    </div>
  </form>

  <section class="card" id="resultado" aria-live="polite" hidden>
    <span class="selo" id="categoria"></span>
    <p class="resposta" id="resposta"></p>
    <dl>
      <dt>Política consultada</dt><dd id="documento"></dd>
      <dt>Ambiente</dt><dd id="ambiente"></dd>
      <dt>Versão do prompt</dt><dd id="versao"></dd>
      <dt>Modelo</dt><dd id="modelo"></dd>
    </dl>
  </section>
  <p class="erro" id="erro" role="alert" hidden></p>
  <footer>Projeto integrador FIAP · MBA AI Engineering · Deploy and CI/CD</footer>
</main>
<script nonce="__NONCE__">
  const EXEMPLOS = [
    ["Entrega", "Meu pedido está atrasado há 6 dias úteis e o rastreio não atualiza"],
    ["Produto com defeito", "Recebi uma cafeteira que não liga, o que preciso fazer para trocar?"],
    ["Golpe do vendedor", "O vendedor pediu para pagar por fora da plataforma e depois sumiu"],
    ["Suspeita de falsificação", "Acho que o tênis que recebi é réplica, a etiqueta está diferente"],
    ["Reembolso", "Quero devolver o produto e receber meu dinheiro de volta"],
  ];
  const $ = (id) => document.getElementById(id);
  const texto = $("texto"), enviar = $("enviar"), erro = $("erro"), resultado = $("resultado");

  for (const [rotulo, frase] of EXEMPLOS) {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = rotulo;
    b.addEventListener("click", () => { texto.value = frase; atualizarContador(); texto.focus(); });
    $("exemplos").appendChild(b);
  }
  function atualizarContador() { $("contador").textContent = texto.value.length + " / 2000"; }
  texto.addEventListener("input", atualizarContador);

  const MENSAGENS = { 400: "Descreva o chamado antes de enviar.", 413: "Texto longo demais (máximo de 2000 caracteres).", 502: "O modelo não respondeu agora. Tente de novo em instantes." };

  $("form").addEventListener("submit", async (evento) => {
    evento.preventDefault();
    erro.hidden = true; resultado.hidden = true; enviar.disabled = true; enviar.textContent = "Consultando o agente…";
    try {
      const r = await fetch("/chamado", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ texto: texto.value }) });
      const dados = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(MENSAGENS[r.status] || dados.erro || "Erro inesperado (" + r.status + ").");
      $("categoria").textContent = dados.categoria;
      $("resposta").textContent = dados.resposta;
      $("documento").textContent = dados.documento;
      $("versao").textContent = dados.prompt_versao;
      $("modelo").textContent = dados.modelo;
      resultado.hidden = false;
    } catch (e) {
      erro.textContent = e.message; erro.hidden = false;
    } finally {
      enviar.disabled = false; enviar.textContent = "Enviar chamado";
    }
  });

  fetch("/").then((r) => r.json()).then((s) => { $("ambiente").textContent = s.ambiente; }).catch(() => {});
</script>
</body>
</html>
`;
