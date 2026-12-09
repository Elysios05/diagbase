// "Tour already seen" is remembered in this browser only (localStorage), one key per account.
// localStorage can be unavailable (private mode, blocked): every access is protected, and in that
// case the tour simply does not open by itself.

const cle = (login: string) => `diagbase.visite.${login}`;

/** True when this account has already seen (or turned off) the tour in this browser. */
export function dejaVue(login: string): boolean {
  try {
    return window.localStorage.getItem(cle(login)) === "vue";
  } catch {
    return true; // cannot remember anything: never open by itself
  }
}

export function marquerVue(login: string, vue: boolean): void {
  try {
    if (vue) window.localStorage.setItem(cle(login), "vue");
    else window.localStorage.removeItem(cle(login));
  } catch {
    // nothing to do: the tour just may show again next time
  }
}

/** Automated browsers (Playwright, Selenium: end-to-end tests, captures) never get the tour by
 *  themselves, so that it cannot hide the screen under test. It can still be started by hand. */
export function navigateurAutomatise(): boolean {
  return typeof navigator !== "undefined" && navigator.webdriver === true;
}
