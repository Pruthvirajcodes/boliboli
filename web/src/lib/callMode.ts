// The visitor's last choice of test or real calls, kept in this browser only.
const KEY = "boliboli:real-calls";

export function rememberedMode() {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function rememberMode(real: boolean) {
  try {
    localStorage.setItem(KEY, real ? "1" : "0");
  } catch {
    // Storage blocked: the choice lasts for this visit.
  }
}
