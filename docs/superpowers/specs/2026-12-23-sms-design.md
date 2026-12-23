# SMS z routeru v aplikaci – návrh

Bod 3 roadmapy, odsouhlasený uživatelem 23. 12. 2026 po částech v konverzaci.
Vydá se jako 2.7.0, až bude mazání ověřené na skutečném M3.

## Proč

SMS chodí do routeru a uživatel je jinak vidí jen ve webovém rozhraní
routeru – dnes jich tam leží 12 nepřečtených. Na cestách jde hlavně o zprávy
operátora (ceny v roamingu, vyčerpaná data) a ověřovací kódy. Plná paměť na
SMS je navíc nebezpečná: nové zprávy nedorazí (operátor je drží jen 1–3 dny,
někde až týden) a u příbuzného modelu (LM1200) uživatel hlásil i výpadek
internetu.

## Cíle

1. Stránka **Zprávy** v aplikaci – číst SMS z routeru.
2. **Upozornění na novou SMS.**
3. **Smazat vše** – smaže SMS z routeru (s potvrzením).
4. **Upozornění, že se paměť plní** – při dosažení hranice.
5. Volitelně (výchozí VYPNUTO): **automatické mazání nejstarší** zprávy.
6. Volitelně (výchozí VYPNUTO): **archiv v počítači** – kopie zpráv,
   zašifrovaná, aby se smazáním nic neztratilo.
7. **Naléhavé upozornění, když router sám ohlásí plnou paměť** (doplněno po
   ověření, viz níže).
8. **Označit zprávy jako přečtené i v routeru**, když je uživatel otevře
   na stránce Zprávy (doplněno po ověření).

## Mimo rozsah (non-goals)

- Odesílání SMS – firmware M3 ho blokuje (`sms.sendSupported = false`).
- Mazání jednotlivých zpráv v UI (uživateli stačí „všechno najednou“).
- ~~Označení zprávy na routeru jako přečtené~~ – API se našlo (`sms.readId`),
  přesunuto do cílů (cíl 8).
- Upozornění na SMS bez přihlášení (bez hesla router texty nedá).
- Zjišťování skutečné kapacity paměti zaplněním (stojí SMS, hrozí výpadek).

## Anti-cíle (selhání, i kdyby to „fungovalo“)

- Automaticky smazat zprávu, kterou aplikace ještě neohlásila – tj. zprávu,
  která přišla v tomtéž čtení (viz Identita a „známé“ zprávy).
- Smazat zprávu, která přišla až po kliknutí na „Smazat vše“.
- Zahlcení upozorněními (12 starých zpráv při prvním spuštění = 12 toastů).
- Ukládat texty SMS čitelně na disk (ani v souboru stavu, ani v logu).
- Router „zaseknout“ hromadným mazáním (hlášeno u MR1100 po „Delete all“).

## Co router hlásí (ověřeno 23. 12. 2026 na M3 MH3150, fw NTGX65_12.01.74.00)

Po přihlášení `model.json` → `sms`:
`ready` (bool), `sendSupported` / `sendEnabled` (False), `unreadMsgs` (12),
`alertSupported` / `alertEnabled` (False), `alertNumList` (""), `msgCount`
(12), `trans` (seznam, význam neznámý), `msgs` (13 položek).

- `msgs[i]`: `id` (řetězec „12“…„1“, nejnovější první), `rxTime`, `text`,
  `sender`, `read` (bool). **Poslední položka je prázdná** (bez `text`, `id`
  None) – přeskočit, jako to dělá knihovna eternalegypt.
- `rxTime` formát `99/99/99 99:99:99 AM|PM`, rok 26 → čas je ze sítě (správný,
  na rozdíl od hodin routeru). Zda je pořadí `dd/mm` nebo `mm/dd`, na M3 není
  ověřeno (eternalegypt: MR1100 `mm/dd`, ostatní `dd/mm`) → ověří se zkušební
  SMS (viz Ověření).
- Bez přihlášení: jen `ready`, `unreadMsgs`, žádné `msgs`.
- **Kapacitu paměti router nehlásí** (žádné pole; ani manuály/fórum). Jisté je
  jen ≥ 12. Zda ukládá do modemu nebo na SIM, nejde zjistit (není AT port).
- Mazání: `POST /Forms/config` s `sms.deleteId=<id>` (+ `token`,
  `err_redirect`, `ok_redirect`) podle eternalegypt – **na M3 neověřeno**.
  Posílat stejně jako přihlášení: surový urlencoded řetězec + hlavička
  `X-XSRF-TOKEN` (Netgear je na formát citlivý).

