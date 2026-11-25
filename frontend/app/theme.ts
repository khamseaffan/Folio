// The theme choice lives in the browser only. Light is the default for anyone who has not chosen.
export type ThemeChoice = "light" | "dark" | "system";

export const THEME_KEY = "folio-theme";

export function parseTheme(raw: string | null): ThemeChoice {
  return raw === "dark" || raw === "system" ? raw : "light";
}

export function resolveTheme(choice: ThemeChoice, systemDark: boolean): "light" | "dark" {
  if (choice === "system") return systemDark ? "dark" : "light";
  return choice;
}

export function readTheme(): ThemeChoice {
  try {
    return parseTheme(window.localStorage.getItem(THEME_KEY));
  } catch {
    return "light";
  }
}

export function applyTheme(choice: ThemeChoice): void {
  const dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = resolveTheme(choice, dark);
}

export function saveTheme(choice: ThemeChoice): void {
  try {
    window.localStorage.setItem(THEME_KEY, choice);
  } catch {
    // The choice still applies for this visit.
  }
  applyTheme(choice);
}
