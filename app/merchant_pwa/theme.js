// Couleurs de la boutique, calculées par le serveur : les mêmes que sur la page publique.
const DEFAULT = {brand:'#1d1a17', on_brand:'#ffffff', deep:'#1d1a17', tint:'#f1efec'};
export function applyTheme(theme) {
  const colors = {...DEFAULT, ...theme};
  // Un attribut style serait bloqué par la politique de sécurité ; setProperty ne l'est pas.
  for (const [key, value] of Object.entries(colors)) document.documentElement.style.setProperty(`--${key.replace('_', '-')}`, value);
  document.querySelector('meta[name=theme-color]')?.setAttribute('content', colors.deep);
}
