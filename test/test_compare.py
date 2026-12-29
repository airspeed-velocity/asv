# Licensed under a 3-clause BSD style license - see LICENSE.rst
import os
import re
import shutil
import textwrap
from os.path import abspath, dirname, join

import pytest

from asv import config, util
from asv.commands.compare import (
    Compare,
    _format_param_for_display,
    _is_result_better,
    unroll_result,
)

from . import tools

try:
    import hglib
except ImportError:
    hglib = None

from .tools import WIN

MACHINE_FILE = abspath(join(dirname(__file__), 'asv-machine.json'))


def test_format_param_for_display_collapses_whitespace():
    """Regression for #1393: multiline parameter repr must not break markdown tables."""
    multiline = "AnnData(\n    obs: 'a'\n    var: 'b'\n)"
    assert '\n' not in _format_param_for_display(multiline)
    assert _format_param_for_display(multiline) == "AnnData( obs: 'a' var: 'b' )"

    names = [
        n
        for n, _ in unroll_result(
            'suite.bench',
            [[multiline]],
            [1.0],
        )
    ]
    assert len(names) == 1
    assert '\n' not in names[0]
    assert names[0].startswith('suite.bench(')


REFERENCE = """
All benchmarks:

| Change   | Before [22b920c6]    | After [fcf8c079]    | Ratio   | Benchmark (Parameter)                         |
|----------|----------------------|---------------------|---------|-----------------------------------------------|
| !        | n/a                  | failed              | n/a     | params_examples.ParamSuite.track_value        |
|          | failed               | failed              | n/a     | time_AAA_failure                              |
|          | n/a                  | n/a                 | n/a     | time_AAA_skip                                 |
|          | 1.00±1s              | 3.00±1s             | ~3.00   | time_ci_big                                   |
| +        | 1.00±0s              | 3.00±0s             | 3.00    | time_ci_small                                 |
| !        | 454μs                | failed              | n/a     | time_coordinates.time_latitude                |
|          | 1.00s                | 1.00s               | 1.00    | time_other.time_parameterized(1)              |
|          | 2.00s                | 4.00s               | 2.00    | time_other.time_parameterized(2)              |
| !        | 3.00s                | failed              | n/a     | time_other.time_parameterized(3)              |
| +        | 1.75ms               | 153ms               | 87.28   | time_quantity.time_quantity_array_conversion  |
| +        | 934μs                | 108ms               | 115.90  | time_quantity.time_quantity_init_array        |
|          | 83.6μs               | 55.4μs              | 0.66    | time_quantity.time_quantity_init_scalar       |
|          | 282μs                | 147μs               | 0.52    | time_quantity.time_quantity_scalar_conversion |
| +        | 1.31ms               | 7.75ms              | 5.91    | time_quantity.time_quantity_ufunc_sin         |
|          | 42                   | 42                  | 1.00    | time_secondary.track_value                    |
|          | 5.73m                | 5.73m               | 1.00    | time_units.mem_unit                           |
| +        | 125μs                | 3.81ms              | 30.42   | time_units.time_simple_unit_parse             |
|          | 1.64ms               | 1.53ms              | 0.93    | time_units.time_unit_compose                  |
| +        | 372μs                | 11.5ms              | 30.81   | time_units.time_unit_parse                    |
| -        | 69.1μs               | 18.3μs              | 0.27    | time_units.time_unit_to                       |
|          | 11.9μs               | 13.1μs              | 1.10    | time_units.time_very_simple_unit_parse        |
| +        | 1.00s                | 3.00s               | 3.00    | time_with_version_match                       |
| +        | 1.00s                | 3.00s               | 3.00    | time_with_version_mismatch_bench              |
| x        | 1.00s                | 3.00s               | 3.00    | time_with_version_mismatch_other              |
"""

