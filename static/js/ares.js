// Doplnění údajů z ARES podle IČO (odběratel i vlastní firma).
(function () {
  const form = document.querySelector("form[data-ares]");
  if (!form) return;
  const p = form.dataset.prefix || "";
  const pole = (n) => form.querySelector(`[name="${p}${n}"]`);
  const zprava = form.querySelector("[data-ares-zprava]");
  form.querySelector("[data-ares-tlacitko]").addEventListener("click", async () => {
    const ico = (pole("ico").value || "").trim();
    if (!ico) { zprava.textContent = "Zadejte IČO."; return; }
    zprava.textContent = "Načítám…";
    try {
      const r = await fetch(`${form.dataset.ares}?ico=${encodeURIComponent(ico)}`, { headers: { Accept: "application/json" } });
      const d = await r.json();
      if (!d.ok) { zprava.textContent = d.chyba; return; }
      for (const k of ["ico", "nazev", "dic", "ulice", "mesto", "psc", "zeme", "zapis"]) {
        const el = pole(k);
        if (el && d[k] !== undefined && d[k] !== "") el.value = d[k];
      }
      const platce = pole("platce_dph");
      if (platce) platce.checked = !!d.platce_dph;
      zprava.textContent = "Načteno z ARES ✔";
    } catch (e) {
      zprava.textContent = "ARES je nedostupný.";
    }
  });
})();
