# Edge Sheet

DRAFT: needs owner approval. A data and discipline tool, not a guarantee of profit.

Pulls each day's games and DraftKings lines, predicts every game, saves the prediction before the start, and grades it against the odds. It recommends a bet only in a league where it has proven it beats the odds. No league has proven that so far.

## Files

- `pull_games.py`: games, scores and lines from ESPN's public feed (unofficial, no key) for NHL, NBA, WNBA, NCAA men and women, MLB and NFL.
- `injuries.py`: injury lists. Only NBA and WNBA ratings are adjusted, by a rough estimate. Tested on 1,093 NBA games of last season (rebuilt from box scores), it cut the model's log loss from 0.5906 to 0.5813. WNBA is untested.
- `model.py`: the points ratings, the prediction log and the pick rules. `python3 model.py scorecard` shows each league's status.
- `track.py`: the permanent record in `log/`, grading, and the proof lock.
- `build_page.py` and `page_template.html`: the page.
- `tune.py`, `pull_history.py`, `season_ratings.py`: tuning on last season.
- `bet_math.py`: odds math and a manual bet log. `gap_analysis.py`: an older study of the retired Elo model.
- `tests/`: `python3 -m unittest discover tests`. Rules for changes are in `CLAUDE.md`.

## Model

Each team has a rating in points (goals for the NHL). Predicted margin = home rating - away rating + home edge, minus a back-to-back penalty (NBA, NHL). Ratings move after every game; part of last season's rating carries over. Ratings use games from October 1 (September 1 for the NFL).

## Proof lock

A league gets picks only after 100 or more finished games predicted live, and only if mixing the model into the odds beats the odds alone on games it had not seen, by about two standard errors. Each game is graded with a weight fitted only on earlier games. A model with no edge passes this under about 1% of the time. Predictions logged before `track.CUTOVER` were replayed and never count.

## Pick rules

Edge 3 to 10 points, odds from -250 to +250, positive expected value, quarter Kelly capped at 2% of the bankroll.

## Known limits

- One sportsbook (DraftKings, through ESPN). No starting goalie or quarterback input, and no college injuries.
- The feed can change without notice. NCAA women's games rarely have lines.
- The settings were tuned on the 2025-26 season, so live results are the fair test.

Books build in roughly 4 to 5 percent margin and most bettors lose long term. Not financial advice. Problem gambling help: 1-800-GAMBLER.