REFERENCE_SPLIT = """
Benchmarks that have improved:

| Change   | Before [22b920c6]    | After [fcf8c079]    |   Ratio | Benchmark (Parameter)   |
|----------|----------------------|---------------------|---------|-------------------------|
| -        | 69.1μs               | 18.3μs              |    0.27 | time_units.time_unit_to |

Benchmarks that have stayed the same:

| Change   | Before [22b920c6]    | After [fcf8c079]    | Ratio   | Benchmark (Parameter)                         |
|----------|----------------------|---------------------|---------|-----------------------------------------------|
|          | failed               | failed              | n/a     | time_AAA_failure                              |
|          | n/a                  | n/a                 | n/a     | time_AAA_skip                                 |
|          | 1.00±1s              | 3.00±1s             | ~3.00   | time_ci_big                                   |
|          | 1.00s                | 1.00s               | 1.00    | time_other.time_parameterized(1)              |
|          | 2.00s                | 4.00s               | 2.00    | time_other.time_parameterized(2)              |
|          | 83.6μs               | 55.4μs              | 0.66    | time_quantity.time_quantity_init_scalar       |
|          | 282μs                | 147μs               | 0.52    | time_quantity.time_quantity_scalar_conversion |
|          | 42                   | 42                  | 1.00    | time_secondary.track_value                    |
|          | 5.73m                | 5.73m               | 1.00    | time_units.mem_unit                           |
|          | 1.64ms               | 1.53ms              | 0.93    | time_units.time_unit_compose                  |
|          | 11.9μs               | 13.1μs              | 1.10    | time_units.time_very_simple_unit_parse        |

Benchmarks that have got worse:

| Change   | Before [22b920c6]    | After [fcf8c079]    | Ratio   | Benchmark (Parameter)                        |
|----------|----------------------|---------------------|---------|----------------------------------------------|
| !        | n/a                  | failed              | n/a     | params_examples.ParamSuite.track_value       |
| +        | 1.00±0s              | 3.00±0s             | 3.00    | time_ci_small                                |
| !        | 454μs                | failed              | n/a     | time_coordinates.time_latitude               |
| !        | 3.00s                | failed              | n/a     | time_other.time_parameterized(3)             |
| +        | 1.75ms               | 153ms               | 87.28   | time_quantity.time_quantity_array_conversion |
| +        | 934μs                | 108ms               | 115.90  | time_quantity.time_quantity_init_array       |
| +        | 1.31ms               | 7.75ms              | 5.91    | time_quantity.time_quantity_ufunc_sin        |
| +        | 125μs                | 3.81ms              | 30.42   | time_units.time_simple_unit_parse            |
| +        | 372μs                | 11.5ms              | 30.81   | time_units.time_unit_parse                   |
| +        | 1.00s                | 3.00s               | 3.00    | time_with_version_match                      |
| +        | 1.00s                | 3.00s               | 3.00    | time_with_version_mismatch_bench             |

Benchmarks that are not comparable:

| Change   | Before [22b920c6]    | After [fcf8c079]    |   Ratio | Benchmark (Parameter)            |
|----------|----------------------|---------------------|---------|----------------------------------|
| x        | 1.00s                | 3.00s               |       3 | time_with_version_mismatch_other |
"""

REFERENCE_ONLY_CHANGED = """
| Change   | Before [22b920c6] <name1>   | After [fcf8c079] <name2>   | Ratio   | Benchmark (Parameter)                        |
|----------|-----------------------------|----------------------------|---------|----------------------------------------------|
| !        | n/a                         | failed                     | n/a     | params_examples.ParamSuite.track_value       |
| !        | 454μs                       | failed                     | n/a     | time_coordinates.time_latitude               |
| !        | 3.00s                       | failed                     | n/a     | time_other.time_parameterized(3)             |
| +        | 1.75ms                      | 153ms                      | 87.28   | time_quantity.time_quantity_array_conversion |
| +        | 1.31ms                      | 7.75ms                     | 5.91    | time_quantity.time_quantity_ufunc_sin        |
| +        | 372μs                       | 11.5ms                     | 30.81   | time_units.time_unit_parse                   |
| +        | 125μs                       | 3.81ms                     | 30.42   | time_units.time_simple_unit_parse            |
| +        | 1.00±0s                     | 3.00±0s                    | 3.00    | time_ci_small                                |
| +        | 1.00s                       | 3.00s                      | 3.00    | time_with_version_match                      |
| +        | 1.00s                       | 3.00s                      | 3.00    | time_with_version_mismatch_bench             |
| +        | 934μs                       | 108ms                      | 115.90  | time_quantity.time_quantity_init_array       |
| -        | 69.1μs                      | 18.3μs                     | 0.27    | time_units.time_unit_to                      |
"""