## Ověřeno na M3 (23. 12. 2026, se souhlasem uživatele)

- **Mazání `sms.deleteId` funguje** (surový formulář jako přihlášení): smazány
  dvě zkušební SMS uživatele, ostatní zůstaly, `id` ostatních se nezměnila.
- **Paměť na SMS je plná při 12 zprávách** (webové rozhraní: „SMS Memory Full –
  Please delete some messages to receive new ones“). Router to hlásí v
  `general.systemAlertList.list[].type` (webové rozhraní vykresluje položku
  `SMSmemFull`); při 10 a 11 zprávách je seznam prázdný. **Později týž den
  router hlásil plnou paměť už při 11 zprávách** (při 10 ne) – hranice routeru
  není pevná, proto automatika v kole, kdy maže, „plnou paměť“ neohlašuje. Přesný tvar položky
  při plné paměti zatím neviděn.
- Zprávy, které nedošly kvůli plné paměti, operátor drží a doručuje se zpožděním
  (desítky minut) a mimo pořadí.
- **`rxTime` je na M3 měsíc/den/rok a v UTC** (SMS odeslaná ve 13:22 SEČ má
  12:22; router `general.timeZoneOffset` 3600). Aplikace ukazuje místní čas.
- Nové zprávy dostávají `id` o jedno vyšší než nejvyšší dosavadní. **`id` je jen
  pořadí:** po smazání zprávy uprostřed (id 10 z 11) router vyšší přečísloval
  (11 → 10). Otisk bez `id` a čerstvé čtení před každým smazáním to pokrývají.
- Dvě SMS a zaplnění paměti v jednom čtení = tři upozornění za sebou; Windows
  ukázal jen ta o paměti. Proto jedno upozornění na jedno čtení (nová SMS hlavní,
  varování o paměti připsané).
- Webové rozhraní routeru posílá `{"sms.deleteId": id}`, `{"sms.deleteAll": 1}`
  a `{"sms.readId": id}` – označení přečtené tedy jde (na M3 ověřit při
  závěrečné zkoušce). Hromadné `deleteAll` se dál nepoužívá.

## Rozhodnutí uživatele

- Mazání ano, stačí **„Smazat vše“**.
- **Hranice 10 zpráv** (výchozí, v Nastavení změnitelná; původně 20, změněno
  23. 12. po zjištění, že paměť M3 je plná při 12). Při ní upozornění;
  s automatickým mazáním se počet drží na hranici.
- **Plná paměť podle routeru** → vždy naléhavé upozornění „Paměť na SMS je
  plná“, nezávisle na hranici a automatice (schváleno 23. 12.).
- **Označit přečtené v routeru** při otevření stránky Zprávy (schváleno 23. 12.).
- Automatické mazání: **volitelné, výchozí vypnuto**; „když dochází paměť, po
  každé příchozí zprávě se smaže jedna nejstarší“.
- Archiv v počítači: **volitelný, výchozí vypnuto**.
- Ověření mazání na M3: zkušební SMS z mobilu uživatele, smaže se jen ta
  (12 skutečných zpráv zůstane). Před ověřením se uživatele zeptat znovu.

## Chování

### Identita zprávy
`id` může být číslo slotu a po smazání se znovu použít, nebo se ostatní po
smazání přečíslují (zvlášť když zprávy leží na SIM). **Otisk proto `id`
neobsahuje** *(rozhodnutí stavitele, viz Rozhodnutí po kontrole)*: SHA-256 z
`rxTime + sender + text` + pořadí výskytu mezi zcela shodnými zprávami.
`id` se k mazání dohledá podle otisku z čerstvě načtených dat. Soubor stavu
ukládá jen otisky, nikdy obsah.

**„Známá“ zpráva** = zpráva, kterou aplikace viděla už v některém DŘÍVĚJŠÍM
čtení (sem patří i zprávy z prvního spuštění, ohlášené souhrnně). Automatické
mazání smí brát jen známé zprávy; zprávu z tohoto čtení nikdy.

### Nová SMS a první spuštění
- Stav (`sms_state.json` v `config.data_dir()` / config dir): otisky už
  známých zpráv, otisky zobrazených na stránce Zprávy, příznak „hranice
  ohlášena“, otisk routeru (SIM). Při jiném otisku SIM se stav založí znovu.
- **První spuštění** (žádný stav): všechny současné zprávy se označí za
  známé, žádné toasty po jedné; pokud je mezi nimi nějaká nepřečtená podle
  routeru, **jedno souhrnné** upozornění „V routeru je N nepřečtených SMS“.
