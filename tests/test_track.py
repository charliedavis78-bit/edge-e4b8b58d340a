"""Checks on the money gate: the proof lock, grading, saving and the pick rules. Standard library only.

  python3 -m unittest discover tests
"""
import csv
import math
import random
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import model  # noqa: E402
import pull_games  # noqa: E402
import track  # noqa: E402
import tune  # noqa: E402

LIVE = "2026-11-20T00:00:00Z"  # after track.CUTOVER


def game(gid, home="A", away="B", start="2026-11-20T01:00Z", done=0, hs=None, as_=None, hml="-110", aml="-110", lg="NHL", day=None):
    g = {c: None for c in pull_games.COLUMNS}
    g.update(game_id=gid, league=lg, game_date=day or start[:10], start_time_utc=start, status="x", completed=done,
             home_team=home, away_team=away, home_score=hs, away_score=as_, home_ml=hml, away_ml=aml,
             neutral_site=0, pulled_at="x")
    return g


class Db(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        p = Path(self.dir.name)
        for target, value in ((pull_games, p), ):
            mock.patch.object(target, "DATA_DIR", value).start()
        mock.patch.object(model, "DB", p / "games.db").start()
        mock.patch.object(track, "LOG", p / "log").start()
        self.addCleanup(mock.patch.stopall)
        self.addCleanup(self.dir.cleanup)
        self.path = str(p / "games.db")

    def con(self):
        c = sqlite3.connect(self.path)
        self.addCleanup(c.close)
        track.ensure(c)
        return c


def lock_db(rows):
    """rows: (model prob, market prob, home won). Returns a connection ready for league_status."""
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE games (%s)" % ", ".join(pull_games.COLUMNS))
    track.ensure(c)
    for i, (m, k, y) in enumerate(rows):
        c.execute("INSERT INTO games (game_id, start_time_utc, completed, home_team, away_team, home_score, away_score) VALUES (?,?,1,'A','B',?,?)",
                  (str(i), "%06d" % i, int(y), 1 - int(y)))
        c.execute("INSERT INTO predictions (game_id, league, logged_at, market_prob, model_prob, home_team) VALUES (?,'NHL',?,?,?,'A')", (str(i), LIVE, k, m))
    return c


class ProofLock(unittest.TestCase):
    def test_thresholds_have_not_moved(self):
        self.assertEqual((track.MIN_GRADED, track.MIN_GAIN, track.MIN_Z, track.WARMUP, track.CUTOVER),
                         (100, 0.003, 2.0, 30, "2026-11-12T11:47:28Z"))

    def test_worthless_model_almost_never_passes(self):
        rng, passed, n = random.Random(1), 0, 400
        for _ in range(n):
            rows = []
            for _ in range(200):
                x = rng.gauss(0, 0.7)
                k = 1 / (1 + math.exp(-x))
                rows.append((1 / (1 + math.exp(-(x + rng.gauss(0, 0.5)))), k, rng.random() < k))
            passed += track.league_status(lock_db(rows))["NHL"]["proven"]
        self.assertLessEqual(passed, 8)  # 2% of 400: allows for luck around the documented rate of under 1%

    def test_strong_model_does_pass(self):
        rng, rows = random.Random(2), []
        for _ in range(600):
            x = rng.gauss(0, 1.5)
            truth = 1 / (1 + math.exp(-x))
            rows.append((truth, 0.5, rng.random() < truth))
        self.assertTrue(track.league_status(lock_db(rows))["NHL"]["proven"])

    def test_weight_never_sees_the_game_it_grades(self):
        """Changing the result of the last game must not change the gain measured on earlier games."""
        rng = random.Random(3)
        rows = [(rng.uniform(.3, .7), rng.uniform(.3, .7), rng.random() < .5) for _ in range(120)]
        gain = lambda r: track.league_status(lock_db(r))["NHL"]["gain"] * (len(r) - track.WARMUP)
        before = gain(rows[:-1])
        for y in (True, False):
            m, k, _ = rows[-1]
            full = gain(rows[:-1] + [(m, k, y)])
            best = max(abs(track._ll(k, y) - track._ll(track.blend(m, k, w), y)) for w in track.WEIGHTS)
            self.assertLessEqual(abs(full - before), best + 0.02)  # only the last game's own gain (plus rounding)

    def test_replayed_rows_do_not_count(self):
        c = lock_db([(.9, .5, True)] * 150)
        c.execute("UPDATE predictions SET logged_at = '2026-11-12T11:47:27Z'")
        s = track.league_status(c)["NHL"]
        self.assertEqual((s["n"], s["replay"], s["proven"]), (0, 150, False))


class Grading(Db):
    def test_swapped_home_and_away_is_graded_by_team(self):
        pull_games.save_db([game("1", "B", "A", done=1, hs=1, as_=5)])  # ESPN now lists A as away; A won
        c = self.con()
        c.execute("INSERT INTO predictions (game_id, league, logged_at, market_prob, model_prob, home_team) VALUES ('1','NHL',?,.8,.8,'A')", (LIVE,))
        self.assertAlmostEqual(track.league_status(c)["NHL"]["market"], round(-math.log(.8), 4))

    def test_old_rows_without_a_team_grade_as_before(self):
        pull_games.save_db([game("1", "B", "A", done=1, hs=1, as_=5)])
        c = self.con()
        c.execute("INSERT INTO predictions (game_id, league, logged_at, market_prob, model_prob) VALUES ('1','NHL',?,.8,.8)", (LIVE,))
        self.assertAlmostEqual(track.league_status(c)["NHL"]["market"], round(-math.log(.2), 4))

    def test_lines_are_dropped_when_the_teams_swap(self):
        pull_games.save_db([game("1", "A", "B", hml="-200", aml="+170")])
        pull_games.save_db([game("1", "B", "A", hml=None, aml=None)])
        self.assertIsNone(self.con().execute("SELECT home_ml FROM games").fetchone()[0])

    def test_lines_are_kept_when_they_do_not(self):
        pull_games.save_db([game("1", "A", "B", hml="-200", aml="+170")])
        pull_games.save_db([game("1", "A", "B", hml=None, aml=None, done=1, hs=2, as_=1)])
        self.assertEqual(self.con().execute("SELECT home_ml FROM games").fetchone()[0], "-200")


class Saving(Db):
    def at(self, **kw):
        return (datetime.now(timezone.utc) + timedelta(**kw)).strftime("%Y-%m-%dT%H:%MZ")

    def test_nothing_is_saved_at_or_after_the_start(self):
        pull_games.save_db([game("past", start=self.at(minutes=-5)), game("now", start=self.at()), game("later", start=self.at(minutes=5))])
        model.cmd_log(None)
        self.assertEqual([r[0] for r in self.con().execute("SELECT game_id FROM predictions")], ["later"])

    def test_graded_rows_survive_a_second_run(self):
        pull_games.save_db([game("1", start=self.at(minutes=5))])
        model.cmd_log(None)
        c = self.con()
        before = c.execute("SELECT * FROM predictions").fetchall()
        c.execute("UPDATE games SET completed = 1, home_score = 1, away_score = 0")
        c.commit()
        model.cmd_log(None)
        self.assertEqual(before, c.execute("SELECT * FROM predictions").fetchall())

    def test_restored_weak_flag_is_read_as_a_number(self):
        pull_games.save_db([game("1", done=1, hs=1, as_=0), game("2", done=1, hs=1, as_=0)])
        c = self.con()
        for gid, flag in (("1", 0), ("2", 1)):
            c.execute("INSERT INTO picks_log VALUES (?,'A','NHL','B','x','+100',55.0,50.0,5.0,?,'x')", (gid, flag))
        track.export(c)
        c.execute("DELETE FROM picks_log")
        track.restore(c)
        self.assertEqual(sorted(r["weak"] for r in track.results(c)["recent"]), [False, True])

    def test_export_then_restore_changes_nothing(self):
        c = self.con()
        c.execute("INSERT INTO predictions VALUES ('1','NHL',?,NULL,NULL,0.51,0.52,'A')", (LIVE,))
        track.export(c)
        first = (track.LOG / "predictions.csv").read_text()
        c.execute("DELETE FROM predictions")
        track.restore(c)
        track.export(c)
        self.assertEqual(first, (track.LOG / "predictions.csv").read_text())
        self.assertEqual(next(csv.reader(first.splitlines())), track.PRED_COLS)


class PickRules(Db):
    def test_limits_have_not_moved(self):
        self.assertEqual((model.MIN_EDGE, model.MAX_EDGE, model.MAX_DOG, model.MAX_FAV, model.MAX_STAKE), (0.03, 0.10, 250, -250, 0.02))

    def picks(self, prob, hml, aml, w=0.5):
        day = date.today().isoformat()
        played = [game("p%d" % i, start="%sT00:00Z" % (date.today() - timedelta(days=1)).isoformat(), done=1, hs=1, as_=0) for i in range(12)]
        pull_games.save_db(played + [game("1", start=day + "T23:59Z", hml=hml, aml=aml)])
        with mock.patch.object(track, "league_status", return_value={"NHL": {"w": w}}), mock.patch.object(model, "win_prob", return_value=prob), \
                mock.patch.object(model, "season_first_day", return_value=""):
            return model.find_picks(self.con(), [day], 500)[0]

    def test_good_edge_is_picked_and_stake_is_capped(self):
        p = self.picks(0.62, "+105", "-125", w=0.5)
        self.assertEqual([x["team"] for x in p], ["A"])
        self.assertLessEqual(p[0]["stake"], model.MAX_STAKE)

    def test_unproven_league_makes_no_picks(self):
        self.assertEqual(self.picks(0.62, "+105", "-125", w=0.0), [])

    def test_small_edge_huge_edge_and_long_shot_are_refused(self):
        self.assertEqual(self.picks(0.50, "+105", "-125"), [])
        self.assertEqual(self.picks(0.90, "+105", "-125"), [])
        self.assertEqual(self.picks(0.35, "+300", "-380"), [])


class Engine(unittest.TestCase):
    def test_tuner_and_model_use_the_same_ratings(self):
        rng, rows = random.Random(4), []
        for i in range(200):
            h, a = rng.sample("ABCDEF", 2)
            rows.append(game(str(i), h, a, done=1, hs=rng.randint(0, 6), as_=rng.randint(7, 9) if rng.random() < .5 else -1,
                             day=(date(2026, 10, 5) + timedelta(days=i // 3)).isoformat()))
        p = model.PARAMS["NHL"]
        with mock.patch.object(model, "START", {}), mock.patch.object(model, "season_first_day", return_value=""):
            r, _ = model.run_ratings(rows)
        _, t, _, _ = tune.run(rows, p["hca"], p["k"], p["scale"], p["rest"], p["cap"])
        self.assertEqual({k[1]: v for k, v in r.points.items()}, t)

    def test_games_before_the_season_do_not_move_ratings(self):
        with mock.patch.object(model, "START", {}), mock.patch.object(model, "season_first_day", return_value="2026-10-01"):
            r, _ = model.run_ratings([game("1", done=1, hs=9, as_=0, day="2026-09-30")])
        self.assertEqual(dict(r.points), {})

    def test_season_start_dates(self):
        f = model.season_first_day
        self.assertEqual((f("NHL", date(2026, 2, 1)), f("NFL", date(2026, 8, 15)), f("MLB", date(2026, 7, 1))), ("2025-10-01", "2026-09-01", ""))


if __name__ == "__main__":
    unittest.main()
