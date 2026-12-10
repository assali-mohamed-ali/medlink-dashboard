## Description

<!-- Development PRs target master. Promotion PRs follow master → staging → prod. -->

<!-- Ce que change la PR, pourquoi, et le ticket YouTrack (MLink-xx) -->

## Type de changement

- [ ] feat
- [ ] fix
- [ ] chore/docs/refacto
- [ ] security fix

## Utilisation de l'IA

<!-- Cochez exactement une des deux premières cases. La troisième est obligatoire si l'IA a été utilisée, et seul l'humain la coche. -->

- [ ] Cette PR n'utilise pas d'outils d'IA générative.
- [ ] J'ai utilisé des outils d'IA générative pour contribuer à cette PR.
- [ ] Je confirme avoir relu, compris et validé les modifications proposées par l'IA.

## Checklist

- [ ] Tests ajoutés ou mis à jour : un test par réponse de l'API, rôle autorisé et rôle refusé pour une page protégée
- [ ] `npm test`, `npm run lint` et `npm run build` OK en local
- [ ] Parcours touchés vérifiés à la main (`docs/MANUAL-TESTING.md`)
- [ ] Aucun secret, jeton, mot de passe ou code journalisé ou stocké dans le navigateur
- [ ] Aucune ressource tierce (script, style, police, image) : la CSP reste `'self'`
- [ ] `docs/ONBOARDING.md` mis à jour si une règle, un dossier ou un parcours change
- [ ] Fichiers partagés (`app/routes.tsx`, `shared/**`, `features/auth/**`, `spaces/**`) annoncés sur le ticket

## Preuves

<!-- Sortie des tests, captures d'écran, lien vers le run CI -->
