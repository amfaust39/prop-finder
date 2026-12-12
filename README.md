# Player Prop Finder

A research tool that compares player-prop odds across US sportsbooks, removes
each book's fee (the "vig"), and flags lines where one book's price is better
than what the rest of the market implies. It adds player context (recent games,
matchup history, defense rankings, injury reports) and logs your bets so you can
see whether the leads hold up over time.

**This is a research tool, not betting advice.** Leads are not guaranteed
profits. Odds move fast, and any single bet can lose. Only bet where it is
legal, only if you are of legal age, and only with money you can afford to
lose. If gambling stops being fun, call 1-800-GAMBLER.

## What it does

- Pulls player props from many US books through The Odds API (NBA and NFL)
- Estimates a fair price from the other books (median of no-vig probabilities)
- Flags bets with a +3% to +8% edge, with safety filters against bad data
- Suggests a stake using quarter Kelly, capped at 2% of your bankroll
- Shows when each game starts and hides games that already began
- Lets you choose which sportsbooks to show leads for
- Stats panel: last 5 games, games against the opponent this season and last
  (NBA and NFL), defense rankings by position, and injury reports (NFL)
- My bets log: save leads or add bets you placed yourself, paper or real
- "Check results" marks your bets Won, Lost, or Push from box scores
- Tracks closing line value with `track.py`

## Setup

1. Install Python 3.9 or newer from python.org. On Windows, check
   "Add Python to PATH" during install.
2. Get a free API key at https://the-odds-api.com (500 credits per month).
3. Download this project and open a terminal in its folder.
4. Install the requirements:

   ```
   python -m pip install -r requirements.txt
   ```

5. Copy `.env.example` to a new file named `.env` and put your key in it:

   ```
   ODDS_API_KEY=your_key_here
   ```

   Never share your `.env` file or post your key anywhere.

## Run it

```
python app.py
```

Then open http://localhost:8000 in your browser. The page runs only on your
own computer.

- **Refresh odds** pulls fresh lines. This spends API credits.
- **Demo row** shows a fake lead so you can try the page for free.
- **Stats** opens a player's recent games. **Log bet** saves a lead.
- **My books** hides leads at sportsbooks you can't or don't use.
- **Check results** settles your pending bets after the games end.
- Sorting, bankroll changes, and the My bets section cost no credits.

## Credits

The Odds API charges 1 credit per prop type per game. A refresh costs about
`MAX_GAMES x number of prop types` (15 credits with the defaults). The page
shows your remaining balance. Refresh on game days only, and lower
`MAX_GAMES` in `config.py` to spend less. Stats, injuries, and results come
from free sources and cost no credits.

## Settings

Everything lives in `config.py`: which props to search, how many games to
check, how many books must agree, and the minimum and maximum edge.

## Other tools

- `python track.py close` pulls closing prices shortly before tip-off (run it
  15 to 40 minutes before games). `python track.py report` shows how your
  leads compared to the closing price.
- `python stats_nfl.py injuries` lists players on the latest NFL injury report.

## Limits to know about

- Props have no single sharp book, so the fair price is an estimate from the
  other books. Treat every lead as something to check, not a sure thing.
- Before betting, confirm the player is active and the price still matches at
  the sportsbook.
- NBA and NFL stats use the unofficial `nba_api` package and the nflverse data
  (`nflreadpy`). Either can break or be rate limited.
- Injury reports are NFL only. They update Wednesday to Friday, and the final
  inactive list comes about 90 minutes before kickoff.
- Check results needs the stats sources to have posted the game. NFL data can
  take until the next day. If a player didn't play, mark the bet Push yourself.
- Offshore sportsbooks are generally not licensed by US states. Check what is
  legal where you live, and use the My books filter to hide books you can't use.
- NFL props are often too thin to produce leads until game day.
- Sportsbooks may limit accounts that win consistently.

## Data and terms

You use your own API key. Do not redistribute odds data pulled from The Odds
API. Follow their terms of service. Your bet log and saved odds stay on your
computer and are not part of this repository.