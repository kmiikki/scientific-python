#!/usr/bin/env bash
set -u
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=science-common.sh
. "$SCRIPT_DIR/science-common.sh"
version="$(/usr/bin/python3 -EsB "$MANAGER" release-version)" || exit 1
header="Scientific Python $version (Ubuntu LTS)"
while true; do
    printf '\n%s\n%s\n\n' "$header" "${header//?/=}"
    printf '1  Install/update Scientific Python\nO  Configure optional packages and install/update\n2  Remove Spyder settings\n3  Remove Science environment\n4  Remove Micromamba installed by Scientific Python\n5  Total Remove – delete selected Micromamba directory and all contents\nI  Info\nD  Diagnostics\nR  Review or recover an interrupted installation\nV  Validation (full runtime and payload checks)\nG  Graphical validation\nU  USB Camera Test (optional)\nC  Package configuration location\nQ  Quit\n'
    read -r -p 'Selection: ' choice || exit 0
    case "$choice" in
        1) script=01-install-science.sh ;;
        o|O) /usr/bin/python3 -EsB "$SCRIPT_DIR/science-install.py" optional; continue ;;
        2) script=02-remove-spyder-settings.sh ;;
        3) script=03-remove-science.sh ;;
        4) script=04-remove-micromamba.sh ;;
        5) /usr/bin/python3 -EsB "$SCRIPT_DIR/science-install.py" remove-total; continue ;;
        i|I) show_info; continue ;;
        d|D) script=05-diagnostics.sh ;;
        r|R) /usr/bin/python3 -EsB "$SCRIPT_DIR/science-install.py" repair --apply; continue ;;
        u|U)
            bash "$SCRIPT_DIR/07-test-usb-camera.sh"
            if (( $? == 1 )); then printf 'USB camera test failed.\n' >&2; fi
            continue ;;
        v|V) /usr/bin/python3 -EsB "$SCRIPT_DIR/science-install.py" validate; continue ;;
        g|G) /usr/bin/python3 -EsB "$SCRIPT_DIR/science-install.py" graphical; continue ;;
        c|C) /usr/bin/python3 -EsB "$SCRIPT_DIR/science-config-info.py"; continue ;;
        q|Q) exit 0 ;;
        *) printf 'Unknown selection: %s\n' "$choice"; continue ;;
    esac
    bash "$SCRIPT_DIR/$script"
    status=$?
    if (( status != 0 )); then
        printf '%s returned error code %s.\n' "$script" "$status" >&2
    fi
done
