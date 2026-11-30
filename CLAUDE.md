# Edge Sheet: rules for anyone changing this repo

This repo is public. Keep names, accounts, private links and personal details out of it.

## Never

- Loosen the proof lock (`track.py`: MIN_GRADED 100, MIN_GAIN 0.003, MIN_Z 2.0, WARMUP 30), or fit the blend weight on games it is graded on.
- Move `track.CUTOVER`, count replayed rows, or edit a graded row.
- Save a prediction at or after its game's start.
- Loosen the pick limits: odds -250 to +250, edge 3 to 10 points, quarter Kelly capped at 2% of the bankroll.
- Hide the 0-8 record. It came from the retired Elo model.

## Before a push

1. `python3 -m unittest discover tests` (Python 3.11, standard library only).
2. Any model or rating change: test on last season with `tune.py`, and compare log loss with the market.
   ESPN keeps past opening and closing odds at
   `sports.core.api.espn.com/v2/sports/<sport>/leagues/<league>/events/<id>/competitions/<id>/odds`.
3. Run the refresh in a copy of the repo, not in a clone you push from.
4. The owner approves each push.
5. If the history rebuild, leagues or steps in `.github/workflows/refresh.yml` change, change the owner's phone-page routine
   the same day, run both, and compare their data.

## How a refresh runs

`track.py restore`, `pull_games.py`, `injuries.py`, `model.py log`, `track.py save`, `build_page.py --site`.
`track.py save` writes the permanent record in `log/`. Building the page never writes it.
