import pytest

@pytest.mark.parametrize("qty", range(1, 13))
def test_total(qty):
    assert sum([5] * qty) == 5 * qty
