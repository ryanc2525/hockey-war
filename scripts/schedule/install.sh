#!/bin/bash
# Turns on the automatic jobs on this Mac (Autonomous Run 5). Run it yourself, once:
#
#     bash ~/Documents/hockey-war/scripts/schedule/install.sh
#
# It copies four job files to ~/Library/LaunchAgents and loads them with launchd (the Mac's own scheduler):
#   com.hockeywar.weekly     every Monday at 10:00: scripts/weekly.py --auto
#   com.hockeywar.stayawake  Mondays at 09:55: keeps the Mac awake for 15 minutes, so it can't doze off before 10:00
#   com.hockeywar.keepawake  every hour at :47 while the Mac is awake: keeps the live site awake
#   com.hockeywar.check      no schedule: tests the setup once, now, and messages your phone
# Running it again is safe (it replaces the old copies). To turn everything off:
#
#     bash ~/Documents/hockey-war/scripts/schedule/install.sh --uninstall
#
# No administrator password is needed.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
AGENTS="$HOME/Library/LaunchAgents"
LOGS="$HOME/Library/Logs/hockey-war"
CONFIG="$HOME/.config/hockey-war/ntfy.json"
PYTHON=/opt/anaconda3/envs/hockey/bin/python
LAUNCHCTL="${LAUNCHCTL:-/bin/launchctl}"        # tests use a fake one
WAIT="${HOCKEY_INSTALL_WAIT:-300}"              # seconds to wait for the setup check
TARGET="gui/$(id -u)"
JOBS="weekly stayawake keepawake check"

if [ "${1:-}" = "--uninstall" ]; then
    for job in $JOBS; do
        "$LAUNCHCTL" bootout "$TARGET/com.hockeywar.$job" 2>/dev/null
        rm -f "$AGENTS/com.hockeywar.$job.plist"
    done
    echo "Turned off: the Monday refresh and the hourly keep-awake visits. Your project files weren't touched."
    echo "If you also set the Mac to wake up on Mondays, undo that with: sudo pmset repeat cancel"
    exit 0
fi

stop() {
    echo
    echo "STOPPED, nothing was installed: $1"
    echo "What to do: $2"
    exit 1
}

echo "Before installing:"
branch="$(git -C "$REPO" branch --show-current 2>/dev/null)"
[ "$branch" = "main" ] || stop "the project is on '$branch', not main." \
    "merge the pull request on GitHub, then: cd ~/Documents/hockey-war && git switch main && git pull. Then run this again."
for job in $JOBS; do
    plist="$HERE/com.hockeywar.$job.plist"
    [ -f "$plist" ] || stop "$plist is missing." "git pull, then run this again."
    last=1
    [ "$job" = "stayawake" ] && last=0                             # a macOS program, not a project script
    for i in $(seq 0 $last); do
        path="$(/usr/libexec/PlistBuddy -c "Print :ProgramArguments:$i" "$plist" 2>/dev/null)"
        [ -e "$path" ] || stop "$path isn't there." "check that the project is in ~/Documents/hockey-war and up to date (git pull)."
    done
done
[ -f "$CONFIG" ] || stop "phone messages aren't set up." "run: $PYTHON $REPO/scripts/notify.py setup"
echo "  OK: on main, all files there, phone messages set up."

mkdir -p "$AGENTS" "$LOGS"
for job in $JOBS; do
    name="com.hockeywar.$job"
    "$LAUNCHCTL" bootout "$TARGET/$name" 2>/dev/null              # the old copy, if there is one
    cp "$HERE/$name.plist" "$AGENTS/$name.plist" || {
        echo "  PROBLEM: couldn't copy $name.plist. Ask Claude; to undo everything: bash $HERE/install.sh --uninstall"
        exit 1
    }
    loaded=""
    for try in 1 2 3; do                                           # right after a bootout, macOS can need a moment
        if "$LAUNCHCTL" bootstrap "$TARGET" "$AGENTS/$name.plist" 2>/dev/null; then loaded=yes; break; fi
        sleep 2
    done
    if [ -z "$loaded" ]; then
        echo "  PROBLEM: macOS didn't accept $name. Ask Claude; to undo everything: bash $HERE/install.sh --uninstall"
        exit 1
    fi
    echo "  Installed $name"
done

echo
echo "Now a rehearsal, started the same way Monday's run will be."
echo ">>> If your Mac asks whether Python may access files in your Documents folder, click ALLOW. <<<"
echo ">>> (It may also ask about the keychain, for the GitHub login. Type your Mac password and click Always Allow.) <<<"
: > "$LOGS/check.log"
"$LAUNCHCTL" kickstart "$TARGET/com.hockeywar.check" 2>/dev/null
waited=0
until grep -qE "^(Ready\.|Not ready yet)|can't open file|Operation not permitted" "$LOGS/check.log" 2>/dev/null; do
    [ "$waited" -ge "$WAIT" ] && break
    sleep 2
    waited=$((waited + 2))
done
echo
cat "$LOGS/check.log"
echo
if grep -q "^Ready\." "$LOGS/check.log"; then
    "$LAUNCHCTL" kickstart "$TARGET/com.hockeywar.keepawake" 2>/dev/null
    echo "All set. The refresh runs by itself every Monday at 10:00, and your phone should have a \"Setup check passed\" message."
    result=0
else
    if grep -qE "can't open file|Operation not permitted" "$LOGS/check.log"; then
        echo "macOS didn't let Python read your Documents folder. What to do: System Settings > Privacy & Security >"
        echo "Files and Folders: turn on Documents for python. If python isn't in that list, open Full Disk Access instead,"
        echo "press +, then Cmd+Shift+G, paste this path, press Enter, click Open, and make sure its switch is on:"
        echo "    $(/usr/bin/readlink -f "$PYTHON" 2>/dev/null || echo "$PYTHON")"
        echo "Then run this again."
    elif ! grep -q "^Not ready yet" "$LOGS/check.log"; then
        echo "The rehearsal didn't finish within $WAIT seconds. Look for a question window from macOS, answer it, then run this again."
    else
        echo "The jobs are installed, but Monday's run would fail until the FAIL lines above are fixed (each has a To do line). Then run this again."
    fi
    result=1
fi
echo
echo "To check any time that the jobs are loaded (four lines = good):   launchctl list | grep hockeywar"
echo "To turn everything off:   bash $HERE/install.sh --uninstall"
exit $result
