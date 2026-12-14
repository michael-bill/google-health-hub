(() => {
  const storageKey = "personal-health-language";
  const buttons = document.querySelectorAll("[data-select-language]");
  const browserLanguage = (navigator.languages || [navigator.language])
    .map((locale) => locale.toLowerCase().split("-")[0])
    .find((language) => language === "ru" || language === "en");

  function setLanguage(language) {
    document.documentElement.lang = language;
    for (const button of buttons) {
      button.setAttribute("aria-pressed", String(button.dataset.selectLanguage === language));
    }
    const content = document.querySelector(`main > [lang="${language}"]`);
    document.title = content.dataset.title;
    document.querySelector('meta[name="description"]').content = content.dataset.description;
  }

  let savedLanguage;
  try {
    savedLanguage = localStorage.getItem(storageKey);
  } catch {
    // The language switch still works when storage is disabled.
  }
  setLanguage(["ru", "en"].includes(savedLanguage) ? savedLanguage : (browserLanguage || "en"));

  for (const button of buttons) {
    button.addEventListener("click", () => {
      const language = button.dataset.selectLanguage;
      setLanguage(language);
      try {
        localStorage.setItem(storageKey, language);
      } catch {
        // Keep the selected language for the current page.
      }
    });
  }
})();
