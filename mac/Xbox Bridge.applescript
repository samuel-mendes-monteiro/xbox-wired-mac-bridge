-- One-click launcher for the controller bridge (Mac -> PC)
-- Quits Steam (it grabs the controller) and opens the bridge in Terminal.

set run_script to "__RUN_SH_PATH__" -- filled in by install-app.sh

-- Quit Steam if it is running, and wait for it to release the controller
if application "Steam" is running then
	try
		tell application "Steam" to quit
	end try
	repeat 20 times
		try
			do shell script "pgrep -x steam_osx"
			delay 0.5
		on error
			exit repeat
		end try
	end repeat
end if

-- If the bridge is already running, just bring Terminal to the front
try
	do shell script "pgrep -f 'Python bridge[.]py'"
	tell application "Terminal" to activate
	display notification "The controller bridge is already running." with title "Xbox Bridge"
	return
end try

tell application "Terminal"
	activate
	do script quoted form of run_script
end tell
