# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Přehled

**Netgear Mobile Monitor** – Windows 11 aplikace (PySide6 + PySide6-Fluent-Widgets, Fluent Design) pro mobilní routery **Netgear Nighthawk** (M1/M2/M3/M5/M6/M7…), plus CLI toolkit (dashboard, logování, WhatsApp alerty, speedtest). Přes neoficiální JSON API routeru čte stav (signál, síť, roaming, baterie, teplota, klienti). Vývojový kus: Nighthawk M3 (MH3150, fw NTGX65), SIM Vodafone CZ (230/03).

Repozitář: `github.com/typekborispav/netgear-mobile-monitor` (veřejný, GPLv3 – kvůli licenci Fluent Widgets). Vydání = GitHub Release s instalátorem; aplikace se z něj sama aktualizuje.

## Spuštění

```powershell
python app.py [--background]  # GUI: okno + ikona v liště (--background = jen lišta)
python device.py              # najde router v síti a vypíše model
python netgear.py             # stav + SMS jednorázově
python netgear.py log [s]     # logování signálu do signal_log.csv (default 60 s)
python dashboard.py [s]       # živý terminálový dashboard (default 3 s)
python monitor.py [s]         # hlídač událostí -> WhatsApp alerty (default 30 s)
python speedtest.py [d] [u]   # RUČNÍ test rychlosti (default ~50 MB down + 25 up)
python notifier.py "text"     # ruční test odeslání WhatsApp zprávy
python updater.py             # ověří, zda je na GitHubu novější verze
python -m unittest discover -s tests -t .   # testy logiky (běží i před vydáním)
powershell -ExecutionPolicy Bypass -File build.ps1   # → dist\NetgearMonitor-Setup-<verze>.exe
```

**Testy GUI nikdy nad skutečnými daty:** aplikace je u uživatele nainstalovaná a používaná. Testovací skripty musí před `import config` nastavit `os.environ["APPDATA"]` na dočasnou složku a nesmí číst, přepisovat ani mazat `%APPDATA%\NetgearMonitor`. Controller sestavený přímo (ne přes `main()`) obchází kontrolu jedné instance, takže může běžet vedle uživatelovy aplikace.

Závislosti: `requirements.txt` (requests, PySide6, PySide6-Fluent-Widgets), build `requirements-build.txt` (+ pyinstaller, pillow) a Inno Setup 6.5+ (`winget install JRSoftware.InnoSetup`). `pyserial` jen pro `at_sms.py`. Node most: `cd whatsapp-bridge && npm install`.

Testy: `tests/` (unittest, bez závislosti); balíček přesměruje APPDATA do dočasné složky, fixtury jsou anonymizované/vymyšlené (`tests/fixtures/model.json`, BTS databáze se vytváří v testu); `release.ps1` i workflow je spouští před sestavením. `tests/manual/flyout_hit.py` = ruční test proklikávání panelu (otevírá okno).

## Build, instalátor, vydání, aktualizace

