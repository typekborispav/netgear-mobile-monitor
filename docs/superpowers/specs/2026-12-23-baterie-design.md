# Upozornění na baterii routeru – návrh

Schváleno uživatelem 23. 12. 2026 (bod 2 roadmapy). Vydá se spolu s opravou
počítání dat (pozdní vynulování počítadla) jako 2.6.0.

## Proč

Na cestách router jede z baterie; když se vybije nebo vypadne kabel nabíječky,
internet přestane jít bez varování. Upozornění Windows dá čas zareagovat.

## Chování

- **„Baterie routeru 20 %“ a „10 %“** – jen když router jede z baterie
  (`power.battChargeSource` = „Battery“ a `charging` není true). Každá úroveň
  jednou za vybíjení; znovu až poté, co aplikace uvidí nabíječku / nabíjení.
  Práh včetně (20 % = upozornit). Klesne-li baterie mezi dvěma čteními přes
  obě úrovně, jedno upozornění (nižší úroveň). V titulku skutečná procenta.
- **„Nabíječka odpojena“** s procenty – jen při změně z napájení na baterii,
  kterou aplikace viděla (ne při startu). Úrovně, pod které baterie v tu chvíli
  už je, se označí za ohlášené (jedno upozornění místo dvou).
- **Start aplikace pod 20 %** (na baterii) → hned jedno upozornění „Baterie
  routeru N %“.
- Chybějící / nesmyslná data (offline, `battChargeLevel` „N/A“) → nic, stav
  hlídání se nemění.
- Úroveň 10 % = kritická ikona, 20 % a odpojení = varování. Klik otevře aplikaci.
- Texty cs/en ve stylu i18n (celou větou, bez oslovování).
- Bez přepínače v Nastavení (upozornění aplikace jdou vypnout ve Windows) –
  přidat, kdyby uživatele otravovala.

## Mimo rozsah

Přehřátí (`deviceTempCritical`) – možné rozšíření stejnou cestou, uživatel
nežádal. Odhad zbývajícího času (router ho nehlásí).

## Přístupy

1. **Čistý modul `battery.py` (třída `BatteryWatch`) + signál z Polleru** –
   zvoleno: logika plně testovatelná bez Qt, stejný vzor jako upozornění na
   spotřebu dat (`usageAlert`).
2. Logika přímo v `Controller._on_state` – méně souborů, ale testovatelné jen
   s Qt a míchá stav s GUI; zamítnuto.
