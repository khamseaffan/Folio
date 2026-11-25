import { THEME_KEY } from "./theme";

// Runs in the head before first paint. It repeats parseTheme and resolveTheme in plain
// script form, because it cannot import. Anything unreadable falls back to light.
export const THEME_SCRIPT = `(function(){var t="light";try{var v=localStorage.getItem(${JSON.stringify(THEME_KEY)});if(v==="dark"||v==="system")t=v;if(t==="system")t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}catch(e){}document.documentElement.dataset.theme=t})();`;
