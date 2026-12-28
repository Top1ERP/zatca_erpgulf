"""Run only reviewed OFFLINE tests from the isolated development worktree.

No site/URL/OTP/CSID/namespace/SQL-host/command override, no Bench operation and
no installation. Private SQL is optional and creates its own TCP-disabled server.
This runner is not an OS sandbox and cannot make a remote acceptance assertion.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Isolated ZATCA development rehearsal; no authority requests or live changes.")
    parser.add_argument("--private-sql", action="store_true", help="Include owned temporary MariaDB fixtures; no tenant connections.")
    parser.add_argument("--ui", action="store_true", help="Run only the reviewed frontend VM contracts; no browser, site or network.")
    parser.add_argument("--profile", choices=("all", "issuer-binding"), default="all",
                        help="Use the full manifest or the fixed local workstream1 closure profile.")
    options = parser.parse_args()
    if options.ui and (options.private_sql or options.profile != 'all'):
        parser.error('UI contracts cannot use SQL or an issuer-binding profile.')
    if options.private_sql and options.profile != "all":
        parser.error("Private SQL requires the full profile; named closure profiles are local only.")
    root = Path(__file__).resolve().parents[1]
    if not (root / ".git").is_file():
        parser.error("An isolated linked development worktree is required; do not run against the installed application.")
    # The import is intentionally after worktree verification and before pytest;
    # this manifest has no Frappe/application/resource imports or side effects.
    sys.path.insert(0, str(root))
    from zatca_erpgulf.zatca_erpgulf.tests.rehearsal_selection import (
        selected_paths, LOCAL_SUITES, WORKSTREAM_ONE_SUITES, TEST_DIRECTORY, UI_SUITES,
    )
    paths = selected_paths(private_sql=options.private_sql)
    if options.profile == "issuer-binding":
        if (len(WORKSTREAM_ONE_SUITES) != len(set(WORKSTREAM_ONE_SUITES))
                or not set(WORKSTREAM_ONE_SUITES) <= set(LOCAL_SUITES)):
            parser.error("The named closure profile must contain unique reviewed local suites.")
        paths = tuple(TEST_DIRECTORY + "/test_" + name + ".py" for name in WORKSTREAM_ONE_SUITES)

    environment = dict(os.environ)
    environment.update(PYTHONPATH=str(root), PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                       PYTEST_ADDOPTS="", PYTEST_PLUGINS="")
    environment.pop("ZATCA_RUN_ISOLATED_MARIADB", None)
    if options.private_sql:
        environment["ZATCA_RUN_ISOLATED_MARIADB"] = "1"
    if options.ui:
        if not UI_SUITES or len(set(UI_SUITES)) != len(UI_SUITES):
            parser.error('UI contracts require a nonempty unique reviewed selection.')
        environment.pop('NODE_OPTIONS', None)
        environment.pop('NODE_PATH', None)
        executable = shutil.which('node')
        if not executable:
            parser.error('Node.js is required for the reviewed frontend VM contracts.')
        for name in UI_SUITES:
            command = [executable, str(root / TEST_DIRECTORY / ('test_'+name+'.js'))]
            result = subprocess.run(command, cwd=root, env=environment, check=False)
            if result.returncode:
                return result.returncode
        return 0
    command = [sys.executable, "-m", "pytest", "-q", "-c", str(root / "pyproject.toml"),
               "-p", "no:cacheprovider", "-p", "zatca_erpgulf.zatca_erpgulf.tests.offline_rehearsal_plugin",
               *paths, "--tb=short"]
    return subprocess.run(command, cwd=root, env=environment, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
