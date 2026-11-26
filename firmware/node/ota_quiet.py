# The platform runs espota.py with --debug, which prints every option, the OTA password among them. Drop that flag.
Import("env")  # noqa: F821 (provided by PlatformIO)

env.Replace(UPLOADERFLAGS=[flag for flag in env["UPLOADERFLAGS"] if flag != "--debug"])  # noqa: F821
