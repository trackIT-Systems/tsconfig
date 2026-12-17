import subprocess
import sys


def test_package_imports_no_station_environment():
    code = (
        "import sys, tsconfig_schema, tsconfig_schema.convert, tsconfig_schema.tsos\n"
        "bad = {'fastapi', 'starlette', 'subprocess', 'app', 'paho', 'httpx'} & set(sys.modules)\n"
        "print(','.join(sorted(bad)))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == ""