- `version.py` = jediný zdroj verze (`__version__`), `APP_NAME`, `APP_ID="NetgearMonitor"`, `GITHUB_REPO`.
- `build.ps1` (uložený jako **UTF-8 s BOM**, jinak ho Windows PowerShell 5.1 rozbije na české znaky): `packaging/make_assets.py` (icon.ico kreslená `gui.icons.app_pixmap` + version info) → PyInstaller `--onedir --windowed` s excludy (numpy/scipy/PIL/WebEngine…; Fluent Widgets je importují jen volitelně) → Inno Setup `packaging/installer.iss` → `dist\NetgearMonitor-Setup-<v>.exe` + `.sha256`.
- Instalátor instaluje do **`C:\Program Files\Netgear Mobile Monitor`** (`PrivilegesRequired=admin`, `{autopf}`, `UsePreviousAppDir=no` – v2.0.0 byla ještě per-user v `%LOCALAPPDATA%`). Instalace i aktualizace = UAC. Všechny `[Run]` mají **`runasoriginaluser`** (aplikace nesmí běžet jako správce). Autostart (HKCU) zapisuje `NetgearMonitor.exe --set-autostart` pod původním uživatelem, jen při interaktivní instalaci (`Check: not WizardSilent`); tichá instalace po dokončení spustí `--background`. Odinstalace maže Run hodnotu `NetgearMonitor` + `taskkill`.
- **Vydání (jen lokálně, podepsané):** zvýšit `__version__`, commit na `main`, pak `pwsh tools\release.ps1 -Version X.Y.Z` (kontroly → `build.ps1` → podpis ECDSA P-256 → ověření .NET i `updater.verify_signature` → tag, push, `gh release create` s `.exe`, `.exe.sig`, `.exe.sha256`). `-DryRun` = jen sestavit a podepsat. Soukromý klíč: `%APPDATA%\NetgearMonitor-release\signing-key.dpapi` (DPAPI, jen tento účet; `tools\release-key.ps1 -New/-Public/-Backup/-Restore`), veřejný je `updater.SIGNING_KEY`. **Ztráta klíče = konec automatických aktualizací.** Podepsaný text `updater.signed_text` ↔ `Get-SignedText` v `tools\release-common.ps1` (verze + název souboru + SHA-256) musí zůstat shodný. `.github/workflows/release.yml` je jen kontrolní build (push na main, artefakt), release nevytváří; akce zafixované na SHA commitu. Závislosti v requirements zafixované přesně (kontrola `python -m pip_audit -r requirements-build.txt`).
- **Updater** (`updater.py`): `releases/latest` → porovná tag, stáhne `*Setup*.exe` (URL jen z `DOWNLOAD_PREFIX` repa), **povinně ověří podpis** `<setup>.sig` (ECDSA P-256 přes Windows CNG/ctypes, bez závislosti; bez podpisu nic neinstaluje), ověřený soubor drží otevřený se sdílením jen pro čtení (`_open_locked` – nikdo ho mezi ověřením a spuštěním nezamění; zámek drží do konce procesu, při chybě/zrušení UAC se uvolní), spustí ho přes `os.startfile(path, "runas", "/SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS")` – UAC proběhne synchronně, odmítnutí = `updater.Cancelled` a aplikace běží dál; po spuštění se aplikace ukončí. Ověřeno E2E (1.9.9 → 2.0.0 ještě s per-user instalátorem). Před spuštěním instalátoru se uloží `pending_update` `{from, to}`; po startu `Controller._report_update` ukáže `UpdateResultDialog` (běží cílová verze = úspěch + „Co je nového“, jinak „Aktualizace se nedokončila“ + Zkusit znovu) a klíč smaže. Samoinstalace jen při `sys.frozen`; ze zdrojáků jen odkaz na release. Kontrola při startu (po 15 s) a 1× denně, vypínatelná (`check_updates`).
- V zabaleném běhu jdou data do `config.data_dir()` (`%APPDATA%\NetgearMonitor`): BTS DB, `speed_log.csv`.

## Architektura

### Komunikace s routerem (`netgear.py`)
Vše stojí na jednom stromu **`GET /api/model.json`** (helper `get_model()`, při zavřeném keep-alive jednou tiše opakuje). Přihlášení má tři kroky:
1. `GET /api/model.json` → `session.secToken`.
2. `POST /Forms/config` s tokenem + heslem jako **surový urlencoded řetězec** (Netgear je na formátu citlivý; heslo přes `form_value()` = `quote(safe="")`, ověřeno na M3), token i v hlavičce `X-XSRF-TOKEN`. **Heslo se pošle jen „svému“ routeru:** `router_fingerprint()` = SHA-256 z `sim.iccid` (dostupné bez přihlášení); po úspěšném přihlášení se uloží do `router_id`, při neshodě se heslo neodešle (`last_login_error = "unknown_router"` → snímek `router_changed` → upozornění + hint „potvrďte v Nastavení“). Uložení IP/hesla v Nastavení nebo průvodci nastaví `router_id = ""` (příští router se zapamatuje).
3. Token se přidá do `session.headers`. POST vrací 200 i se špatným heslem – úspěch = `session.userRole == "Admin"`.

Globální `requests.Session` + `sec_token`. `apply_config()` po změně nastavení resetuje session.