- Další čtení: zprávy s neznámým otiskem = nové. 1 nová → toast „SMS od
  <odesílatel>“ + začátek textu (~120 znaků); víc najednou → „N nových SMS“ +
  odesílatel nejnovější. Klik otevře stránku Zprávy. (Upozornění Windows může
  ukázat text i na zamčené obrazovce – uživatel o tom ví.)

### Stránka Zprávy
- Nová položka v bočním panelu mezi Podrobnosti a Rychlost; za názvem počet
  zpráv, které uživatel ve Zprávách ještě neviděl (ne `read` z routeru – ten
  aplikace nemění, takže by „12“ svítilo navždy). Otevření stránky je označí
  jako viděné.
- Seznam, nejnovější nahoře: odesílatel, čas, celý text (označitelný kvůli
  kopírování kódů), tečka u nepřečtených podle routeru.
- Hlavička: „N zpráv v routeru · hranice 10“ a tlačítko **Smazat vše**.
- Bez hesla: počet nepřečtených z dat bez přihlášení + výzva k přihlášení
  (stejný styl jako u spotřeby dat). Offline: prázdný stav.
- S archivem: pod zprávami z routeru i archivované, které už v routeru nejsou,
  označené „jen v počítači“.

### Smazat vše
- Potvrzovací dialog: „Smazat N SMS z routeru? Nejde to vrátit.“ (s archivem:
  „Kopie zůstanou v archivu v počítači.“).
- Maže se **seznam otisků zobrazený v okamžiku kliknutí**. Mazání běží ve
  vlákně polleru (sdílená session; souběžné spojení by se pralo o token):
  těsně před mazáním znovu načte `model.json` a smaže **po jedné** jen zprávy,
  jejichž současný otisk je v seznamu, s pauzou ~1 s; nakonec znovu načte a
  ověří, že zmizely. Zpráva, která přišla mezitím, zůstane.
- Výsledek do UI (hotovo / částečně / selhalo – InfoBar).

### Hranice a upozornění na plnou paměť
- Počet = neprázdné položky `msgs` (nebo `msgCount`).
- Automatické mazání **vypnuto**: počet ≥ hranice → jedno upozornění „Paměť na
  SMS se plní – v routeru je N zpráv. Nové zprávy nemusí dorazit.“ (klik =
  Zprávy). Znovu až poté, co počet klesne pod hranici.
- Automatické mazání **zapnuto**: po každém čtení, ve kterém přišla nová
  zpráva a počet > hranice, smaže **jednu nejstarší** (nejstarší `rxTime`)
  **známou** zprávu za každou novou – přesně „po jedné příchozí jedna
  nejstarší“. Nikdy ne zprávu z tohoto čtení.
- **Nad hranicí už při zapnutí** (nebo po snížení hranice): aplikace se zeptá
  „V routeru je N zpráv, hranice je H. Smazat N−H nejstarších teď?“ – Ano =
  smaže je po jedné (stejnou cestou jako Smazat vše), Ne = automatika zůstane
  zapnutá a maže dál jen po jedné za novou zprávu *(rozhodnutí stavitele)*.
  Mazání stejnou cestou jako Smazat vše (po jedné, ověřit). Upozornění na
  plnou paměť se pak neukazuje.
- Hranice v Nastavení: ComboBox (SpinBox je ve Fluent Widgets rozbitý)
  s hodnotami 5, 8, 10, 15, 20, 30, 50; výchozí 10.
- **Plná paměť podle routeru:** jakmile `general.systemAlertList` obsahuje
  položku, jejíž `type` obsahuje „sms“ a „full“ (bez ohledu na velikost
  písmen; očekáváno `SMSmemFull`), jedno naléhavé upozornění „Paměť na SMS je
  plná – nové zprávy nedorazí, dokud některé nesmažete“ (klik = Zprávy). Znovu
  až poté, co hlášení zmizí. Platí i s automatickým mazáním.

### Označení přečtených v routeru
- Když je okno vidět na stránce Zprávy, zprávy z routeru, které router vede
  jako nepřečtené, se označí jako přečtené (`sms.readId`) – ve vlákně polleru,
  po jedné, `id` dohledané podle otisku z čerstvého čtení, krátká pauza.
- Jen na modelech, kde je to ověřené (M3 po závěrečné zkoušce). Každou zprávu
  aplikace zkusí označit nejvýš jednou za běh (při selhání žádné opakování
  každých 30 s).
