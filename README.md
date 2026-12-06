# office

Interní modulární aplikace (Django 6.1, PostgreSQL 18) – firmy, ABRA Flexi, přijaté faktury.

## Moduly
| app     | obsah |
|---------|-------|
| `core`  | uživatelé, firmy, členství (role), aktivní firma v `request.firma`, `FiremniModel` |
| `flexi` | klient ABRA Flexi REST, příkaz `flexi_firmy` |

Každý další modul (faktury, vytěžování, ingest…) = nová Django app, modely dědí od `core.models.FiremniModel`.

## Vývoj (Dell)
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # DEBUG=True, ALLOWED_HOSTS=localhost,127.0.0.1, DATABASE_URL lokální
python manage.py makemigrations core
python manage.py migrate
python manage.py createsuperuser
python manage.py flexi_firmy  # test spojení na Flexi
python manage.py runserver
```

## Produkce (office.rudolf.cz)
- kód: `/srv/office/app` (git clone, vlastník `office`)
- venv: `/srv/office/venv`
- konfigurace: `/etc/office/env` (root:office, 640)
- spuštění příkazů:
  `sudo -u office -H env OFFICE_ENV_FILE=/etc/office/env /srv/office/venv/bin/python /srv/office/app/manage.py <příkaz>`
