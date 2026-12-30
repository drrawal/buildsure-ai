// Runs before first paint so a dark-theme user never sees a white flash.
try {
  const theme = JSON.parse(localStorage.getItem('buildsure-ui') || '{}').state?.theme
  const dark = theme === 'dark' || (theme !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.classList.toggle('dark', dark)
} catch {
  // Storage can be unavailable; the light theme is used.
}
