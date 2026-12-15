# Player Prop Finder

A research tool that compares player-prop odds across US sportsbooks, removes
each book's fee (the "vig"), and flags lines where one book's price is better
than what the rest of the market implies. It adds player context (recent games,
matchup history, defense rankings, injury reports), a parlay builder, and a log
of your bets so you can see whether the leads hold up over time.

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
- Shows leads only at the sportsbooks you choose (FanDuel by default)
- Stats panel: last 5 games, games against the opponent this season and last
  (NBA and NFL), defense rankings by position, and injury reports (NFL)
- Parlay builder with same-book and different-game rules
- My bets log: save leads, build parlays, or add bets you placed yourself,
  paper or real
- "Check results" marks your bets Won, Lost, or Push from box scores
- Tracks closing line value with `track.py`
- - Hit-rate board for NFL and NBA: every FanDuel prop with last-10 and season hit
  rates, opposing defense rank, injuries, teammates out, and (NBA) minutes and
  rest, plus a simple lean rating. It is a research view, and the ratings are a
  formula, not a guarantee. NBA injuries come from ESPN's unofficial public list.

## Setup (Windows)

1. Download this project (green Code button, then Download ZIP) and unzip it.
2. Double-click `start.bat`. If Windows warns that it's an unknown app, click
   "More info", then "Run anyway". It is just a text file you can read.
3. If Python isn't installed, the window tells you how to get it (free, about
   5 minutes). On the first screen of the installer, check the box
   "Add python.exe to PATH".
4. The first time, it asks for a free key from https://the-odds-api.com
   (500 credits per month). Paste it in. It installs what it needs and opens
   the page in your browser.

Never share your `.env` file or post your key anywhere. Everyone who uses this
needs their own key, and each person's credits are separate.

**To stop it:** click **Stop app** on the page, double-click `stop.bat`, or
close the black window.

**Optional keyboard shortcuts:** right-click `start.bat`, choose Send to, then
Desktop (create shortcut), then open the shortcut's Properties and click in the
"Shortcut key" box. Do the same for `stop.bat`. Leave the shortcuts on the
Desktop, because hotkeys stop working if the shortcut is moved.

**Mac or Linux:** there is no one-click launcher yet. Install Python 3.9 or
newer, run `python3 -m pip install -r requirements.txt`, create a file named
`.env` containing `ODDS_API_KEY=your_key_here`, then run `python3 app.py` and
open http://localhost:8000.

## Using it

- **Refresh odds** pulls fresh lines. This spends API credits.
- **Demo rows** show fake leads so you can try the page for free.
- **Stats** opens a player's recent games, matchup history, defense ranking,
  and injury report.
- **Log bet** saves a lead to My bets.
- **Parlay** boxes build a parlay from leads at one sportsbook, in different
  games. Legs from the same game are blocked because they move together.
- **My books** chooses which sportsbooks to show. Set your defaults in
  `config.py` (`MY_BOOKS`, which starts as FanDuel).
- **Check results** settles your pending bets after the games end.
- **Add a bet I placed myself** logs bets the tool didn't suggest.
- Sorting, bankroll changes, and the My bets section cost no credits.

## Email (optional)

The tool can email you your results and the board's picks, and send picks to
friends. For Gmail: turn on 2-Step Verification, create an app password at
myaccount.google.com/apppasswords, then add these lines to your .env file and
restart the app:

    EMAIL_ADDRESS=you@gmail.com
    EMAIL_APP_PASSWORD=your16characterpassword
    EMAIL_TO=you@gmail.com,friend@example.com

Never share your .env file. Use "Email my results" under My bets and "Email
these picks" on the Hit-rate board.
## Credits

The Odds API charges 1 credit per prop type per game. A refresh costs about
`MAX_GAMES x number of prop types` (15 credits with the defaults). The page
shows your remaining balance. Refresh on game days only, and lower
`MAX_GAMES` in `config.py` to spend less. Stats, injuries, and results come
from free sources and cost no credits.

## Settings

Everything lives in `config.py`: your sportsbooks, which props to search, how
many games to check, how many books must agree, and the minimum and maximum
edge.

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
- Parlay math assumes the legs are independent. Each leg's estimate is noisy,
  and the noise multiplies across legs, so parlays swing a lot. Many
  sportsbooks refund a leg if a player doesn't play and re-price the rest.
- NBA and NFL stats use the unofficial `nba_api` package and the nflverse data
  (`nflreadpy`). Either can break or be rate limited.
- Injury reports are NFL only. They update Wednesday to Friday, and the final
  inactive list comes about 90 minutes before kickoff.
- Check results needs the stats sources to have posted the game. NFL data can
  take until the next day. If a player didn't play, mark the bet Push yourself.
- Offshore sportsbooks are generally not licensed by US states. Check what is
  legal where you live.
- NFL props are often too thin to produce leads until game day.
- Sportsbooks may limit accounts that win consistently.

## Data and terms

You use your own API key. Do not redistribute odds data pulled from The Odds
API. Follow their terms of service. Your bet log and saved odds stay on your
computer and are not part of this repository.