REFERENCE_ONLY_CHANGED_MULTIENV = """
| Change   | Before [22b920c6]    | After [fcf8c079]    | Ratio   | Benchmark (Parameter)                                                 |
|----------|----------------------|---------------------|---------|-----------------------------------------------------------------------|
| !        | n/a                  | failed              | n/a     | params_examples.ParamSuite.track_value [cheetah/py2.7-numpy1.8]       |
| !        | 454μs                | failed              | n/a     | time_coordinates.time_latitude [cheetah/py2.7-numpy1.8]               |
| !        | 3.00s                | failed              | n/a     | time_other.time_parameterized(3) [cheetah/py2.7-numpy1.8]             |
| +        | 1.75ms               | 153ms               | 87.28   | time_quantity.time_quantity_array_conversion [cheetah/py2.7-numpy1.8] |
| +        | 1.31ms               | 7.75ms              | 5.91    | time_quantity.time_quantity_ufunc_sin [cheetah/py2.7-numpy1.8]        |
| +        | 372μs                | 11.5ms              | 30.81   | time_units.time_unit_parse [cheetah/py2.7-numpy1.8]                   |
| +        | 125μs                | 3.81ms              | 30.42   | time_units.time_simple_unit_parse [cheetah/py2.7-numpy1.8]            |
| +        | 1.00±0s              | 3.00±0s             | 3.00    | time_ci_small [cheetah/py2.7-numpy1.8]                                |
| +        | 1.00s                | 3.00s               | 3.00    | time_with_version_match [cheetah/py2.7-numpy1.8]                      |
| +        | 1.00s                | 3.00s               | 3.00    | time_with_version_mismatch_bench [cheetah/py2.7-numpy1.8]             |
| +        | 934μs                | 108ms               | 115.90  | time_quantity.time_quantity_init_array [cheetah/py2.7-numpy1.8]       |
| -        | 69.1μs               | 18.3μs              | 0.27    | time_units.time_unit_to [cheetah/py2.7-numpy1.8]                      |
"""

REFERENCE_ONLY_CHANGED_NOSTATS = """
| Change   | Before [22b920c6]    | After [fcf8c079]    | Ratio   | Benchmark (Parameter)                        |
|----------|----------------------|---------------------|---------|----------------------------------------------|
| !        | n/a                  | failed              | n/a     | params_examples.ParamSuite.track_value       |
| !        | 454μs                | failed              | n/a     | time_coordinates.time_latitude               |
| !        | 3.00s                | failed              | n/a     | time_other.time_parameterized(3)             |
| +        | 1.75ms               | 153ms               | 87.28   | time_quantity.time_quantity_array_conversion |
| +        | 1.31ms               | 7.75ms              | 5.91    | time_quantity.time_quantity_ufunc_sin        |
| +        | 372μs                | 11.5ms              | 30.81   | time_units.time_unit_parse                   |
| +        | 125μs                | 3.81ms              | 30.42   | time_units.time_simple_unit_parse            |
| +        | 1.00±1s              | 3.00±1s             | 3.00    | time_ci_big                                  |
| +        | 1.00±0s              | 3.00±0s             | 3.00    | time_ci_small                                |
| +        | 1.00s                | 3.00s               | 3.00    | time_with_version_match                      |
| +        | 1.00s                | 3.00s               | 3.00    | time_with_version_mismatch_bench             |
| +        | 934μs                | 108ms               | 115.90  | time_quantity.time_quantity_init_array       |
| -        | 69.1μs               | 18.3μs              | 0.27    | time_units.time_unit_to                      |
"""

