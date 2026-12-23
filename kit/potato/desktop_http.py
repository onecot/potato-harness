"""HTTP desktop transport. Never expose the bearer token to the model or host."""

import json
import shlex
from collections.abc import Callable, Mapping

MAX_SCREEN_BYTES = 4 * 1024 * 1024
Encoder = Callable[[dict], dict]
# Only add encoders here after verifying the service's field names, units and key names.
# The public instructions name actions, but do not define their request bodies.
VERIFIED_ACTIONS: dict[str, Encoder] = {}

# Executed by the container's isolated interpreter. No redirects, proxy or raw response logs.
_REQUEST = """
import base64, http.client, pathlib, sys
try:
    token = pathlib.Path('/app/.gui_token').read_text().strip()
    if not token:
        sys.exit(1)
    client = http.client.HTTPConnection('gui.local', 8000, timeout=10)
    headers = {'Authorization': 'Bearer ' + token}
    if len(sys.argv) == 3:
        headers['Content-Type'] = 'application/json'
        client.request('POST', '/v1/action', sys.argv[2].encode('utf-8'), headers)
    else:
        client.request('GET', '/v1/screenshot', headers=headers)
    response = client.getresponse()
    if not 200 <= response.status < 300:
        sys.exit(1)
    if len(sys.argv) == 2:
        data = response.read(int(sys.argv[1]) + 1)
        print(base64.b64encode(data).decode('ascii'))
    client.close()
except Exception:
    sys.exit(1)
"""


class HttpDesktop:
    name = "http"

    def __init__(self, encoders: Mapping[str, Encoder] | None = None):
        self.encoders = dict(VERIFIED_ACTIONS if encoders is None else encoders)
        self.actions = ("screenshot", *self.encoders)

    def command(self, name: str, args: dict) -> str:
        command = ["python3", "-I", "-c", _REQUEST, str(MAX_SCREEN_BYTES)]
        if name != "screenshot":
            payload = self.encoders[name](args)
            command.append(json.dumps(payload, ensure_ascii=False, allow_nan=False))
        return shlex.join(command)
