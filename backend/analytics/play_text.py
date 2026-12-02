"""
Every sentence the Executive Overview and the Monthly Plan can say about the group's plays, in one place and both languages.

Why a catalog and not free text: the wording is fixed and reviewable, the numbers inside it are computed from the account's data,
and a test enumerates every entry (see tests/unit/test_play_text.py) so no scenario can ship without an English and a German
sentence, and no code path can ask for a sentence that does not exist.

Each play carries four sentences:
    title   the action / finding, as the Overview cards show it
    detail  what is wrong, with the numbers, and what to do about it (Overview cards)
    money   one plain sentence on the MONEY: how much, coming in or going out, over what time (Monthly Plan)
    why     one short sentence on why, with the evidence (Monthly Plan)
and a direction (see DIRECTION): "out" money is going out, "missing" money is not coming in, "unlock" money can be earned.

Plus HORIZONS (how far ahead a play looks) and NOTES (what could not be checked, or that nothing stands out, so an empty list
is never a silent blank).

Pure module: no data access. `render` and friends use the language of the current request (`is_de`).
"""
from __future__ import annotations

import pandas as pd

from backend.core.formatting import is_de

PARTS = ("title", "detail", "money", "why")

# ── plays ────────────────────────────────────────────────────────────────────────────────────────────────────────
CATALOG: dict[str, dict[str, dict[str, str]]] = {
    # stock is badly out of balance between two stores: move cars
    "allocation.transfer": {
        "en": {
            "title": "Move about {movable} {cat} cars to {to_store}",
            "detail": "{to_store} has only about {to_dos} days of {cat} stock left, while {from_store} has {from_dos} days' worth "
                      "sitting unsold. Moving cars from the overstocked store to the short one puts them in front of buyers "
                      "instead of ageing on the lot.",
            "money": "Moving these cars could bring in about {amount} of profit over the next 60 days.",
            "why": "{to_store} has only about {to_dos} days of {cat} stock left, while {from_store} has {from_dos} days' worth "
                   "sitting unsold.",
        },
        "de": {
            "title": "Etwa {movable} {cat}-Fahrzeuge zu {to_store} verlagern",
            "detail": "{to_store} hat nur noch etwa {to_dos} Tage Reichweite bei {cat}-Fahrzeugen, während bei {from_store} "
                      "Fahrzeuge für {from_dos} Tage unverkauft stehen. Wer Fahrzeuge vom überbesetzten zum knappen Standort "
                      "verlagert, bringt sie zu Käufern, statt sie auf dem Hof altern zu lassen.",
            "money": "Wenn Sie diese Fahrzeuge verlagern, können in den nächsten 60 Tagen etwa {amount} Ertrag hereinkommen.",
            "why": "{to_store} hat nur noch etwa {to_dos} Tage Reichweite bei {cat}-Fahrzeugen, während bei {from_store} "
                   "Fahrzeuge für {from_dos} Tage unverkauft stehen.",
        },
    },
    "allocation.transfer_tight": {
        "en": {
            "title": "Move about {movable} {cat} cars to {to_store}",
            "detail": "{to_store} has only about {to_dos} days of {cat} stock left and could run out, while {from_store} has "
                      "{from_dos} days' worth sitting unsold. Moving cars from the overstocked store to the short one puts them "
                      "in front of buyers instead of ageing on the lot.",
            "money": "Moving these cars could bring in about {amount} of profit over the next 60 days, and stops {to_store} "
                     "running out.",
            "why": "{to_store} has only about {to_dos} days of {cat} stock left and could run out, while {from_store} has "
                   "{from_dos} days' worth sitting unsold.",
        },
        "de": {
            "title": "Etwa {movable} {cat}-Fahrzeuge zu {to_store} verlagern",
            "detail": "{to_store} hat nur noch etwa {to_dos} Tage Reichweite bei {cat}-Fahrzeugen und könnte leer laufen, "
                      "während bei {from_store} Fahrzeuge für {from_dos} Tage unverkauft stehen. Wer Fahrzeuge vom "
                      "überbesetzten zum knappen Standort verlagert, bringt sie zu Käufern, statt sie auf dem Hof altern zu lassen.",
            "money": "Wenn Sie diese Fahrzeuge verlagern, können in den nächsten 60 Tagen etwa {amount} Ertrag hereinkommen, "
                     "und {to_store} läuft nicht leer.",
            "why": "{to_store} hat nur noch etwa {to_dos} Tage Reichweite bei {cat}-Fahrzeugen und könnte leer laufen, während "
                   "bei {from_store} Fahrzeuge für {from_dos} Tage unverkauft stehen.",
        },
    },
    # a store is behind its plan and its recent pace says it stays behind
    "targets.behind": {
        "en": {
            "title": "{store} is behind its sales plan and not catching up",
            "detail": "Over the last 12 months it reached {attainment}% of its {target}-car plan, and its recent pace (last 90 days) "
                      "points to about {pace} cars for the year. Getting back on plan means roughly {per_month} more sales a "
                      "month, for example through more advertising, a change of sales manager, or sending it more stock.",
            "money": "About {amount} of profit is not coming in this plan year, because {store} is selling fewer cars than planned.",
            "why": "It reached {attainment}% of its {target}-car plan over the last 12 months, and its recent pace says it stays "
                   "behind.",
        },
        "de": {
            "title": "{store} liegt hinter dem Verkaufsplan und holt nicht auf",
            "detail": "In den letzten 12 Monaten erreichte der Standort {attainment}% seines Plans von {target} Fahrzeugen, und das "
                      "aktuelle Tempo (letzte 90 Tage) deutet auf etwa {pace} Fahrzeuge im Jahr. Um den Plan wieder zu erreichen, "
                      "sind etwa {per_month} Verkäufe mehr pro Monat nötig, zum Beispiel durch mehr Werbung, einen Wechsel der "
                      "Verkaufsleitung oder mehr Fahrzeuge.",
            "money": "In diesem Planjahr kommen etwa {amount} Ertrag nicht herein, weil {store} weniger Fahrzeuge verkauft als "
                     "geplant.",
            "why": "Der Standort erreichte in den letzten 12 Monaten {attainment}% seines Plans von {target} Fahrzeugen, und das "
                   "aktuelle Tempo zeigt, dass er zurückbleibt.",
        },
    },
    # a store is well ahead of its plan: more stock, or a higher target
    "targets.ahead": {
        "en": {
            "title": "{store} is beating its plan by about {surplus} cars",
            "detail": "It has hit {attainment}% of plan over the last 12 months, and its recent pace points to {pace} cars against "
                      "a {target} plan. Send it more stock now, or raise its target for next year: it is currently set too low.",
            "money": "About {amount} of extra profit is there to earn this plan year: {store} is selling more than planned and "
                     "could take more cars.",
            "why": "It reached {attainment}% of its {target}-car plan over the last 12 months and is still speeding up.",
        },
        "de": {
            "title": "{store} übertrifft seinen Plan um etwa {surplus} Fahrzeuge",
            "detail": "Der Standort hat in den letzten 12 Monaten {attainment}% des Plans erreicht, und das aktuelle Tempo deutet auf "
                      "{pace} Fahrzeuge bei einem Plan von {target}. Schicken Sie jetzt mehr Fahrzeuge oder erhöhen Sie das Ziel "
                      "für nächstes Jahr: es ist derzeit zu niedrig angesetzt.",
            "money": "In diesem Planjahr sind etwa {amount} zusätzlicher Ertrag möglich: {store} verkauft mehr als geplant und "
                     "könnte mehr Fahrzeuge aufnehmen.",
            "why": "Der Standort erreichte in den letzten 12 Monaten {attainment}% seines Plans von {target} Fahrzeugen und wird "
                   "weiter schneller.",
        },
    },
    # a store gives away more per car than its mix explains
    "margin.discounting": {
        "en": {
            "title": "{store} is discounting about {excess} more per car than other stores",
            "detail": "Allowing for the mix of vehicles it sells, {store} gives away about {excess} more per car than the group "
                      "average once discounts, trade-in over-payments and trade-in bonuses are added up, roughly {annual} a year. "
                      "This is about tighter deal approval and clear pricing limits, not about selling more cars.",
            "money": "About {amount} a year of profit is going out in extra discounts at {store}.",
            "why": "{store} gives away about {excess} more per car than the group average, once the cars it sells are taken into "
                   "account.",
        },
        "de": {
            "title": "{store} gibt pro Fahrzeug etwa {excess} mehr Nachlass als andere Standorte",
            "detail": "Bereinigt um die Fahrzeugmischung gibt {store} pro Fahrzeug etwa {excess} mehr her als der Gruppendurchschnitt, "
                      "wenn Rabatte, Überzahlungen und Boni bei Inzahlungnahmen zusammengerechnet werden, rund {annual} im Jahr. "
                      "Es geht um strengere Freigaben und klare Preisgrenzen, nicht darum, mehr Fahrzeuge zu verkaufen.",
            "money": "Etwa {amount} Ertrag gehen pro Jahr durch zusätzliche Nachlässe bei {store} verloren.",
            "why": "{store} gibt pro Fahrzeug etwa {excess} mehr her als der Gruppendurchschnitt, bereinigt um die verkauften "
                   "Fahrzeuge.",
        },
    },
    # money tied up in cars that have sat too long
    "inventory.aged": {
        "en": {
            "title": "{value} tied up in slow-moving stock at {store}",
            "detail": "{units} vehicles have been in stock more than 90 days at {store}, costing about {daily} a day to hold and "
                      "losing value the longer they sit. Move them to a store that is selling that model, or discount them now "
                      "while there is still profit to protect.",
            "money": "About {amount} of profit is at risk over the next 90 days from cars that have sat too long at {store}.",
            "why": "{units} cars have been in stock for more than 90 days and cost about {daily} a day to hold; {value} is tied "
                   "up in them.",
        },
        "de": {
            "title": "{value} gebunden in langsam drehendem Bestand bei {store}",
            "detail": "Bei {store} stehen {units} Fahrzeuge seit mehr als 90 Tagen im Bestand. Sie kosten etwa {daily} pro Tag und "
                      "verlieren an Wert, je länger sie stehen. Verlagern Sie sie zu einem Standort, der dieses Modell verkauft, "
                      "oder gewähren Sie jetzt Nachlass, solange noch Ertrag zu schützen ist.",
            "money": "Etwa {amount} Ertrag sind in den nächsten 90 Tagen gefährdet, durch Fahrzeuge, die bei {store} zu lange "
                     "stehen.",
            "why": "{units} Fahrzeuge stehen seit mehr als 90 Tagen im Bestand und kosten etwa {daily} pro Tag; {value} sind darin "
                   "gebunden.",
        },
    },
    # a store arranges far fewer finance or lease deals than its peers
    "fni.low_penetration": {
        "en": {
            "title": "{store} arranges fewer finance and lease deals than other stores: by {gap} points",
            "detail": "{store} arranges finance or leasing on {pen}% of its sales, against {median}% across the group. Closing half "
                      "of that gap would add about {deals} finance or lease deals a year, each worth roughly {per_deal} in profit.",
            "money": "About {amount} a year of finance and lease profit is not coming in at {store}.",
            "why": "{store} arranges finance or leasing on {pen}% of its sales, against {median}% across the group.",
        },
        "de": {
            "title": "{store} vermittelt weniger Finanzierungen und Leasingverträge als andere Standorte: {gap} Punkte weniger",
            "detail": "{store} vermittelt bei {pen}% der Verkäufe eine Finanzierung oder ein Leasing, gegenüber {median}% in der "
                      "Gruppe. Würde die Hälfte dieser Lücke geschlossen, kämen etwa {deals} Finanzierungen oder Leasingverträge "
                      "im Jahr hinzu, jeweils etwa {per_deal} Ertrag wert.",
            "money": "Etwa {amount} Finanzierungs- und Leasingertrag kommen pro Jahr bei {store} nicht herein.",
            "why": "{store} vermittelt bei {pen}% der Verkäufe eine Finanzierung oder ein Leasing, gegenüber {median}% in der "
                   "Gruppe.",
        },
    },
    # deals take much longer to close at one store
    "velocity.slow_close": {
        "en": {
            "title": "Sales at {store} take {extra} days longer to close than elsewhere",
            "detail": "On average a customer here takes {days} days from first contact to buying, against {median} days across the "
                      "group. If each extra day costs about {per_day}% of sales (up to {cap}%; an assumption, because the data does "
                      "not show customers who left), that is roughly {lost} sales a year. Worth checking whether follow-up and the "
                      "sales process are the cause.",
            "money": "Could be costing about {amount} a year of profit, because customers at {store} take longer to buy than "
                     "elsewhere.",
            "why": "Customers here take {days} days from first contact to buying, against {median} across the group. The amount "
                   "assumes each extra day costs about {per_day}% of sales, up to {cap}%; it is not measured from lost enquiries.",
        },
        "de": {
            "title": "Verkäufe bei {store} dauern {extra} Tage länger bis zum Abschluss als anderswo",
            "detail": "Im Schnitt vergehen hier {days} Tage vom Erstkontakt bis zum Kauf, gegenüber {median} Tagen in der Gruppe. "
                      "Wenn jeder zusätzliche Tag etwa {per_day}% der Verkäufe kostet (bis zu {cap}%; eine Annahme, denn die Daten "
                      "zeigen keine abgesprungenen Kunden), sind das etwa {lost} Verkäufe im Jahr. Prüfen Sie, ob Nachfassen und "
                      "Verkaufsprozess die Ursache sind.",
            "money": "Könnte etwa {amount} Ertrag pro Jahr kosten, weil Kunden bei {store} länger bis zum Kauf brauchen als "
                     "anderswo.",
            "why": "Kunden brauchen hier {days} Tage vom Erstkontakt bis zum Kauf, gegenüber {median} in der Gruppe. Der Betrag "
                   "nimmt an, dass jeder zusätzliche Tag etwa {per_day}% der Verkäufe kostet, bis zu {cap}%; er ist nicht an "
                   "verlorenen Anfragen gemessen.",
        },
    },
    # a segment's demand is falling while the lot is full
    "demand.falling_high_stock": {
        "en": {
            "title": "{cat} demand looks set to fall about {change}%, and stock is high",
            "detail": "The group's {cat_lower} sales are trending about {change}% below the last 12 months, while the lot is "
                      "holding around {dos} days of supply. Reduce the next order, or move the stock now with a targeted offer "
                      "before demand drops.",
            "money": "About {amount} of profit is at risk over the next two quarters if you keep ordering {cat_lower} cars while "
                     "demand falls.",
            "why": "{cat} sales are trending about {change}% below the last 12 months, while the lot holds about {dos} days of "
                   "stock.",
        },
        "de": {
            "title": "Die Nachfrage nach {cat} dürfte um etwa {change}% sinken, und der Bestand ist hoch",
            "detail": "Die {cat_lower}-Verkäufe der Gruppe liegen etwa {change}% unter den letzten 12 Monaten, während der Hof "
                      "rund {dos} Tage Reichweite hält. Verringern Sie die nächste Bestellung oder bewegen Sie den Bestand jetzt "
                      "mit einem gezielten Angebot, bevor die Nachfrage fällt.",
            "money": "Etwa {amount} Ertrag sind in den nächsten zwei Quartalen gefährdet, wenn Sie weiter {cat_lower}-Fahrzeuge "
                     "bestellen, während die Nachfrage sinkt.",
            "why": "Die {cat}-Verkäufe liegen etwa {change}% unter den letzten 12 Monaten, während der Hof etwa {dos} Tage "
                   "Reichweite hält.",
        },
    },
    # the opposite case: a segment's demand is rising while stock is thin
    "demand.rising_low_stock": {
        "en": {
            "title": "{cat} demand looks set to rise about {change}%, and stock is low",
            "detail": "The group's {cat_lower} sales are trending about {change}% above the last 12 months, while the lot holds only "
                      "about {dos} days of supply. Raise the next order now, or you may run out while demand is climbing.",
            "money": "About {amount} of profit could be missed over the next two quarters if {cat_lower} stock runs out while "
                     "demand rises.",
            "why": "{cat} sales are trending about {change}% above the last 12 months, while the lot holds only about {dos} days "
                   "of stock.",
        },
        "de": {
            "title": "Die Nachfrage nach {cat} dürfte um etwa {change}% steigen, und der Bestand ist knapp",
            "detail": "Die {cat_lower}-Verkäufe der Gruppe liegen etwa {change}% über den letzten 12 Monaten, während der Hof nur "
                      "etwa {dos} Tage Reichweite hält. Erhöhen Sie die nächste Bestellung jetzt, sonst gehen Ihnen die Fahrzeuge "
                      "aus, während die Nachfrage steigt.",
            "money": "Etwa {amount} Ertrag könnten in den nächsten zwei Quartalen entgehen, wenn der {cat_lower}-Bestand ausgeht, "
                     "während die Nachfrage steigt.",
            "why": "Die {cat}-Verkäufe liegen etwa {change}% über den letzten 12 Monaten, während der Hof nur etwa {dos} Tage "
                   "Reichweite hält.",
        },
    },
}

