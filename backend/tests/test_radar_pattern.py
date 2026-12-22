import numpy as np
import pytest

from news2alert.radar.pattern import WINDOW, PatternModel, windows


def ordinary(n=1500, seed=0):
    rng = np.random.default_rng(seed)
    return rng.normal(0, 1, (n, WINDOW, 2))


@pytest.fixture(scope="module")
def model():
    return PatternModel.train(ordinary())


def test_ordinary_windows_are_not_rare(model):
    rarity = [model.rarity(w) for w in ordinary(200, seed=5)]
    assert np.median(rarity) == pytest.approx(0.5, abs=0.12)
    assert np.mean(np.array(rarity) > 0.99) < 0.05


def test_an_extreme_window_is_rare(model):
    strange = ordinary(1, seed=9)[0]
    strange[-3:] = (9, 6)
    assert model.rarity(strange) > 0.995


def test_too_little_history_gives_no_model():
    assert PatternModel.train(ordinary(50)) is None


def test_a_window_with_holes_gives_no_answer(model):
    holes = np.zeros((WINDOW, 2))
    holes[3, 0] = np.nan
    assert model.rarity(holes) is None


def test_windows_stay_inside_one_day():
    moves, volumes = np.zeros((3, 25)), np.zeros((3, 25))
    moves[0, -1] = 7
    cut = windows(moves, volumes)
    assert cut.shape == (3 * (25 - WINDOW + 1), WINDOW, 2)
    assert (cut[:, :, 0] == 7).sum() == 1
