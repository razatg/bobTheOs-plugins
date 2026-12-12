"""Meta Ads' tests. They import the plugin as `meta_ads`, whatever its folder is called (meta-ads in its
repository, another name once Bob installs it): a link of that name to this plugin, in a temporary folder."""

import atexit
import shutil
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]

if "meta_ads" not in sys.modules:
    _home = Path(tempfile.mkdtemp(prefix="meta-ads-tests-"))
    (_home / "meta_ads").symlink_to(PLUGIN, target_is_directory=True)
    sys.path.insert(0, str(_home))
    atexit.register(shutil.rmtree, _home, True)
