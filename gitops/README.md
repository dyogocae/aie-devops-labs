# GitOps do agente de atendimento

O que está no ar é o que o Git declara. Mudar produção = abrir um PR.

```
gitops/
├── staging/agents.yaml     estado desejado em STAGING (candidato: acompanha o HEAD)
├── prod/agents.yaml        estado desejado em PRODUÇÃO (versões fixadas em tags)
├── aplicar.py              valida os dois arquivos e os transforma no deploy (bundle + variáveis do Worker)
├── apps/ base/ overlays/   laboratório da Aula 3 (Kubernetes + Argo CD, kind) — não faz parte do deploy na Cloudflare
└── politicas/verificar.py  políticas do laboratório Kubernetes
```

## O que cada `agents.yaml` versiona
| Campo | O que controla |
|---|---|
| `modelo` | modelo do Workers AI, com versão explícita (`@cf/...`), nunca `latest` |
| `decodificacao` | `temperature`, `top_p`, `seed` |
| `subagentes.roteador` / `.especialista` | versão do prompt (ref do Git: `HEAD` ou tag) e `max_tokens` de cada sub-agente |
| `conhecimento.politicas_ref` | versão da base de políticas do RAG (ref do Git) |
| `flags.multiagente_ativado` | kill switch: `false` faz o Worker responder 503 e o chamado vai para um humano |

## Fluxo
1. **PR de melhoria** (prompt, política, código) → agent gate → merge. O deploy leva o HEAD para **staging** e roda o smoke do golden.
2. **Promover**: com staging validado, crie a tag e abra um PR em `prod/agents.yaml`:
   ```bash
   git tag prompts-v2 <commit validado> && git push origin prompts-v2
   # PR: prod/agents.yaml → prompt_ref: prompts-v2
   ```
   O check do PR (`aplicar.py validar`) confere estrutura, existência das tags, segredos, flags e o perfil de decodificação que o gate valida. O merge dispara o deploy de produção, que termina conferindo se o que está no ar é o que o arquivo declara.
3. **Rollback**: PR (ou `git revert`) devolvendo o ref anterior. Em emergência, rode o workflow manualmente com `pular_staging`.
4. **Desligar o multiagente**: PR com `multiagente_ativado: false`.

## Regras (aplicar.py)
- Produção só aceita tags (imutável e auditável); `HEAD` só vale em staging.
- Decodificação e `max_tokens` de produção precisam ser os que o agent gate valida; em staging, desvio vira aviso (dá para experimentar), mas para promover é preciso mudar o gate junto.
- Chave com nome de segredo (`*_KEY`, `*_TOKEN`, ...) em qualquer lugar do arquivo reprova.
- Flags são booleanas; `multiagente_ativado` é obrigatória.

Teste local: `python gitops/aplicar.py validar` e `python gitops/aplicar.py preparar staging`.
