import { useEffect, useState } from 'react'
import { MoonIcon, SunIcon } from './Icons'

type Theme = 'dark' | 'light'

function readTheme(): Theme {
  return document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark'
}

/** Switches between Monsoon Night (dark) and Chart Sheet (light). Saves the choice in localStorage. */
export default function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(readTheme)

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    try {
      localStorage.setItem('tg-theme', theme)
    } catch {
      /* private mode: the theme still applies for this visit */
    }
  }, [theme])

  const next: Theme = theme === 'dark' ? 'light' : 'dark'
  const nextName = next === 'light' ? 'Chart Sheet, light theme' : 'Monsoon Night, dark theme'

  return (
    <button type="button" className="theme-toggle" onClick={() => setTheme(next)} aria-label={`Switch to ${nextName}`} title={`Switch to ${nextName}`}>
      {theme === 'dark' ? <MoonIcon size={15} /> : <SunIcon size={15} />}
      <span>{theme === 'dark' ? 'Monsoon Night' : 'Chart Sheet'}</span>
    </button>
  )
}