# Which way the money moves. "out": profit is going out (giving away, tying up). "missing": income that should come in is not.
# "unlock": income that can be earned by acting. Every catalog entry must have one (a test checks).
DIRECTION: dict[str, str] = {
    "allocation.transfer": "unlock",
    "allocation.transfer_tight": "unlock",
    "targets.behind": "missing",
    "targets.ahead": "unlock",
    "margin.discounting": "out",
    "inventory.aged": "out",
    "fni.low_penetration": "missing",
    "velocity.slow_close": "missing",
    "demand.falling_high_stock": "out",
    "demand.rising_low_stock": "missing",
}

# ── horizons ─────────────────────────────────────────────────────────────────────────────────────────────────────
HORIZONS: dict[str, dict[str, str]] = {
    "next_60_days": {"en": "next 60 days", "de": "nächste 60 Tage"},
    "next_90_days": {"en": "next 90 days", "de": "nächste 90 Tage"},
    "next_12_months": {"en": "next 12 months", "de": "nächste 12 Monate"},
    "next_two_quarters": {"en": "next two quarters", "de": "nächste zwei Quartale"},
    "plan_year": {"en": "this plan year", "de": "dieses Planjahr"},
    "ongoing": {"en": "ongoing", "de": "laufend"},
}

# ── notes: what could not be checked, or that nothing stands out ─────────────────────────────────────────────────
NOTES: dict[str, dict[str, str]] = {
    "note.nothing_stands_out": {
        "en": "Nothing stands out: none of the checks found a store, segment or stock position that needs action right now.",
        "de": "Nichts fällt auf: keine der Prüfungen hat einen Standort, ein Segment oder einen Bestand gefunden, der jetzt "
              "Handlungsbedarf hat.",
    },
    "note.nothing_in_checks_run": {
        "en": "None of the checks that could run found anything that needs action.",
        "de": "Keine der Prüfungen, die durchgeführt werden konnten, hat etwas gefunden, das Handlungsbedarf hat.",
    },
    "note.no_inventory": {
        "en": "Stock data has not been loaded, so stock transfers, aged stock and demand-versus-stock checks were skipped.",
        "de": "Es wurden keine Bestandsdaten geladen, daher wurden Bestandsverlagerungen, Standzeiten und der Abgleich von "
              "Nachfrage und Bestand übersprungen.",
    },
    "note.no_targets": {
        "en": "No store sales targets are loaded, so the ahead-of-plan and behind-plan checks were skipped.",
        "de": "Es sind keine Verkaufsziele je Standort geladen, daher wurden die Prüfungen auf Planabweichung übersprungen.",
    },
    "note.single_store": {
        "en": "Only one store is in the data, so comparisons between stores (discounting, finance share, closing speed) were skipped.",
        "de": "Es ist nur ein Standort in den Daten, daher wurden Vergleiche zwischen Standorten (Rabatte, Finanzierungsanteil, "
              "Abschlussdauer) übersprungen.",
    },
    "note.few_stores": {
        "en": "Fewer than five stores have enough sales to compare, so the closing-speed check was skipped.",
        "de": "Weniger als fünf Standorte haben genug Verkäufe für einen Vergleich, daher wurde die Prüfung der Abschlussdauer "
              "übersprungen.",
    },
    "note.velocity_withheld": {
        "en": "A store takes much longer than the others to close sales, but what that costs cannot be measured from this data, so "
              "no amount is shown. Store Performance lists the days to close for every store.",
        "de": "Ein Standort braucht deutlich länger als die anderen bis zum Verkaufsabschluss, doch was das kostet, lässt sich aus "
              "diesen Daten nicht messen, daher wird kein Betrag gezeigt. Unter Standort-Performance sind die Tage bis zum "
              "Abschluss für jeden Standort aufgeführt.",
    },
    "note.short_history": {
        "en": "Less than 14 months of sales history, so the demand-trend checks were skipped.",
        "de": "Weniger als 14 Monate Verkaufshistorie, daher wurden die Nachfrage-Trendprüfungen übersprungen.",
    },
}

