# Agente na Cloudflare Workers

Porta em JS do `agente/atendimento.py`. Prompts e políticas vêm dos mesmos arquivos do agent gate
(`agente/prompts/`, `agente/politicas/`) via `build_bundle.py`.

```bash
python cloudflare/build_bundle.py                                          # gera src/bundle.js
python cloudflare/test/gerar_esperado.py cloudflare/test/esperado.json     # agente Python com LLM falso
node cloudflare/test/paridade.mjs cloudflare/test/esperado.json            # JS == Python?
node cloudflare/test/worker.test.mjs                                       # rotas HTTP com env.AI falso
cd cloudflare && npx wrangler deploy --env staging                         # (a esteira faz isto)
```

Ambientes: `agente-quantum-stg` (staging) e `agente-quantum-prod` (produção) em `wrangler.toml`.