REFERENCE_FIXED_FAIL = """
All benchmarks:

| Change   | Before [22b920c6]    | After [fcf8c079]    | Ratio   | Benchmark (Parameter)                         |
|----------|----------------------|---------------------|---------|-----------------------------------------------|
| !        | n/a                  | failed              | n/a     | params_examples.ParamSuite.track_value        |
| *        | failed               | 1.00s               | n/a     | time_AAA_failure                              |
|          | n/a                  | n/a                 | n/a     | time_AAA_skip                                 |
|          | 1.00±1s              | 3.00±1s             | ~3.00   | time_ci_big                                   |
| +        | 1.00±0s              | 3.00±0s             | 3.00    | time_ci_small                                 |
| !        | 454μs                | failed              | n/a     | time_coordinates.time_latitude                |
|          | 1.00s                | 1.00s               | 1.00    | time_other.time_parameterized(1)              |
|          | 2.00s                | 4.00s               | 2.00    | time_other.time_parameterized(2)              |
| !        | 3.00s                | failed              | n/a     | time_other.time_parameterized(3)              |
| +        | 1.75ms               | 153ms               | 87.28   | time_quantity.time_quantity_array_conversion  |
| +        | 934μs                | 108ms               | 115.90  | time_quantity.time_quantity_init_array        |
|          | 83.6μs               | 55.4μs              | 0.66    | time_quantity.time_quantity_init_scalar       |
|          | 282μs                | 147μs               | 0.52    | time_quantity.time_quantity_scalar_conversion |
| +        | 1.31ms               | 7.75ms              | 5.91    | time_quantity.time_quantity_ufunc_sin         |
|          | 42                   | 42                  | 1.00    | time_secondary.track_value                    |
|          | 5.73m                | 5.73m               | 1.00    | time_units.mem_unit                           |
| +        | 125μs                | 3.81ms              | 30.42   | time_units.time_simple_unit_parse             |
|          | 1.64ms               | 1.53ms              | 0.93    | time_units.time_unit_compose                  |
| +        | 372μs                | 11.5ms              | 30.81   | time_units.time_unit_parse                    |
| -        | 69.1μs               | 18.3μs              | 0.27    | time_units.time_unit_to                       |
|          | 11.9μs               | 13.1μs              | 1.10    | time_units.time_very_simple_unit_parse        |
| +        | 1.00s                | 3.00s               | 3.00    | time_with_version_match                       |
| +        | 1.00s                | 3.00s               | 3.00    | time_with_version_mismatch_bench              |
| x        | 1.00s                | 3.00s               | 3.00    | time_with_version_mismatch_other              |
"""


def test_compare(capsys, tmpdir, example_results):
    tmpdir = str(tmpdir)
    os.chdir(tmpdir)

    conf = config.Config.from_json(
        {
            'results_dir': example_results,
            'repo': tools.generate_test_repo(tmpdir).path,
            'project': 'asv',
            'environment_type': "shouldn't matter what",
        }
    )

    tools.run_asv_with_conf(
        conf,
        'compare',
        '22b920c6',
        'fcf8c079',
        '--machine=cheetah',
        '--factor=2',
        '--environment=py2.7-numpy1.8',
    )

    text, err = capsys.readouterr()
    assert text.strip() == REFERENCE.strip()

    tools.run_asv_with_conf(
        conf,
        'compare',
        '22b920c6',
        'fcf8c079',
        '--machine=cheetah',
        '--factor=2',
        '--split',
        '--environment=py2.7-numpy1.8',
    )
    text, err = capsys.readouterr()
    assert text.strip() == REFERENCE_SPLIT.strip()

    # Check print_table output as called from Continuous
    status = Compare.print_table(
        conf,
        '22b920c6',
        'fcf8c079',
        factor=2,
        machine='cheetah',
        split=False,
        only_changed=True,
        sort='ratio',
        env_names=["py2.7-numpy1.8"],
        commit_names={'22b920c6': 'name1', 'fcf8c079': 'name2'},
    )
    worsened, improved = status
    assert worsened
    assert improved
    text, err = capsys.readouterr()
    # Removing tailing spaces, so they don't need to be in `REFERENCE_ONLY_CHANGED`
    text = re.sub(r' *\n', r'\n', text)
    assert text.strip() == REFERENCE_ONLY_CHANGED.strip()

    # Check table with multiple environments
    status = Compare.print_table(
        conf,
        '22b920c6',
        'fcf8c079',
        factor=2,
        machine='cheetah',
        split=False,
        only_changed=True,
        sort='ratio',
    )
    text, err = capsys.readouterr()
    assert text.strip() == REFERENCE_ONLY_CHANGED_MULTIENV.strip()

    # Check results with no stats
    tools.run_asv_with_conf(
        conf,
        'compare',
        '22b920c6',
        'fcf8c079',
        '--machine=cheetah',
        '--factor=2',
        '--sort=ratio',
        '--environment=py2.7-numpy1.8',
        '--no-stats',
        '--only-changed',
    )
    text, err = capsys.readouterr()
    assert text.strip() == REFERENCE_ONLY_CHANGED_NOSTATS.strip()
    assert "time_ci_big" in text.strip()


