# PredictaX presentation, version 2

Open `index.html` in Chrome or Edge. No server, no install. Everything it needs is in `assets/`.
Version 1 is untouched in `../presentation/`.

One click or key press loads one slide completely. Nothing waits for a second click.

## Flow (16 slides, about 25 minutes)

| # | Slide | Layout |
|---|---|---|
| 1 | Logo reveal | Full-bleed |
| 2 | Trailer (92 s; holds on the logo at the end) | Full-bleed |
| 3 | Every decision rests on a prediction about next quarter | Simple |
| 4 | Five decisions, seven dashboards (which dashboard answers which decision) | Simple |
| 5 | Decision 1, What to stock: Inventory & Placement | Product layout, tab highlighted |
| 6 | Decision 2, Which customers to call: Customer Intelligence | Product layout |
| 7 | Decision 3, Which stores need help: Store Performance | Product layout |
| 8 | Decision 3, Which stores need help: Comparative Analytics | Product layout |
| 9 | Decision 4, How to plan the quarter: Demand Forecasting | Product layout |
| 10 | Decision 4, How to plan the quarter: Executive Overview | Product layout |
| 11 | Decision 5, How to read the market: Market Sentiment | Product layout |
| 12 | Under the hood | Simple |
| 13 | Challenges: choosing the right AI/ML model, and PostgreSQL row-level security | Simple |
| 14 | Similar products in the market (capability comparison) | Simple |
| 15 | Questions | Simple |
| 16 | Thank you (logo) | Full-bleed |

Slides 5 to 11 follow the five decisions from slide 3. The trailer already covers the three groups (know where you stand, see what's coming, act on it), so the deck does not repeat them.

## Before you present

1. In `index.html`, near the top of the `<script>`, set `LIVE_URL` and add names to `TEAM`.
2. Press **P** for the presenter view (notes, timer, next slide) on your laptop; drag the audience window to the projector and press **F**.
3. Play the trailer once with sound. **M** mutes it.
4. Pre-load every dashboard in the live app and refresh the news once.

## Keys

| Key | Does |
|---|---|
| → Space Enter | Next slide |
| ← | Back |
| Space (trailer) | Play / pause |
| F | Fullscreen |
| P | Presenter view, synced with the audience window |
| G | Jump to any slide |
| L | Open the live app |
| B | Fallback clip from the trailer for the current tab |
| M | Mute / unmute trailer |
| T | Light / dark (product-layout slides) |
| N | Notes overlay |
| ? | Help |

## Editing

`index.html` is plain HTML. Each product tab is one `<section>` (search for `data-act=`); edit its text and the
`<img>` crops in `assets/screens/` directly.
