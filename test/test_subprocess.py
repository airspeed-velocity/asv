# Licensed under a 3-clause BSD style license - see LICENSE.rst

import os
import select
import signal
import sys
import time

import pytest

from asv import util


@pytest.fixture
def interrupt_after_output(monkeypatch):
    wait_for_output = select.select

    def interrupt_when_ready(*args):
        ready = wait_for_output(*args)
        if ready[0]:
            monkeypatch.setattr(select, 'select', wait_for_output)
            raise KeyboardInterrupt
        return ready

    monkeypatch.setattr(select, 'select', interrupt_when_ready)


@pytest.mark.skipif(not hasattr(os, 'killpg'), reason='requires POSIX process groups')
@pytest.mark.parametrize('exit_signal', ['SIGINT', 'SIGTERM'])
def test_keyboard_interrupt_reaches_child(tmp_path, interrupt_after_output, exit_signal):
    marker = tmp_path / 'signals'
    code = """
import signal
import sys
from pathlib import Path

def stopped(signum, frame):
    name = signal.Signals(signum).name
    with Path(sys.argv[1]).open('a') as stream:
        print(name, file=stream)
    if name == sys.argv[2]:
        sys.exit(0)

signal.signal(signal.SIGINT, stopped)
signal.signal(signal.SIGTERM, stopped)
print('ready', flush=True)
while True:
    signal.pause()
"""
    with pytest.raises(KeyboardInterrupt):
        util.check_output([sys.executable, '-c', code, str(marker), exit_signal], timeout=5)

    expected = ['SIGINT'] if exit_signal == 'SIGINT' else ['SIGINT', 'SIGTERM']
    assert marker.read_text().splitlines() == expected


@pytest.mark.skipif(not hasattr(os, 'fork'), reason='requires POSIX process groups')
def test_interrupted_worker_retaining_output_pipe(tmp_path, interrupt_after_output):
    import fcntl

    lock = tmp_path / 'worker.lock'
    code = """
import fcntl, os, signal, sys, time

with open(sys.argv[1], 'w') as worker_lock:
    fcntl.flock(worker_lock, fcntl.LOCK_EX)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    worker = os.fork()
    if worker == 0:
        time.sleep(8)
        os._exit(0)
    print(worker, file=worker_lock, flush=True)
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print('ready', flush=True)
    signal.pause()
"""
    with pytest.raises(KeyboardInterrupt):
        util.check_output([sys.executable, '-c', code, str(lock)], timeout=5)

    with lock.open() as stream:
        for _ in range(100):
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(0.01)
        else:
            os.kill(int(stream.read()), signal.SIGKILL)
            pytest.fail('worker still holds the lock after interruption')