@pytest.mark.parametrize(
    "dvcs_type",
    [
        "git",
        pytest.param("hg", marks=pytest.mark.skipif(hglib is None or WIN, reason="needs hglib")),
    ],
)
def test_compare_name_lookup(dvcs_type, capsys, tmpdir, example_results):
    tmpdir = str(tmpdir)
    os.chdir(tmpdir)

    repo = tools.generate_test_repo(tmpdir, dvcs_type=dvcs_type)

    branch_name = util.git_default_branch() if dvcs_type == 'git' else 'default'
    commit_hash = repo.get_branch_hashes(branch_name)[0]

    result_dir = os.path.join(tmpdir, 'results')

    src = os.path.join(example_results, 'cheetah')
    dst = os.path.join(result_dir, 'cheetah')
    os.makedirs(dst)

    for fn in ['feea15ca-py2.7-Cython-numpy1.8.json', 'machine.json']:
        shutil.copyfile(os.path.join(src, fn), os.path.join(dst, fn))

    shutil.copyfile(
        os.path.join(example_results, 'benchmarks.json'),
        os.path.join(result_dir, 'benchmarks.json'),
    )

    # Copy to different commit
    fn_1 = os.path.join(dst, 'feea15ca-py2.7-Cython-numpy1.8.json')
    fn_2 = os.path.join(dst, commit_hash[:8] + '-py2.7-Cython-numpy1.8.json')
    data = util.load_json(fn_1)
    data['commit_hash'] = commit_hash
    util.write_json(fn_2, data)

    conf = config.Config.from_json(
        {
            'results_dir': result_dir,
            'repo': repo.path,
            'project': 'asv',
            'environment_type': "shouldn't matter what",
        }
    )

    # Lookup with symbolic name
    tools.run_asv_with_conf(
        conf,
        'compare',
        branch_name,
        'feea15ca',
        '--machine=cheetah',
        '--factor=2',
        '--environment=py2.7-Cython-numpy1.8',
        '--only-changed',
    )

    # Nothing should be printed since no results were changed
    text, err = capsys.readouterr()
    assert text.strip() == ''


def test_compare_fixed_failures(capsys, tmpdir, example_results):
    tmpdir = str(tmpdir)
    os.chdir(tmpdir)
    before_short_hash = '22b920c6'
    after_short_hash = 'fcf8c079'
    env_spec = 'py2.7-Cython-numpy1.8'
    before_filename = f"{before_short_hash}-{env_spec}.json"
    after_filename = f"{after_short_hash}-{env_spec}.json"
    results_dir_fixed = join(tmpdir, "results_fixed")
    machine_dir = join(results_dir_fixed, 'cheetah')
    os.makedirs(machine_dir)
    # Don't need modification
    shutil.copyfile(
        join(example_results, 'benchmarks.json'), join(results_dir_fixed, 'benchmarks.json')
    )
    shutil.copyfile(
        join(example_results, 'cheetah', 'machine.json'), join(machine_dir, 'machine.json')
    )
    shutil.copyfile(
        join(example_results, 'cheetah', before_filename), join(machine_dir, before_filename)
    )
    # Load the 'after' result file, modify it, and save to the new location
    after_path = join(example_results, 'cheetah', after_filename)
    data = util.load_json(after_path)
    # Change the result of time_AAA_failure from failed (null) to a successful run with value 1.0
    data['results']['time_AAA_failure'] = [[1.0], []]
    new_after_path = join(machine_dir, after_filename)
    util.write_json(new_after_path, data)
    conf = config.Config.from_json(
        {
            'results_dir': results_dir_fixed,
            'repo': tools.generate_test_repo(tmpdir).path,
            'project': 'asv',
            'environment_type': "shouldn't matter what",
        }
    )
    tools.run_asv_with_conf(
        conf,
        'compare',
        before_short_hash,
        after_short_hash,
        '--machine=cheetah',
        '--factor=2',
        '--environment=py2.7-numpy1.8',
    )
    text, err = capsys.readouterr()
    assert text.strip() == REFERENCE_FIXED_FAIL.strip()


def test_compare_split_only_changed_has_titles(capsys, tmpdir, example_results):
    """Issue #885: --split must print group titles even with --only-changed."""
    tmpdir = str(tmpdir)
    os.chdir(tmpdir)
    conf = config.Config.from_json(
        {
            'results_dir': example_results,
            'repo': tools.generate_test_repo(tmpdir).path,
            'project': 'asv',
            'environment_type': "shouldn't matter what",
        }
    )
    Compare.print_table(
        conf,
        '22b920c6',
        'fcf8c079',
        factor=2,
        machine='cheetah',
        split=True,
        only_changed=True,
        sort='ratio',
        env_names=["py2.7-numpy1.8"],
    )
    text, err = capsys.readouterr()
    assert "Benchmarks that have improved:" in text
    assert "Benchmarks that have got worse:" in text
    assert "time_units.time_unit_to" in text or "time_ci_small" in text


