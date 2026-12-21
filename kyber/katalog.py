"""
Katalog bezpečnostních opatření – vyhláška č. 410/2025 Sb. (režim nižších povinností).

Texty jsou zkrácené parafráze jednotlivých písmen vyhlášky, aby se vešly do přehledu.
Závazné je znění ve Sbírce: https://www.e-sbirka.cz/sb/2025/410?zalozka=text

Položka: (kód, paragraf, text, povinné minimum, výchozí priorita 1–4, organizační/technické)
"Povinné minimum" = § 3 odst. 1 písm. b): vždy se zavádí § 3 odst. 2–6, § 4–6 a § 10
(u ostatních lze opatření nezavést, ale jen s odůvodněním – princip přiměřenosti).
"""

ZNENI_URL = "https://www.e-sbirka.cz/sb/2025/410?zalozka=text"
VERZE_KATALOGU = "410/2025 v1"

OBLASTI = {
    "3": "Systém zajišťování minimální kybernetické bezpečnosti",
    "4": "Požadavky na vrcholné vedení",
    "5": "Bezpečnost lidských zdrojů",
    "6": "Kontinuita činností",
    "7": "Řízení přístupu a fyzická bezpečnost",
    "8": "Identity a autentizace",
    "9": "Detekce událostí a záznamy",
    "10": "Řešení kybernetických bezpečnostních incidentů",
    "11": "Bezpečnost komunikačních sítí",
    "12": "Aplikační bezpečnost",
    "13": "Kryptografie a bezpečná komunikace",
    "14": "Významnost dopadu incidentu",
}

O, T = "org", "tech"

