"""The application's folders, from the INI's [TeachInLathe] section: checked
and made before anything else starts.

Every one is required. Without one the application does not start, and says
on the console which keys are missing, what each is, and a section to copy.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

from teachinlathe.core.ini_repository import TEACHINLATHE, TEACHINLATHE_FOLDERS, IniRepository

log = logging.getLogger(__name__)


def _section_to_copy() -> str:
    lines = [f"[{TEACHINLATHE}]"]
    for key, what, example in TEACHINLATHE_FOLDERS:
        lines.append(f"# {what}")
        lines.append(f"{key} = {example}")
    return "\n".join(lines)


def prepare_folders(ini: IniRepository) -> Optional[str]:
    """Checks the [TeachInLathe] folders and makes those not there yet.

    None when the application can start; otherwise what is wrong, already
    reported: an error is logged both on the console, where LinuxCNC was
    started from, and in the log file (the logging main() sets up).
    """
    problems = ini.folder_problems()
    if problems:
        message = "\n".join([
            f"TeachInLathe cannot start: its folders are not all set in {ini.ini_path}",
            *(f"  - {problem}" for problem in problems),
            "",
            "Every key of this section is required, each an absolute path (~ is allowed);",
            "a folder that is not there is made at start-up:",
            "",
            _section_to_copy(),
        ])
        log.error("%s", message)
        return message

    for path in ini.folders_to_make():
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as exc:
            message = f"TeachInLathe cannot start: could not make the folder '{path}': {exc}"
            log.error("%s", message)
            return message
    return None
