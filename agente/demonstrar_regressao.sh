#!/usr/bin/env bash
# Evidência do enunciado: um PR com regressão deliberada e o agent gate bloqueando o merge.
#
#   agente/demonstrar_regressao.sh            # cria a branch e o commit com a regressão, localmente
#   agente/demonstrar_regressao.sh --abrir-pr # idem + push + PR (precisa do GitHub CLI: gh auth login)
#
# A regressão: remover do roteador.txt a descrição de fraude_vendedor. O agente deixa de saber
# que essa categoria existe, então só ela despenca; as outras ficam iguais e a MÉDIA quase não se mexe.
# É o caso do enunciado: o gate reprova pela categoria, não pela média.
#
# NÃO faça merge desse PR. Tire o print do check vermelho e feche o PR.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

ARQUIVO="agente/prompts/roteador.txt"
BRANCH="demo-regressao-fraude-vendedor"

[[ -z "$(git status --porcelain)" ]] || { echo "Há alterações não commitadas. Faça commit ou stash antes."; exit 1; }
grep -q '^- fraude_vendedor:' "$ARQUIVO" || { echo "A linha de fraude_vendedor não está em $ARQUIVO (já removida?)."; exit 1; }

git switch -c "$BRANCH"
sed -i '/^- fraude_vendedor:/{N;d}' "$ARQUIVO"   # apaga o item e a linha de continuação dele

echo "Diff da regressão:"
git --no-pager diff --stat
git commit -qam "demo: remove fraude_vendedor do roteador (regressão deliberada, NÃO fazer merge)"

if [[ "${1:-}" == "--abrir-pr" ]]; then
  git push -u origin "$BRANCH"
  gh pr create --base main --head "$BRANCH" \
    --title "DEMO: regressão deliberada em fraude_vendedor (não fazer merge)" \
    --body "Evidência do agent gate: remove a categoria fraude_vendedor do roteador. O gate deve reprovar essa categoria e bloquear o merge."
  echo "PR aberto. Acompanhe o check 'Testes de comportamento + agent gate' na aba Actions."
else
  echo "Commit criado na branch $BRANCH. Para abrir o PR: git push -u origin $BRANCH e crie o PR no GitHub."
fi
