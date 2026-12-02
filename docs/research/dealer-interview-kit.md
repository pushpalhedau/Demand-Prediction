# Dealer interview kit (Phase 1)

Use with `customer-discovery.md` (role map, outreach message, full question bank). This page is the short version to run
a call with: who, how long, what to ask, what to ask them to send, and how to decide afterwards.

**Goal:** find out whether dealers decide stock and orders mostly by gut feel and spreadsheets, what a wrong call costs
them, and whether they would share sales history. Learn, do not sell. Ask about the past, not the future.

**Target:** at least 5 conversations: 3 in the USA, 2 in Europe (suggest Germany and one of UK / France / Spain).
Mix roles: at least one owner or general manager, one inventory or ordering manager, one used-car manager, one finance
controller.

## 1. The 30-minute call

| Min | Step | Ask |
|---|---|---|
| 0-3 | Frame | "I'm building analytics for dealer groups. I'm learning how stock decisions really get made before I build the wrong thing. Not a sales call." |
| 3-8 | Their last order | "Walk me through the last time you decided what to order or stock. Who was involved, what did you look at, how long did it take?" |
| 8-14 | The tools | "What do you open to decide? DMS, spreadsheets, OEM portal, a vendor report? What do you wish it told you?" Ask them to show it if they will. |
| 14-20 | The cost of being wrong | "Last time you had too much of something, what did it cost? Too little? How do you measure it: days' supply, floorplan interest, aged stock, lost deals?" |
| 20-25 | Forecasting today | "Does anyone forecast demand? How far ahead, how accurate, how do you know?" Do not pitch a number. |
| 25-29 | Data | "If a tool needed 2 years of monthly sales and current stock, how would you get that, and who would have to approve sharing it?" |
| 29-30 | Close | "Can I come back with what I learn from other dealers?" Ask for one introduction. |

Listen for: the actual spreadsheet, the actual number they track, a specific story of a bad order. Those are worth more
than any opinion about whether the idea is good.

## 2. What to ask them to send (only if they offer)

Aggregate data only. **No customer names, emails, phone numbers or addresses** (GDPR, CCPA).

| Item | Detail |
|---|---|
| Monthly new-vehicle sales | Units and revenue, by brand and model or variant, last 24-36 months |
| Current stock | Units by brand and variant, age in days, floorplan cost per unit per day if known |
| Orders | What was ordered and when, if available, so a past recommendation can be compared with the real order |
| Context | Store count, brands carried, any major events (new franchise, store closure) |

Do not accept personal data. If a file contains it, ask for a new export.

## 3. What to show (only after they have talked)

One screen: the Demand Forecasting tab with the measured-accuracy panel. Ask: "If this were your data, would you trust it?
What would make you trust it? What would you do with it on Monday?" Do not defend the numbers; write down every
objection.

## 4. Notes template (one per call)

```
Date / market / role / group size / brands:
Last order decision: who, what they looked at, how long:
Tools used (and screenshots if allowed):
Cost of a wrong call (their own words and numbers):
Forecasting today (who, how far ahead, how accurate):
Would they share 24-36 months of aggregate sales + stock? (yes / no / needs approval from X):
Objections to the forecast panel:
Their metrics (days' supply, floorplan, aged stock, turn, gross per unit, other):
Introductions offered:
One quote worth keeping:
```

## 5. Decide after 5 calls

| Signal | Count (of 5) | If most say yes |
|---|---|---|
| "We decide mostly by gut feel and spreadsheets" | | Gap is real: continue with the recommendation step |
| A bad order cost them real money they can name | | Frame outputs in that money |
| They would share aggregate history | | Plan a shadow-mode pilot |
| They use a vendor tool that already does this well | | Narrow the scope or change the user |
| They would act on a stock recommendation | | Build Phase 2 step 5 as they describe it |

Rule of thumb: 3 of 5 saying yes to the first and third rows is a green light. Fewer than 2 means change the user or the
decision before building more.
