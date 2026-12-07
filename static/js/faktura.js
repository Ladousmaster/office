// Formulář faktury: přidávání/odebírání položek a živý přepočet (zobrazení; závazný výpočet dělá server).
(function () {
  const form = document.getElementById("faktura");
  if (!form) return;
  const platce = form.dataset.platce === "1";
  const telo = document.getElementById("polozky");
  const sablona = document.getElementById("prazdna");
  const celkemForm = form.querySelector('input[name="pol-TOTAL_FORMS"]');
  const prenesena = form.querySelector('input[name="prenesena_dph"]');
  const fmt = (n) => n.toLocaleString("cs-CZ", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const num = (el) => parseFloat((el && el.value || "0").replace(",", ".")) || 0;
  const r2 = (n) => Math.round((n + Number.EPSILON) * 100) / 100;

  function prepocet() {
    const rozpis = {};
    telo.querySelectorAll("tr.polozka").forEach((tr) => {
      const smaz = tr.querySelector('input[name$="-DELETE"]');
      tr.classList.toggle("smazana", !!(smaz && smaz.checked));
      const m = num(tr.querySelector('input[name$="-mnozstvi"]'));
      const c = num(tr.querySelector('input[name$="-cena_mj"]'));
      const z = r2(m * c);
      tr.querySelector(".zaklad").textContent = fmt(z);
      if (smaz && smaz.checked) return;
      const s = platce ? num(tr.querySelector('[name$="-sazba_dph"]')) : 0;
      rozpis[s] = (rozpis[s] || 0) + z;
    });
    let bez = 0, dph = 0, html = "";
    Object.keys(rozpis).map(Number).sort((a, b) => b - a).forEach((s) => {
      const z = r2(rozpis[s]);
      const d = platce && !(prenesena && prenesena.checked) ? r2(z * s / 100) : 0;
      bez += z; dph += d;
      if (platce) html += `<div><span>Základ ${s} %</span><span>${fmt(z)}</span></div><div><span>DPH ${s} %</span><span>${prenesena && prenesena.checked ? "—" : fmt(d)}</span></div>`;
    });
    if (!platce) html += `<div><span>Celkem</span><span>${fmt(bez)}</span></div>`;
    html += `<div class="celkem"><span>K úhradě</span><span>${fmt(r2(bez + dph))} Kč</span></div>`;
    document.getElementById("souhrn").innerHTML = html;
  }

  document.getElementById("pridat").addEventListener("click", () => {
    const i = parseInt(celkemForm.value, 10);
    const html = sablona.innerHTML.replace(/__prefix__/g, i);
    telo.insertAdjacentHTML("beforeend", html);
    celkemForm.value = i + 1;
    const novy = telo.lastElementChild;
    const mn = novy.querySelector('input[name$="-mnozstvi"]');
    if (mn && !mn.value) mn.value = "1";
    novy.querySelector("textarea").focus();
    prepocet();
  });

  telo.addEventListener("click", (e) => {
    if (!e.target.classList.contains("odebrat")) return;
    const radky = telo.querySelectorAll("tr.polozka");
    if (radky.length <= 1) return;
    const tr = e.target.closest("tr");
    // nová (neuložená) položka: vrátit výchozí hodnoty → Django ji jako nezměněnou přeskočí
    tr.querySelectorAll("input, textarea").forEach((el) => { if (el.type !== "hidden") el.value = el.defaultValue; });
    tr.querySelectorAll("select").forEach((el) => { [...el.options].forEach((o) => { o.selected = o.defaultSelected; }); });
    tr.hidden = true;
    prepocet();
  });

  // automatické zvětšování popisu
  telo.addEventListener("input", (e) => {
    if (e.target.tagName === "TEXTAREA") { e.target.style.height = "auto"; e.target.style.height = e.target.scrollHeight + "px"; }
    prepocet();
  });
  form.addEventListener("change", prepocet);
  prepocet();
})();
