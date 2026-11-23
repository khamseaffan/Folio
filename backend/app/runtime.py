import os


def on_cloud_run() -> bool:
    # Cloud Run sets K_SERVICE. A laptop and the tests do not.
    return bool(os.environ.get("K_SERVICE"))