MIN_HISTORY_MONTHS = 14
MIN_TARGET_UNITS = 250
MIN_VELOCITY_UNITS = 150
MIN_VELOCITY_STORES = 5


def _lang() -> str:
    return "de" if is_de() else "en"


def render(key: str, **values) -> dict[str, str]:
    """
    The four sentences of a play (title, detail, money, why), in the current language. An unknown key or a missing value raises:
    it is a code bug, not a data problem.
    """
    entry = CATALOG[key][_lang()]
    return {part: entry[part].format(**values) for part in PARTS}


def horizon(key: str) -> str:
    return HORIZONS[key][_lang()]


def note(key: str) -> str:
    return NOTES[key][_lang()]


def coverage_notes(*, has_stock: bool, scorecard: pd.DataFrame, history_months: int, plays_found: int,
                   velocity_withheld: bool = False) -> list[str]:
    """
    Keys of the notes to show with the plays: which checks could not run (and why), and, when no play fired, whether that
    means "nothing stands out" or only "nothing in the checks that could run". Never returns nothing when nothing was found.
    """
    keys: list[str] = []
    if not has_stock:
        keys.append("note.no_inventory")

    stores = 0 if scorecard is None else len(scorecard)
    targets = 0
    if stores and "annual_target_units" in scorecard.columns:
        targets = int((scorecard["annual_target_units"].fillna(0) >= MIN_TARGET_UNITS).sum())
    if targets == 0:
        keys.append("note.no_targets")

    if stores < 2:
        keys.append("note.single_store")
    else:
        comparable = 0
        if "avg_days_to_close" in scorecard.columns and "units_sold" in scorecard.columns:
            d = scorecard.dropna(subset=["avg_days_to_close"])
            comparable = int((d["units_sold"] >= MIN_VELOCITY_UNITS).sum())
        if comparable < MIN_VELOCITY_STORES:
            keys.append("note.few_stores")

    if history_months < MIN_HISTORY_MONTHS:
        keys.append("note.short_history")
    if velocity_withheld:
        keys.append("note.velocity_withheld")

    if plays_found == 0:
        keys.append("note.nothing_in_checks_run" if keys else "note.nothing_stands_out")
    return keys
