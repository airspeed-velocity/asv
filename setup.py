#!/usr/bin/env python

import os
import sysconfig

from setuptools import Extension, setup

# Without the extension asv uses the slower Python version in asv/step_detect.py,
# so a missing compiler should not stop an install. Release wheels (cibuildwheel)
# and CI jobs that set ASV_REQUIRE_EXTENSION=1 must always build it.
OPTIONAL = os.environ.get("CIBUILDWHEEL") != "1" and os.environ.get("ASV_REQUIRE_EXTENSION") != "1"

if __name__ == "__main__":
    if sysconfig.get_config_var("Py_GIL_DISABLED") == 1:
        # Cannot build a limited API extension module for free-threaded builds
        setup(
            ext_modules=[
                Extension(
                    "asv._rangemedian",
                    sources=["asv/_rangemedian.cpp"],
                    optional=OPTIONAL,
                )
            ],
        )
    else:
        setup(
            ext_modules=[
                Extension(
                    "asv._rangemedian",
                    sources=["asv/_rangemedian.cpp"],
                    optional=OPTIONAL,
                    define_macros=[("Py_LIMITED_API", "0x03060000")],
                    py_limited_api=True,
                )
            ],
            options={"bdist_wheel": {"py_limited_api": "cp36"}},
        )
