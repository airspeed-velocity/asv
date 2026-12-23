# Licensed under a 3-clause BSD style license - see LICENSE.rst

import os
import re
import sys

from asv import util
from asv.results import iter_results_for_machine

from . import tools
from .tools import get_default_environment_type


def test_continuous(capfd, basic_conf_2):
    tmpdir, local, conf, machine_file = basic_conf_2

    python = f"{sys.version_info[0]}.{sys.version_info[1]}"
    env_type = get_default_environment_type(conf, python)
    env_spec = ("-E", env_type + ":" + python)

    # Check that asv continuous runs
    tools.run_asv_with_conf(
        conf,
        'continuous',
        f"{util.git_default_branch()}^",
        '--show-stderr',
        '--bench=params_examples.track_find_test',
        '--bench=params_examples.track_param',
        '--bench=time_examples.TimeSuite.time_example_benchmark_1',
        '--attribute=repeat=1',
        '--attribute=number=1',
        '--attribute=warmup_time=0',
        *env_spec,
        _machine_file=machine_file,
    )

    text, err = capfd.readouterr()
    assert "SOME BENCHMARKS HAVE CHANGED SIGNIFICANTLY" in text
    assert "PERFORMANCE INCREASED" in text or "PERFORMANCE DECREASED" in text
    # Check output, but not the whole row
    pattern = r"params_examples\.track_find_test\(2\) \[orangutan\/\w+-py"
    assert re.search(pattern, text) is not None

    assert "params_examples.ClassOne" in text

    # Check rounds were interleaved (timing benchmark was run twice)
    assert re.search(
        r"For.*commit [a-f0-9]+ (<[a-z0-9~^]+> )?\(round 1/2\)", text, re.MULTILINE
    ), text

    result_found = False
    for results in iter_results_for_machine(conf.results_dir, "orangutan"):
        result_found = True
        stats = results.get_result_stats('time_examples.TimeSuite.time_example_benchmark_1', [])
        assert stats[0]['repeat'] == 2
    assert result_found


def _snapshot_results(results_dir):
    snapshot = {}
    for root, dirs, files in os.walk(results_dir):
        for name in dirs:
            path = os.path.join(root, name)
            snapshot[os.path.relpath(path, results_dir) + os.sep] = None
        for name in files:
            path = os.path.join(root, name)
            with open(path, "rb") as fp:
                snapshot[os.path.relpath(path, results_dir)] = fp.read()
    return snapshot


def test_continuous_quick_keeps_results_dir(capfd, basic_conf_2):
    tmpdir, local, conf, machine_file = basic_conf_2

    python = f"{sys.version_info[0]}.{sys.version_info[1]}"
    env_type = get_default_environment_type(conf, python)
    env_spec = ("-E", env_type + ":" + python)
    common = (
        'continuous',
        f"{util.git_default_branch()}^",
        '--bench=params_examples.track_find_test',
        '--no-only-changed',
        *env_spec,
    )

    tools.run_asv_with_conf(conf, *common, _machine_file=machine_file)

    # Trailing whitespace marks each file, so any rewrite changes its bytes.
    for root, dirs, files in os.walk(conf.results_dir):
        for name in files:
            with open(os.path.join(root, name), "ab") as fp:
                fp.write(b"\n\n")
    before = _snapshot_results(conf.results_dir)
    assert any(name.endswith(".json") for name in before)
    results_dir = conf.results_dir
    capfd.readouterr()

    tools.run_asv_with_conf(conf, *common, '--quick', _machine_file=machine_file)
    text, err = capfd.readouterr()

    assert conf.results_dir == results_dir
    assert _snapshot_results(conf.results_dir) == before
    assert "params_examples.track_find_test" in text
    assert (
        "SOME BENCHMARKS HAVE CHANGED SIGNIFICANTLY" in text
        or "BENCHMARKS NOT SIGNIFICANTLY CHANGED" in text
    )
