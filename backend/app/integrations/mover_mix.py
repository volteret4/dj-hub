"""mover_mix client: it places the chosen file in the library with the library's own names, tags and playlists.
Paths are sent as they are, so both programs must see the folders under the same names."""
import time

from ..config import get_config
from .http_json import HttpError, call

TIMEOUT = 15 * 60


class MoverMixError(RuntimeError):
    pass


def _api(method, path, body=None):
    cfg = get_config()
    try:
        return call(method, f"{cfg.mover_mix_url}/api/{path}", body, headers={"X-Token": cfg.mover_mix_token})
    except HttpError as error:
        hint = " (check MOVER_MIX_TOKEN)" if error.status in (401, 403) else ""
        raise MoverMixError(f"mover_mix: {error}{hint}") from None


def _run(path, body):
    """Start a mover_mix job and wait for it. Returns its messages; the last one is the new path inside the library."""
    job = _api("POST", path, body)["job"]
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        state = _api("GET", f"jobs/{job}")
        if state["state"] == "done":
            return state["messages"]
        if state["state"] == "error":
            raise MoverMixError(f"mover_mix: {state['error']}")
        time.sleep(1)
    raise MoverMixError("mover_mix did not finish in time: check the song in the library before trying again")


def replace(rel_path, new_file):
    """Swap a library song for another copy. mover_mix keeps the folder and comment, and deletes the old file."""
    return _run("sustituir", {"mix": rel_path, "path": str(new_file)})


def add(new_file, folder, dj=None):
    """dj: whether the song joins the DJ selection that mover_mix keeps; None leaves it undecided."""
    return _run("move", {"path": str(new_file), "folder": folder, "dj": dj})