- Odznak „neviděné“ v bočním panelu zůstává podle aplikace (funguje i na
  modelech bez ověřeného označování).

### Archiv (volitelný)
- Jen Windows (DPAPI jako heslo, jiná entropie); jinde volba není.
- Zapnuto: každá zpráva z routeru se uloží (soubor celý zašifrovaný, např.
  `sms_archive.dat`). Vypnutí → potvrzení a smazání archivu.
- Smazat vše archiv nemaže.

### Nastavení (nová skupina „Zprávy SMS“)
- Hranice zpráv v routeru (ComboBox, 10).
- Automaticky mazat nejstarší SMS (přepínač, vypnuto) – popis „Po každé nové
  zprávě nad hranicí smaže nejstarší“.
- Uchovávat kopii zpráv v počítači (přepínač, vypnuto; jen Windows) – popis
  „Šifrovaně, čitelné jen pod tímto účtem Windows“.

Nové klíče configu: `sms_limit` (10), `sms_autodelete` (False),
`sms_archive` (False).

## Rozhodnutí po kontrole návrhu (rozhodl stavitel, uživatel může změnit)

1. **Otisk bez `id`** (viz Identita) – odolné proti znovupoužití i
   přečíslování id; při ověření se navíc zkontroluje, jestli se id po smazání
   mění (jen pro informaci, otisk na tom nezávisí).
2. **„Známá“ = viděná v dřívějším čtení**, včetně prvního spuštění
   (souhrnné upozornění). Uživatel chtěl mazat nejstarší; zprávu z téhož čtení
   automatika nikdy nesmaže.
3. **Nad hranicí při zapnutí / snížení hranice → dotaz** (viz výše), žádné
   tiché hromadné mazání.
4. **Mazání (Smazat vše i automatika) jen na ověřených modelech** – zatím M3
   (`device.identify`: MH3150). Čtení, upozornění na novou SMS a na plnou paměť
   na všech modelech (stejné API). Na neověřeném modelu je tlačítko Smazat vše
   neaktivní s vysvětlením „na tomto modelu zatím neověřeno“ a přepínač
   automatického mazání skrytý. Aplikace je veřejná a mazání je nevratné; u
   MR1100 (M1) hlášené zaseknutí.
5. **Mazání se ověří hned na začátku** (před prací na UI). Když `sms.deleteId`
   na M3 nefunguje, vydá se 2.7.0 bez mazání (čtení + upozornění + varování
   o plné paměti) a mazání se dohledá zvlášť – uživateli se to řekne.
6. **Ověření na M3 jen s výslovným souhlasem uživatele v tu chvíli** – způsob
   přihlášení (kopie configu jako při průzkumu 23. 12., s jeho souhlasem;
   nebo heslo zadané do testovací instance) a zda na dobu testu ukončit
   nainstalovanou aplikaci (dvě přihlášené relace by se mohly prát o token),
   se domluví tehdy. Bez souhlasu se `%APPDATA%\NetgearMonitor` nečte.

## Přístupy

1. **Čistý modul `sms.py` (bez Qt) + mazání v polleru + stránka a karty
   Nastavení** – zvoleno. Stejný vzor jako `battery.py` / `usage.py`: pravidla
   (parsování, otisky, nové zprávy, hranice, výběr ke smazání) jsou plně
   testovatelná; síťové volání `netgear.delete_sms(id)` je tenké.
2. Hromadné smazání jedním příkazem routeru – zamítnuto: na M3 neznámé, u
   MR1100 hlášené zaseknutí.
3. Samostatné vlákno/session pro SMS – zamítnuto: sdílený token, CLAUDE.md
   vyžaduje re-login ve vlákně polleru.

## Ověření (před vydáním, se souhlasem uživatele)

1. Uživatel pošle z mobilu zkušební SMS do routeru.
2. Aplikace (ze zdrojáků, dočasná APPDATA; přihlášení podle rozhodnutí 6) ji ukáže a ohlásí;
   z jejího `rxTime` (dnešní datum) se určí `dd/mm` vs `mm/dd` pro M3.
3. Smaže se jen ta (nástroj na jedno `id` s kontrolou otisku); ověří se, že
   zmizela a 12 ostatních zůstalo, a zda se jejich `id` změnila.

## Necháno na staviteli

Rozložení karet zpráv, ikony (Fluent), přesné texty kromě výše uvedených
(cs + en, styl i18n), umístění souboru stavu, formát archivu, délka pauzy při
mazání (~1 s), řazení při shodném čase.
