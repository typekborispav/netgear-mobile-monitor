# Automatické testy logiky – návrh

Schváleno uživatelem 23. 12. 2026. První z osmi vylepšení (pořadí: testy →
baterie → SMS → historie signálu → zařízení na Wi-Fi → restart routeru →
menší instalátor → přejmenování).

## Proč

Projekt nemá žádné testy a aktualizace se uživatelům instalují samy (podepsané,
bez zásahu). Chyba v logice (počítání dat, podpis, čtení signálu) by se tak
k nim dostala bez varování. Testy mají vydání zastavit dřív, než se taková
chyba sestaví a zveřejní, a být základem, na kterém přibudou další funkce
(každá rovnou se svými testy).

## Cíle

- Testy čisté logiky bez GUI a bez routeru ve složce `tests/`, spustitelné
  `python -m unittest` z kořene repozitáře.
- Pokrytí:
  - **spotřeba dat** (`usage.py`): období podle dne zúčtování (včetně dne,
    který v měsíci není, např. 31. v únoru), reset počítadla routeru uprostřed
    období, domácí síť a roaming odděleně, tarif neomezený / omezený
    (`roam_counts_home`), upozornění 80/100 % jen jednou za období;
  - **čtení signálu** (`netgear.collect_signal`, `_clean` se sentinelem −32768,
    operátor s fallbackem na MCC/MNC) ze vzorového model.json;
  - **hodnocení a texty** (`gui/common.py`: kvalita RSRP/SINR, úroveň signálu,
    `usage_view`, `tooltip_text`, baterie);
  - **aktualizace** (`updater.py`): porovnání verzí, `signed_text`,
    `verify_signature` – správný podpis projde, pozměněný soubor / verze /
    název neprojde; filtr URL na `DOWNLOAD_PREFIX`;
  - **vyhledání vysílače** (`bts.lookup`: exact / oblast / none);
  - **heslo v nastavení** (`config.py`: DPAPI zápis, čtení, převod starého
    čitelného zápisu, poškozená data → prázdné heslo).
- `tools/release.ps1` spustí testy před sestavením; selhání vydání zastaví.
- Kontrolní sestavení na GitHubu (`.github/workflows/release.yml`) spustí
  testy před `build.ps1`.
- Ruční test proklikávání panelu (`WindowFromPoint`, otevírá okno) se přidá do
  repozitáře, ale automaticky se nespouští.

## Mimo rozsah

- Testy GUI kromě ručního testu proklikávání.
- Testy proti skutečnému routeru nebo síti (GitHub, gsmweb.cz, Cloudflare).
- Změny chování aplikace. Pokud test odhalí chybu, oprava je samostatný krok
  s vlastním souhlasem uživatele.

## Omezení (povinná)

- Žádná nová závislost: jen standardní `unittest` (requirements jsou
  zafixované a auditované).
- Testy **nikdy** nečtou ani nezapisují `%APPDATA%\NetgearMonitor`: `APPDATA`
  se přesměruje na dočasnou složku dřív, než se importuje `config`.
- Repozitář je veřejný: vzorový model.json je anonymizovaný (bez ICCID, IMEI,
  IMSI, telefonních čísel, SMS, názvů a hesel Wi-Fi, MAC adres klientů).
- Vzorová BTS databáze je vymyšlená, ne z gsmweb.cz (data se nešíří; `*.clf`
  je v `.gitignore`, test si soubor vytvoří v dočasné složce).
- Podpis se testuje testovacím klíčem, nikdy skutečným (`signing-key.dpapi`
  se v testech nečte).
- Testy musí projít na Pythonu 3.13 (GitHub) i 3.14 (lokálně) a na Windows
  (DPAPI, CNG); testy závislé na Windows se jinde přeskočí.

## Přístupy

1. **`unittest` ze standardní knihovny** – zvoleno. Bez nové závislosti,
   běží všude, kde běží aplikace.
2. `pytest` – pohodlnější zápis, ale nová závislost bez skutečného přínosu
   pro tak malou sadu; zamítnuto.
3. Testy proti skutečnému routeru – nejvěrnější, ale v automatickém sestavení
   nejdou a zbytečně zatěžují router uživatele; zamítnuto.

## Ponecháno na implementaci

Rozdělení do souborů, podoba fixtur, způsob získání testovací dvojice klíčů
(vygenerovat jednou a uložit jen veřejný klíč + podpisy, nebo podepisovat
v testu přes Windows CNG), přesné hraniční případy.
