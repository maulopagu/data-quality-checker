import pytest

from dq.load import load
from generate_data import generate


@pytest.fixture(scope="session")
def generated(tmp_path_factory):
    """A generated data folder and its manifest. Tests must not change it."""
    out_dir = tmp_path_factory.mktemp("data")
    return out_dir, generate(out_dir)


@pytest.fixture(scope="session")
def loaded(generated):
    return load(generated[0])


@pytest.fixture(scope="session")
def expected_failures(generated):
    """{(source, date, check_name): rows_failed} for every planted error."""
    return {
        (e["source"], e["date"], e["check_name"]): len(e["rows"])
        for e in generated[1]["errors"]
    }
