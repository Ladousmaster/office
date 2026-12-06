\# TODO – office



\## Čeká na ostatní

\- \[ ] Standa: Let's Encrypt certifikát na Flexi (crm.rudolf-net.cz:5434) → pak `python manage.py flexi\_firmy`

\- \[ ] Flexi: založit API uživatele `office-api` (samostatný, ne `dativery`)



\## Bezpečnost / provoz

\- \[ ] 2FA (TOTP) pro přihlášení – před ostrými daty

\- \[ ] Noční `pg\_dump` (custom formát, rotace 14 d / 8 t / 12 m) jako doplněk ke ZFS replikaci VM

\- \[ ] Zkušební obnova zálohy do testovací DB

\- \[ ] Po zrušení Dativery/wFlow: Standa zavře port 5434 do světa (office jde na Flexi vnitřní sítí)



\## Moduly

\- \[ ] `ingest`: IMAP čtení invoices.services@rudolf.cz (souběh s wFlow, složky Zpracováno/Chyba)

\- \[ ] `faktury`: model přijaté faktury (FiremniModel), PDF mimo DB, SHA-256

\- \[ ] `vytezovani`: ISDOC → QR platba → text/OCR → LLM; kontroly ARES, registr DPH, duplicity

\- \[ ] Fronta ke schválení (PDF vedle vytěžených polí)

\- \[ ] Zápis do Flexi jako faktura-prijata + příloha PDF

\- \[ ] Přepínač firem v UI (core.middleware.nastav\_aktivni\_firmu)

