import {useState} from 'react';

type InstallPrompt = Event & {prompt: () => Promise<unknown>};
let installPrompt: InstallPrompt | null = null;
let installed = false;

addEventListener('beforeinstallprompt', event => {
  event.preventDefault();
  installPrompt = event as InstallPrompt;
});
addEventListener('appinstalled', () => {
  installPrompt = null;
  installed = true;
});

export function isAppInstalled() {
  return installed || matchMedia('(display-mode: standalone)').matches ||
    (navigator as Navigator & {standalone?: boolean}).standalone === true;
}

export function useInstallAction() {
  const [help,setHelp] = useState(false);
  const [busy,setBusy] = useState(false);

  async function install() {
    const prompt = installPrompt;
    if (!prompt) {
      setHelp(value => !value);
      return;
    }

    installPrompt = null;
    setHelp(false);
    setBusy(true);
    try {
      await prompt.prompt();
    } catch {
      setHelp(true);
    } finally {
      setBusy(false);
    }
  }

  const appleMobile = /iphone|ipad|ipod/i.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const instructions = appleMobile
    ? 'در Safari، منوی اشتراک‌گذاری را باز کنید و افزودن به صفحهٔ اصلی (Add to Home Screen) را بزنید.'
    : 'از منوی مرورگر، نصب برنامه (Install app) یا افزودن به صفحهٔ اصلی (Add to Home screen) را انتخاب کنید.';

  return {install,help,busy,instructions};
}