def test_is_result_better_higher_is_better():
    assert _is_result_better(12, 10, None, None, 1.1, higher_is_better=True)
    assert not _is_result_better(10, 12, None, None, 1.1, higher_is_better=True)


def _split_marks(text):
    """Map benchmark name to (section title, change mark) in --split output."""
    current = None
    found = {}
    for line in text.splitlines():
        if line.startswith('Benchmarks that '):
            current = line.removesuffix(':')
            continue
        if not current or not line.startswith('|') or '---' in line or 'Change' in line:
            continue
        cols = [col.strip() for col in line.strip().strip('|').split('|')]
        if len(cols) >= 5 and cols[-1]:
            found[cols[-1]] = (current, cols[0])
    return found


def test_compare_higher_is_better_end_to_end(capsys, tmpdir, monkeypatch):
    """A real track_* flag must reach benchmarks.json and compare."""
    tmpdir = str(tmpdir)
    monkeypatch.chdir(tmpdir)

    value_path = join(tmpdir, 'score_value.txt')
    bench_dir = join(tmpdir, 'benchmark')
    os.makedirs(bench_dir)
    with open(join(bench_dir, '__init__.py'), 'w') as handle:
        handle.write('')
    with open(join(bench_dir, 'score.py'), 'w') as handle:
        handle.write(
            textwrap.dedent(
                f'''\
                value_path = {value_path!r}

                def track_throughput():
                    with open(value_path) as handle:
                        return float(handle.read())

                track_throughput.higher_is_better = True
                track_throughput.unit = "MB/s"

                def track_latency():
                    with open(value_path) as handle:
                        return float(handle.read())

                track_latency.unit = "ms"
                '''
            )
        )

    dvcs = tools.generate_test_repo(tmpdir, [1, 2])
    hashes = dvcs.get_branch_hashes()
    newer, older = hashes[0], hashes[1]
    machine_file = join(tmpdir, 'asv-machine.json')
    shutil.copyfile(MACHINE_FILE, machine_file)

    conf = config.Config.from_json(
        {
            'env_dir': 'env',
            'benchmark_dir': bench_dir,
            'results_dir': join(tmpdir, 'results'),
            'html_dir': join(tmpdir, 'html'),
            'repo': dvcs.path,
            'environment_type': 'existing',
            'pythons': ['same'],
            'project': 'asv',
            'matrix': {},
        }
    )

    def _run_at(commit, sample):
        with open(value_path, 'w') as handle:
            handle.write(f'{sample}\n')
        tools.run_asv_with_conf(
            conf,
            'run',
            commit + '^!',
            '--python=same',
            '--quick',
            '--bench=score.track_',
            _machine_file=machine_file,
        )

    _run_at(older, 10)
    _run_at(newer, 40)

    discovered = util.load_json(join(tmpdir, 'results', 'benchmarks.json'), api_version=2)
    assert discovered['score.track_throughput']['higher_is_better'] is True
    assert discovered['score.track_latency'].get('higher_is_better', False) is False

    def _compare(left, right):
        capsys.readouterr()
        tools.run_asv_with_conf(
            conf,
            'compare',
            left,
            right,
            '--split',
            '--no-stats',
            '--factor=1.1',
        )
        text, _err = capsys.readouterr()
        return _split_marks(text)

    rising = _compare(older, newer)
    assert rising['score.track_throughput'] == ('Benchmarks that have improved', '-')
    assert rising['score.track_latency'] == ('Benchmarks that have got worse', '+')

    falling = _compare(newer, older)
    assert falling['score.track_throughput'] == ('Benchmarks that have got worse', '+')
    assert falling['score.track_latency'] == ('Benchmarks that have improved', '-')

    tools.run_asv_with_conf(conf, 'publish')
    index = util.load_json(join(tmpdir, 'html', 'index.json'))
    assert index['benchmarks']['score.track_throughput']['higher_is_better'] is True
    assert index['benchmarks']['score.track_latency'].get('higher_is_better', False) is False