`collect_signal()` sbírá plochý slovník (klíče = `SIGNAL_FIELDS`): typ sítě `wwan.connectionText`/`currentPSserviceType`, roaming `wwan.roaming`, **operátor** z `wwan.registerNetworkDisplay` s fallbackem na MCC/MNC (záměrně NE `sim.SPN`, v roamingu by mátl), signál `wwan.signalStrength` (+ 5G `nr5g*`), `wwanadv` (`curBand`, `radioQuality`, `cellId`, `LAC`, `MCC`, `MNC`). Sentinel **`-32768` = nedostupné** (`_clean()`). Bez přihlášení model.json vrací signál, ale `registerNetworkDisplay` je prázdný (operátor pak = „MCC230/MNC03").

### Detekce modelu (`device.py`)
Všechny Nighthawk mobilní routery mají stejné API. `identify(data)`: bez loginu `general.deviceName` („Nighthawk M3") + `productSKU` („MH3150-100EUS"), po loginu i `model`, `FWversion`. `MODEL_NAMES` je jen záloha, když chybí `deviceName`. `discover()` paralelně zkouší výchozí bránu (`route print`, `CREATE_NO_WINDOW`) + 192.168.1.1/0.1/5.1; `probe()` ověřuje `companyName` NETGEAR / `secToken`.

### Lokalizace BTS (`bts.py`)
Databáze gsmweb.cz **podle sítě**: `https://gsmweb.cz/android/combined/<MCC><MNC>.clf` pro 23001 T-Mobile, 23002 O2, 23003 Vodafone (jiné → `none`). UTF-8, `;`, sloupce `MCC;MNC;LAC;CID;;;Umisteni`; obsahuje i LTE/5G ECI → přesná adresa i na 5G. `lookup(cell, lac, mcc, mnc)` → `exact` / `oblast` (okresy dle LAC) / `none`. `update(force, mcc, mnc)` max 1×/týden, atomicky přes `.tmp`. Výchozí síť funkcí = 230/03 kvůli CLI. DB se **nešíří v repozitáři** (gitignore `*.clf`), aplikace ji stahuje. GUI poller stahuje DB pro aktuální síť.

### Spotřeba dat (`usage.py`) a měřené připojení (`metered.py`)
- Počítadla routeru `wwan.dataUsage.generic` (**jen po přihlášení**): `dataTransferred` = **domácí síť**, `dataTransferredRoaming` = **roaming** – dvě ODDĚLENÁ počítadla (webové UI routeru v roamingu porovnává roaming s `billingCycleLimitRoaming`, jinak dataTransferred s `billingCycleLimit`); celkem = součet. `billingDay`. Zahrnují **všechna zařízení** na routeru. Hodiny routeru M3 ukazují rok 2016 → období se počítá podle hodin Windows.
- `usage.update(data)` vede knihu `usage.json` (v2, druhy `home`/`roam`): období od `billing_day` (0 = den routeru); na začátku období základ = stav počítadel (při shodě dne s routerem základ 0; router ale nuluje podle svých hodin, takže dokud počítadlo nekleslo, je základem stav z konce minulého období – `_not_reset_yet`, jen když aplikace četla ≤ `CARRY_DAYS` = 7 dní před přelomem, kniha si pamatuje `seen`), reset počítadla routeru uprostřed období se přičte do `acc`. Když aplikace začne uprostřed období s jiným dnem než router, vrací `since` > `start` („počítáno od“). **Tarif (EU „roaming jako doma“):** `home_plan` `unlimited` (výchozí, domácí počítadlo jen informuje) / `limited` s `home_limit_gb`; u omezeného s `roam_counts_home` (výchozí True) se domácí limit porovnává s domácí + roamingovou spotřebou (`u["counted"]`). `roam_limit_gb` (60) = FUP pro roaming v EU, vždy jen proti roamingu. `usage.plan_settings()`. Upozornění 80/100 % jednou za období pro každý druh (`usageAlert(kind, level, u)`), při změně tarifu se `alerted` přepočítá bez okamžitého upozornění. Roaming mimo EU router nerozlišuje.
- UI ukazuje počítadlo, které právě platí (`common.active_usage_kind`: roaming → `roam`, jinak `home`); Přehled má aktivní velké + druhé malé.
- Ikona v liště: aktivní sloupečky v barvě kvality signálu (`signal_level`, paleta `_TRAY_LEVEL` dle motivu hlavního panelu). Ikona baterie = glyf Segoe Fluent Icons (`icons.battery_glyph`: EBA0+úroveň 0–10, nabíjení EBAB+úroveň, chybí EC02) přes `GlyphIcon(FluentIconBase)`.
- `metered.py`: čte `netsh wlan show interfaces/profile` (Cost Unrestricted/Fixed/Variable) a přepíná `netsh wlan set profileparameter name=<SSID> cost=Fixed|Unrestricted` – **ověřeno, že na Win11 jde bez práv správce**. `metered_mode`: `auto` (výchozí) / `hint` / `off`. Poller při změně roamingu (i start v roamingu, i start doma s nevráceným `metered_owned`) v režimu auto přepne Wi-Fi, přes kterou jde internet (`via_router` = `router_ip` je výchozí brána PC), na měřenou a SSID uloží do `metered_owned`; po návratu domů vrátí **jen tuto** síť. Selhání → upozornění s odkazem `ms-settings:network-wifi`.
- Upozornění v liště jdou přes `Controller.toast(title, text, on_click)` (klik = akce posledního upozornění). Zástupce v nabídce Start má `AppUserModelID: NetgearMonitor.Monitor` (shodné s `SetCurrentProcessExplicitAppUserModelID`), aby upozornění nesla název aplikace.
- **Baterie routeru** (`battery.py`, bez Qt): `BatteryWatch.check(data)` z `power` (`battChargeLevel`, `battChargeSource` „Charger“/„Battery“, `charging`) vrací nová upozornění `("low", 20|10, %)` / `("unplugged", None, %)`. Úrovně jen na baterii, každá jednou za vybíjení (reset po nabíječce/nabíjení), skok přes obě = jedno; „odpojeno“ jen při viděné změně (ne při startu); start pod 20 % = hned upozornění; chybná data stav nemění. Instance v `Poller.battery`, signál `batteryAlert(kind, level, pct)` → `Controller._on_battery_alert` (10 % = kritické). Router má vlastní práh `battLowThreshold` (15), nepoužívá se.

### GUI (`app.py` → `gui/`)
- `gui/app.py` – `Controller`: `QSystemTrayIcon` + `SystemTrayMenu`, flyout, hlavní okno (líně), motiv (`setTheme` + barva zvýraznění z registru `AccentPalette`: světlý → AccentDark1, tmavý → AccentLight2; `SystemThemeListener` pro „Podle Windows"), aktualizace (`UpdateDialog`), **jedna instance** přes `QLocalServer` (druhé spuštění pošle „show" + `AllowSetForegroundWindow`). `app.setQuitOnLastWindowClosed(False)`; křížek okna jen schová.
- `gui/workers.py` – vše v **daemon vláknech** (ne QThread → konec aplikace nečeká na síť), výsledky přes Qt signály: `Poller` (snímek `{ok, sig, data, ts, err, bts, device, need_password, router_changed, starting}`, historie RSRP, `reconfigure()` provede re-login ve vlákně polleru, signály `usageAlert`, `batteryAlert`, `roamingChanged`), `DeviceFinder`, `SpeedTester`, `UpdateWorker`.
- `gui/flyout.py` – panel u hodin (`Qt.Popup`, slide animace, pozice z `availableGeometry` obrazovky pod kurzorem). Pozadí dle `flyout_style`: `system` = DWM `DWMSBT_TRANSIENTWINDOW` (systémový akryl), `high`/`max` = `SetWindowCompositionAttribute` ACCENT_ENABLE_ACRYLICBLURBEHIND s nízkou krytivostí odstínu (`STYLE_ALPHA`); zaoblení `DWMWCP_ROUND`. Karty „skleněné“ (`widgets.paint_glass`).
- `gui/main_window.py` + `gui/pages.py` – `FluentWindowBase` (Mica) s vlastním **pevným bočním panelem** `Sidebar` (280 px, nezasouvá se, žádný hamburger – vzhled podle printer-switch / Nastavení Win11): nahoře ikona + název + stav routeru (`status_text`, plní `Controller._refresh_window` přes `set_status`), položky `NavItem` kreslené ručně (jemná výplň, akcentová čárka u vybrané). Stránky mají `isStackedTransparent` (bez světlé vrstvy, přímo na Mica); min. šířka okna 960 kvůli kartám Nastavení; při otevření a znovu po prvních datech `fit_overview()` zvýší okno, aby se Přehled vešel bez posuvníku (jen jednou, max. dostupná výška obrazovky). Dlaždice RSRP/SINR/RSRQ mají vysvětlivky (`tip_*`, `ToolTipFilter`). Stránky: Přehled (jen hlavní informace: signál, dlaždice, data, graf `SignalChart`), Podrobnosti (`DetailsPage`: karty Zařízení / Mobilní síť / Buňka a vysílač), Rychlost (historie ze speed_log.csv), Nastavení (`SettingCardGroup`; Zařízení + Vyhledat router, IP/heslo s testem, interval, autostart, motiv, průhlednost panelu, jazyk, průvodce, aktualizace), O aplikaci.
- `gui/wizard.py` – průvodce jako ContentDialog (`MessageBoxBase`, vlastní obsluha tlačítek): 1 jazyk + **detekce routeru hned na začátku**, 2 IP (předvyplněná) + heslo + test, 3 interval/autostart/aktualizace. Otevře se, když v configu chybí heslo.
- `gui/icons.py` – ikona do lišty monochromní dle motivu **hlavního panelu** (`SystemUsesLightTheme`), odznak „R" = roaming, červený křížek = offline; barevná ikona aplikace.
- `i18n.py` – všechny texty GUI přes `t(key)` (cs/en); změna jazyka = `Controller._rebuild()` (přestaví okna, flyout, menu). CLI zůstává česky.

**Známé quirky:** `SpinBox` z Fluent Widgets 1.11.3 je s PySide6 6.12 vykreslený prázdný (vnitřní lineEdit má šířku 1 px) → interval je `ComboBox` (`pages.interval_box`). Okno z procesu na pozadí Windows nepustí do popředí (foreground lock) – z kliku na ikonu to funguje. Flyout má `WA_TranslucentBackground`: pixely s krytím 0 Windows propouští (klik dostane okno pod panelem), proto `Flyout.paintEvent` ve stylech `high`/`max` kreslí pod celý panel vrstvu s krytím 1/255.

### Dashboard (`dashboard.py`), test rychlosti (`speedtest.py`)
Dashboard: ANSI překreslování, `parse_ca` (carrier aggregation z `wwan.lteBandInfo`), `band_region`, `_uptime`; klávesa `s` = speedtest v daemon vlákně; klávesy cross-platform (`msvcrt`/`termios`). Speedtest je **ruční** (Cloudflare `__down`/`__up`, ~75 MB), `measure()` má vlastní Session; CLI guard `_home_ok()` odmítne v roamingu. GUI guard na roaming řeší Controller.

### Upozornění na WhatsApp (Baileys)
`whatsapp-bridge/` (Node ESM, `@whiskeysockets/baileys`, `POST /send`, `GET /status`, **nutné `fetchLatestBaileysVersion()`**, relace v `auth_info/` – nikdy nesdílet) ← `notifier.py` (env `WA_TO`) ← `monitor.py` (alerty jen při ZMĚNĚ: výpadek, roaming, typ sítě, handover s BTS, přehřátí s hysterezí 50/45 °C).

## Odesílání SMS — nefunkční

`model.json` hlásí **`sms.sendSupported=false`**; firmware NTGX65 odesílání blokuje (endpoint `/Forms/smsSendMsg` existuje). `send_sms()` příznak kontroluje. **Čtení SMS (`sms.msgs`) funguje.** Bezrootové cesty vyčerpané (žádný AT/telnet port, USB-C jen napájení); `at_sms.py` je zbytek průzkumu.

## Konfigurace a citlivé soubory

`config.py` → `%APPDATA%\NetgearMonitor\config.json` (Linux `~/.config/netgear-monitor/`), mimo repozitář. Klíče: `router_ip`, `password` (v paměti čitelné; **na disku na Windows zašifrované DPAPI** v `password_dpapi`, `password` je na disku prázdné; starý čitelný zápis se při `load()` převede; nedešifrovatelné = prázdné → průvodce; na Linuxu plaintext; v `DEFAULTS` záměrně prázdné – nesmí do zdrojáku), `router_id` (otisk SIM routeru), `poll_s`, `lang`, `theme`, `flyout_style`, `check_updates`, `device_name`, `home_plan` (unlimited/limited), `home_limit_gb`, `roam_counts_home`, `roam_limit_gb` (60), `billing_day` (0 = podle routeru), `metered_mode` (auto/hint/off), `metered_owned`, `pending_update`. Autostart: `HKCU\…\Run` hodnota `NetgearMonitor` (`gui.common.set_autostart`; `repair_autostart()` v zabaleném běhu přepíše starou cestu). Commity do veřejného repa s noreply e-mailem (lokální `git config user.email`).
