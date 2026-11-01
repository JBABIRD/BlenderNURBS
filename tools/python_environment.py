# SPDX-License-Identifier: GPL-3.0-or-later
import json
import sys
import sysconfig

print(
    json.dumps(
        dict(
            version=list(sys.version_info[:3]),
            bits=64 if sys.maxsize > 2**32 else 32,
            soabi=sysconfig.get_config_var("SOABI"),
            ext_suffix=sysconfig.get_config_var("EXT_SUFFIX"),
            gil_disabled=sysconfig.get_config_var("Py_GIL_DISABLED"),
        )
    )
)