POLOZKY = [
    # § 3
    ("§3/1a", "3", "Zavést a provádět bezpečnostní opatření přiměřená bezpečnostním potřebám (princip přiměřenosti).", False, 2, O),
    ("§3/2a", "3", "Vést přehled bezpečnostních opatření (příloha č. 1): zavedená s popisem, plánovaná s termínem, prioritou a odpovědnou osobou, nezavedená s odůvodněním.", True, 1, O),
    ("§3/2b", "3", "Přehled aktualizovat a dokumentovat alespoň 1× ročně, včetně vyhodnocení účinnosti opatření.", True, 1, O),
    ("§3/2c", "3", "Přehledy a jejich aktualizace uchovávat alespoň 4 roky.", True, 2, O),
    ("§3/3a", "3", "Stanovit bezpečnostní politiku a bezpečnostní dokumentaci k opatřením.", True, 1, O),
    ("§3/3b", "3", "Pravidla a postupy pravidelně přezkoumávat a aktualizovat.", True, 2, O),
    ("§3/3c", "3", "Vynucovat dodržování pravidel a postupů.", True, 2, O),
    ("§3/4", "3", "Stanovit pravidla pro používání technických aktiv a manipulaci s nimi.", True, 2, O),
    ("§3/5", "3", "Ve smlouvách s dodavateli zohlednit jejich rizika a úroveň bezpečnosti a zajistit požadavky z přílohy č. 2.", True, 2, O),
    ("§3/6", "3", "Stanovit a vymáhat bezpečnostní požadavky na pořízení, vývoj a údržbu technických aktiv.", True, 3, O),
    # § 4
    ("§4a", "4", "Určit osobu pověřenou kybernetickou bezpečností a dát jí potřebné pravomoci; osoba bez zbytečného odkladu absolvuje odborné školení nebo prokáže odbornou znalost.", True, 1, O),
    ("§4b", "4", "Vrcholné vedení prokazatelně absolvuje školení podle § 5 odst. 2 písm. a).", True, 1, O),
    ("§4c", "4", "Zajistit zdroje potřebné pro kybernetickou bezpečnost v souladu s přehledem opatření.", True, 2, O),
    ("§4d", "4", "Vedení se prokazatelně seznamuje se stavem plnění opatření v přehledu.", True, 2, O),
    ("§4e", "4", "Prosazovat neustálé zlepšování a podporovat pověřenou osobu.", True, 3, O),
    ("§4f", "4", "Stanovit prioritu obnovy primárních aktiv (služeb a informací).", True, 1, O),
    # § 5
    ("§5/1a", "5", "Stanovit politiku bezpečného chování uživatelů s tématy z přílohy č. 3.", True, 2, O),
    ("§5/1b", "5", "Stanovit pravidla rozvoje bezpečnostního povědomí, včetně pravidel pro hesla.", True, 2, O),
    ("§5/1c", "5", "Kontrolovat dodržování bezpečnostní politiky.", True, 3, O),
    ("§5/1d", "5", "Stanovit postup při porušení bezpečnostní politiky.", True, 3, O),
    ("§5/2a", "5", "Vstupní a pravidelná školení vrcholného vedení o jeho povinnostech.", True, 1, O),
    ("§5/2b", "5", "Vstupní školení kybernetické bezpečnosti pro uživatele.", True, 2, O),
    ("§5/2c", "5", "Pravidelná školení kybernetické bezpečnosti.", True, 2, O),
    ("§5/2d", "5", "Odborná teoretická i praktická školení administrátorů a pověřené osoby.", True, 2, O),
    ("§5/3", "5", "Vést přehled provedených školení a seznamy proškolených osob.", True, 2, O),
    # § 6
    ("§6a", "6", "Stanovit prioritu technických aktiv a pořadí a postupy jejich obnovy podle priority primárních aktiv.", True, 1, O),
    ("§6b", "6", "Určit konkrétní osoby odpovědné za kontinuitu a obnovu.", True, 2, O),
    ("§6c", "6", "Pravidelně zálohovat informace, data, konfigurace a nastavení.", True, 1, T),
    # § 7
    ("§7/1a", "7", "Přístupová práva jen v nezbytném rozsahu, jedinečný identifikátor účtu, oddělené uživatelské a administrátorské účty.", False, 1, T),
    ("§7/1b", "7", "Řídit identifikátory, přístupová práva a oprávnění účtů technických aktiv.", False, 2, T),
    ("§7/1c", "7", "Opatření pro bezpečné používání mobilních a obdobných zařízení.", False, 3, T),
    ("§7/1d", "7", "Pravidelně přezkoumávat nastavení všech přístupových práv.", False, 2, O),
    ("§7/1e", "7", "Bezodkladně odebrat nebo změnit práva při změně pozice nebo zařazení.", False, 2, O),
    ("§7/1f", "7", "Po skončení smluvního vztahu bezodkladně deaktivovat účet a odebrat práva.", False, 1, O),
    ("§7/2", "7", "Fyzická bezpečnost aktiv – zabránit neoprávněnému přístupu, poškození a odcizení (serverovny, PoP, technologické skříně).", False, 2, T),
    # § 8
    ("§8/1a", "8", "Nástroj pro přihlašování omezuje počet neúspěšných pokusů o přihlášení.", False, 2, T),
    ("§8/1b", "8", "Po stanovené době nečinnosti vyžadovat opětovné ověření identity.", False, 3, T),
    ("§8/1c", "8", "Odolnost uložených a přenášených autentizačních údajů.", False, 2, T),
    ("§8/1d", "8", "Řízení práv pro čtení a zápis a jejich změn.", False, 3, T),
    ("§8/2", "8", "Vícefaktorová autentizace (alespoň dva typy faktorů) nebo kontinuální autentizace (zero trust).", False, 1, T),
    ("§8/3", "8", "Do zavedení MFA používat autentizaci kryptografickými klíči nebo certifikáty.", False, 1, T),
    ("§8/4a", "8", "Minimální délka hesla: 12 znaků uživatelé, 17 administrátoři, 22 technická aktiva (servisní účty).", False, 1, T),
    ("§8/4b", "8", "Výchozí hesla technických aktiv bezodkladně změnit na náhodný řetězec (velká a malá písmena, číslice, speciální znaky).", False, 1, T),
    ("§8/4c", "8", "Nebránit použití malých a velkých písmen, číslic a speciálních znaků.", False, 4, T),
    ("§8/4d", "8", "Vyžadovat změnu hesla alespoň jednou za 18 měsíců.", False, 3, T),
    ("§8/4e", "8", "Zakázat jednoduchá a častá hesla, opakující se znaky, osobní údaje a opakování 12 předchozích hesel.", False, 3, T),
    ("§8/5a", "8", "Důvěrnost při vytváření výchozích autentizačních údajů a obnově přístupu.", False, 3, O),
    ("§8/5b", "8", "Výchozí nebo obnovovací heslo změnit po prvním použití.", False, 3, T),
    ("§8/5c", "8", "Heslo nebo identifikátor pro obnovu zneplatnit nejpozději do 24 hodin od vytvoření.", False, 3, T),
    ("§8/5d", "8", "Při důvodném podezření na kompromitaci heslo bezodkladně změnit.", False, 2, O),
    ("§8/5e", "8", "Zabezpečit nouzové (obnovovací) administrátorské účty a používat je jen v nezbytných případech.", False, 2, T),
    # § 9
    ("§9/1a", "9", "Na perimetru sítě ověřovat a kontrolovat data a blokovat nežádoucí komunikaci.", False, 1, T),
    ("§9/1b", "9", "Nepřetržitá automatická ochrana serverů a koncových stanic před škodlivým kódem.", False, 1, T),
    ("§9/1c", "9", "Řídit automatické spouštění obsahu, zejména z vyměnitelných médií.", False, 3, T),
    ("§9/1d", "9", "Průběžně vyhodnocovat detekované události a včas varovat odpovědné osoby.", False, 2, T),
    ("§9/1e", "9", "Pravidelně a bezodkladně aktualizovat ochranné a detekční nástroje a jejich pravidla.", False, 2, T),
    ("§9/2a", "9", "Zaznamenávat bezpečnostní a relevantní provozní události podle bezpečnostních potřeb.", False, 2, T),
    ("§9/2b", "9", "Záznam obsahuje datum a čas (s časovým pásmem), typ činnosti, aktivum, účet a úspěch/neúspěch.", False, 3, T),
    ("§9/3", "9", "Záznamy uchovávat po dobu stanovenou podle bezpečnostních potřeb.", False, 3, O),
    # § 10
    ("§10a", "10", "Uživatelé, administrátoři a další osoby hlásí neobvyklé chování technických aktiv a podezření na zranitelnosti.", True, 2, O),
    ("§10b", "10", "Metodika posuzování událostí a incidentů včetně významnosti dopadu podle § 14.", True, 1, O),
    ("§10c", "10", "Zajistit detekci kybernetických bezpečnostních událostí.", True, 2, T),
    ("§10d", "10", "Posuzovat události a incidenty podle metodiky.", True, 2, O),
    ("§10e", "10", "Hlásit incidenty s významným dopadem podle § 15 zákona (Portál NÚKIB).", True, 1, O),
    ("§10f", "10", "Zpracovat závěrečnou zprávu o vyřešení incidentu s významným dopadem podle § 16 zákona.", True, 2, O),
    # § 11
    ("§11a", "11", "Segmentovat komunikační síť, včetně oddělení provozního a zálohovacího prostředí.", False, 2, T),
    ("§11b", "11", "Komunikaci na perimetru omezit na nezbytnou pro poskytování regulované služby.", False, 2, T),
    ("§11c", "11", "Používat aktuálně odolné a bezpečné komunikační protokoly (žádný telnet, HTTP, SNMPv1/2 apod.).", False, 2, T),
    ("§11d", "11", "Vzdálené připojení a správa: jen nezbytně nutné, zajištěná důvěrnost a integrita, přehled uživatelů a administrátorů, kteří je využívají.", False, 1, T),
    # § 12
    ("§12a", "12", "Bezodkladně aplikovat schválené bezpečnostní aktualizace technických aktiv.", False, 1, T),
    ("§12b", "12", "Aktiva bez podpory výrobce: evidence, kompenzační opatření, omezení komunikace na nezbytnou.", False, 2, T),
    ("§12c", "12", "Pravidelně skenovat zranitelnosti relevantních aktiv a podle výsledků přijmout opatření.", False, 2, T),
    # § 13
    ("§13/1a", "13", "Používat aktuálně odolné kryptografické algoritmy.", False, 2, T),
    ("§13/1b", "13", "Prosazovat bezpečné nakládání s kryptografickými prostředky (klíče, certifikáty).", False, 3, O),
    ("§13/1c", "13", "Zohledňovat doporučení a metodiky NÚKIB ke kryptografickým algoritmům.", False, 4, O),
    ("§13/2a", "13", "Bezpečná hlasová, audiovizuální a textová komunikace včetně e-mailu.", False, 3, T),
    ("§13/2b", "13", "Bezpečná nouzová komunikace v rámci organizace.", False, 2, O),
    # § 14
    ("§14/1a", "14", "Stanovit únosnou míru újmy (finanční ztráta, výpadek služby, počet zasažených zákazníků, reputace) – podklad pro posouzení významnosti incidentu.", True, 1, O),
]

