import pytest
from src.domain.entities.phase2_foundations import wilson_lower_bound

pytestmark = [pytest.mark.regression, pytest.mark.cheap_grader]


def test_wilson_promotion_threshold_does_not_regress():
    assert wilson_lower_bound(50, 50) >= 0.90
    assert wilson_lower_bound(40, 50) < 0.90