def _leader_state(pgid):
    if not hasattr(os, 'waitid') or not hasattr(os, 'WNOWAIT'):
        return 'unknown'
    try:
        info = os.waitid(os.P_PID, pgid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
    except ChildProcessError:
        return 'reaped'
    return 'zombie' if info is not None else 'running'


@pytest.mark.skipif(not hasattr(os, 'killpg'), reason='requires POSIX process groups')
def test_clean_interrupt_does_not_signal_reaped_group(interrupt_after_output, monkeypatch):
    # Once the leader has been reaped, its pid may belong to a new process group.
    # Signals while it is still a zombie are the same group and are allowed.
    signals = []
    real_killpg = util._killpg_safe

    def spy(pgid, signo):
        state = _leader_state(pgid)
        signals.append((signo, state))
        assert state != 'reaped'
        return real_killpg(pgid, signo)

    monkeypatch.setattr(util, '_killpg_safe', spy)
    code = """
import signal
import sys
signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
print('ready', flush=True)
signal.pause()
"""
    with pytest.raises(KeyboardInterrupt):
        util.check_output([sys.executable, '-c', code], timeout=5)

    sent = [signo for signo, _state in signals]
    assert signal.SIGINT in sent
    assert signal.SIGTERM not in sent
    assert all(state != 'reaped' for _signo, state in signals)


@pytest.mark.skipif(not hasattr(os, 'killpg'), reason='requires POSIX process groups')
def test_interrupt_kills_grandchild_without_output_pipe(tmp_path, interrupt_after_output):
    # A grandchild with stdout redirected does not hold our pipes. The leader
    # can exit on SIGINT and be reaped while that grandchild keeps running.
    marker = tmp_path / 'grandchild'
    ready = tmp_path / 'ready'
    code = """
import signal
import subprocess
import sys
import time
from pathlib import Path

marker = Path(sys.argv[1])
ready = Path(sys.argv[2])
child_code = (
    "import signal, sys, time\\n"
    "from pathlib import Path\\n"
    "signal.signal(signal.SIGINT, signal.SIG_IGN)\\n"
    "signal.signal(signal.SIGTERM, signal.SIG_IGN)\\n"
    "Path(sys.argv[1]).write_text('ready')\\n"
    "time.sleep(60)\\n"
)
proc = subprocess.Popen(
    [sys.executable, '-c', child_code, str(ready)],
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
while not ready.exists():
    time.sleep(0.01)
marker.write_text(str(proc.pid))
print('ready', flush=True)
signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
signal.pause()
"""
    with pytest.raises(KeyboardInterrupt):
        util.check_output([sys.executable, '-c', code, str(marker), str(ready)], timeout=8)

    grandchild = int(marker.read_text())
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.kill(grandchild, 0)


@pytest.mark.skipif(not hasattr(os, 'killpg'), reason='requires POSIX process groups')
@pytest.mark.parametrize('interrupt', [False, True])
def test_job_control_handlers_restored(monkeypatch, interrupt):
    def job_handler(signum, frame):
        return None

    previous_tstp = signal.signal(signal.SIGTSTP, job_handler)
    previous_cont = signal.signal(signal.SIGCONT, job_handler)
    if interrupt:
        wait_for_output = select.select

        def interrupt_when_ready(*args):
            ready = wait_for_output(*args)
            if ready[0]:
                monkeypatch.setattr(select, 'select', wait_for_output)
                raise KeyboardInterrupt
            return ready

        monkeypatch.setattr(select, 'select', interrupt_when_ready)
        code = "import signal\nprint('ready', flush=True)\nsignal.pause()\n"

        def run():
            util.check_output([sys.executable, '-c', code], timeout=5)

    else:
        code = 'print("ok", flush=True)'

        def run():
            return util.check_output([sys.executable, '-c', code], timeout=5, dots=False)

    try:
        if interrupt:
            with pytest.raises(KeyboardInterrupt):
                run()
        else:
            assert run() == 'ok\n'
        assert signal.getsignal(signal.SIGTSTP) is job_handler
        assert signal.getsignal(signal.SIGCONT) is job_handler
    finally:
        signal.signal(signal.SIGTSTP, previous_tstp)
        signal.signal(signal.SIGCONT, previous_cont)


@pytest.mark.flaky(reruns=3, reruns_delay=5)
def test_timeout():
    timeout_codes = []
    timeout_codes.append(r"""
import sys
import time

sys.stdout.write("Stdout before waiting\n")
sys.stderr.write("Stderr before waiting\n")
sys.stdout.flush()
sys.stderr.flush()
time.sleep(60)
sys.stdout.write("Stdout after waiting\n")
sys.stderr.write("Stderr after waiting\n")
    """)

    # Another example, where timeout is due to a hanging sub-subprocess
    timeout_codes.append(r"""
import sys
import subprocess

sys.stdout.write("Stdout before waiting\n")
sys.stderr.write("Stderr before waiting\n")
sys.stdout.flush()
sys.stderr.flush()
subprocess.call([
    sys.executable,
    "-c",
    "import sys, subprocess; subprocess.call("
    "[sys.executable, '-c', 'import time; time.sleep(360)'])"
])
sys.stdout.write("Stdout after waiting\n")
sys.stderr.write("Stderr after waiting\n")
    """)

    for timeout_code in timeout_codes:
        t = time.time()
        try:
            util.check_output([sys.executable, "-c", timeout_code], timeout=1)
        except util.ProcessError as e:
            assert len(e.stdout.strip().split('\n')) == 1
            assert len(e.stderr.strip().split('\n')) == 1
            print(e.stdout)
            assert e.stdout.strip() == "Stdout before waiting"
            assert e.stderr.strip() == "Stderr before waiting"
            assert e.retcode == util.TIMEOUT_RETCODE
            assert "timed out" in str(e)
        else:
            assert False, "Expected timeout exception"
        # Make sure the timeout is triggered in a sufficiently short amount of time
        assert time.time() - t < 5.0


def test_exception():
    code = r"""
import sys
sys.stdout.write("Stdout before error\n")
sys.stderr.write("Stderr before error\n")
sys.exit(1)
"""
    try:
        util.check_output([sys.executable, "-c", code])
    except util.ProcessError as e:
        assert len(e.stdout.strip().split('\n')) == 1
        err = [x for x in e.stderr.strip().split('\n') if not x.startswith('Coverage')]
        assert len(err) == 1
        assert e.stdout.strip() == "Stdout before error"
        assert err[0] == "Stderr before error"
        assert e.retcode == 1
        assert "returned non-zero exit status 1" in str(e)
    else:
        assert False, "Expected exception"


@pytest.mark.flaky(reruns=3, reruns_delay=5)
def test_output_timeout():
    # Check that timeout is determined based on last output, not based
    # on start time.
    code = r"""
import time
import sys
for j in range(3):
    sys.stdout.write('.')
    sys.stdout.flush()
    time.sleep(1.0)
"""
    output = util.check_output([sys.executable, "-c", code], timeout=1.5)
    assert output == '.' * 3

    try:
        util.check_output([sys.executable, "-c", code], timeout=0.5)
    except util.ProcessError as e:
        assert e.retcode == util.TIMEOUT_RETCODE
    else:
        assert False, "Expected exception"


def test_env():
    code = r"""
import os
print(os.environ['TEST_ASV_FOO'])
print(os.environ['TEST_ASV_BAR'])
"""
    env = os.environ.copy()
    env['TEST_ASV_FOO'] = 'foo'
    # Force unicode string on Python 2
    env['TEST_ASV_BAR'] = 'bar'
    output = util.check_output([sys.executable, "-c", code], env=env)
    assert output.splitlines() == ['foo', 'bar']


def test_no_timeout():
    # Check that timeout=None is allowed.
    code = "import time; time.sleep(0.05)"
    out, err, retcode = util.check_output(
        [sys.executable, "-c", code], timeout=None, return_stderr=True
    )
    assert out == ''
    assert err == ''
    assert retcode == 0


def test_stderr_redirect():
    # Check redirecting stderr to stdout works
    code = "import sys;sys.stdout.write('OUT\\n');sys.stdout.flush();sys.stderr.write('ERR\\n')"
    out = util.check_output([sys.executable, "-c", code], redirect_stderr=True)
    assert out.splitlines() == ['OUT', 'ERR']
    out, err, retcode = util.check_output(
        [sys.executable, "-c", code], return_stderr=True, redirect_stderr=True
    )
    assert out.splitlines() == ['OUT', 'ERR']
    assert err == ''
    assert retcode == 0


def test_popen():
    # Check that timeout=None is allowed.
    popen = util.check_output([sys.executable, "-c", "pass"], return_popen=True)
    popen.wait()

    assert popen.returncode == 0

    # close handles
    popen.communicate()


def test_large_output():
    # More data than a pipe buffer can hold
    data = util.check_output(
        [sys.executable, "-c", "import sys; [sys.stdout.write('x'*1000) for j in range(5000)]"]
    )
    assert data == 'x' * 5000000


# This *does* seem to work, only seems untestable somehow...
# def test_dots(capsys):
#     code = r"""
# import sys
# import time
# for i in range(100):
#     sys.stdout.write("Line {0}\n".format(i))
#     sys.stdout.flush()
#     time.sleep(0.001)
# """
#     util.check_output([sys.executable, "-c", code])

#     out, err = capsys.readouterr()

#     assert out == '.' * 100