# Příloha č. 2 – minimální náležitosti smlouvy s dodavatelem.
# Uvedeny jsou body z výkladových materiálů NÚKIB; úplný výčet ověřte v příloze č. 2 ve Sbírce.
PRILOHA_2 = [
    "ustanovení o zajištění bezpečnosti informací",
    "povinnost dodavatele dodržovat pravidla pro dodavatele stanovená poskytovatelem",
    "postup při kybernetických bezpečnostních incidentech souvisejících s plněním smlouvy",
    "řízení změn",
    "sankce za porušení smlouvy",
]

# Příloha č. 3 – doporučená témata rozvoje bezpečnostního povědomí (výběr; úplný výčet ve Sbírce).
PRILOHA_3 = [
    "škodlivé programy a jejich projevy",
    "online identita, digitální stopa a její minimalizace",
    "aktuální hrozby v kybernetické bezpečnosti",
    "pravidla pro tvorbu a používání hesel",
    "phishing a sociální inženýrství",
    "hlášení podezřelých událostí",
]

# Vzorová rizika pro poskytovatele služeb elektronických komunikací (ISP).
# (název, aktivum, hrozba, zranitelnost, dopad, pravděpodobnost, návrh, související opatření)
VZOROVA_RIZIKA_ISP = [
    ("Kompromitace administrátorského účtu síťových prvků", "Routery, switche, AP (správa)",
     "Útočník získá heslo administrátora", "Sdílená nebo slabá hesla, chybí MFA",
     4, 3, "Osobní účty administrátorů, MFA nebo klíče na správu, hesla ≥ 17 znaků, správa jen z management VLAN/VPN.",
     ["§8/2", "§8/3", "§8/4a", "§7/1a", "§11d"]),
    ("Ransomware na serverech (CRM, NMS, fakturace)", "Servery na Proxmoxu",
     "Šifrování dat škodlivým kódem", "Chybějící offline/immutable zálohy, neaktualizované systémy",
     4, 2, "Zálohy oddělené od provozního prostředí (offline nebo immutable), test obnovy, bezodkladné aktualizace.",
     ["§6c", "§11a", "§12a", "§9/1b"]),
    ("DDoS útok na páteř nebo zákazníky", "Páteřní konektivita, upstream",
     "Přetížení linek", "Chybí ochrana u upstreamu, RTBH/flowspec",
     3, 3, "Domluvit s upstreamem RTBH/scrubbing, monitoring toků, postup při útoku.",
     ["§9/1a", "§9/1d", "§10d"]),
    ("Výpadek napájení PoP / vysílače", "PoP, technologické skříně",
     "Výpadek elektřiny, porucha UPS", "Nedostatečná kapacita UPS, chybí monitoring baterií",
     3, 3, "Monitoring UPS a baterií, plán obnovy podle priority lokalit.",
     ["§4f", "§6a", "§7/2"]),
    ("Chyba konfigurace při změně v síti", "Páteřní a přístupové prvky",
     "Lidská chyba", "Chybí zálohy konfigurací a postup pro změny",
     3, 3, "Automatické zálohy konfigurací, postup změn s možností návratu.",
     ["§6c", "§3/4"]),
    ("Nedostupnost klíčové osoby nebo externího správce", "Znalosti a přístupy",
     "Nemoc, odchod, nedostupnost", "Znalosti v hlavě jedné osoby, nezdokumentované přístupy",
     3, 2, "Dokumentace sítě a přístupů, zástup, nouzové účty v trezoru.",
     ["§6b", "§8/5e"]),
    ("Vzdálený přístup dodavatele bez kontroly", "VPN, vzdálená správa",
     "Zneužití účtu dodavatele", "Trvale otevřený přístup, sdílené účty",
     3, 2, "Osobní účty dodavatelů, přístup na vyžádání, přehled uživatelů vzdálené správy, smluvní ujednání.",
     ["§11d", "§3/5", "§7/1f"]),
    ("Phishing a krádež přihlašovacích údajů", "E-mail, účty zaměstnanců",
     "Podvodné e-maily", "Nízké povědomí, chybí MFA na e-mail",
     3, 3, "Školení uživatelů, MFA na poštu, SPF/DKIM/DMARC.",
     ["§5/2b", "§5/2c", "§8/2", "§13/2a"]),
    ("Neaktualizovaná zařízení bez podpory výrobce", "Starší CPE, AP, servery",
     "Zneužití známé zranitelnosti", "Konec podpory (EOL)",
     3, 3, "Evidence EOL zařízení, plán výměny, omezení jejich komunikace.",
     ["§12b", "§12c"]),
    ("Fyzický přístup cizí osoby k technologii", "PoP, rozvaděče, serverovna",
     "Neoprávněný vstup, krádež, sabotáž", "Nezamčené skříně, sdílené klíče",
     2, 2, "Zámky, evidence klíčů, kontrola vstupů.",
     ["§7/2"]),
]
