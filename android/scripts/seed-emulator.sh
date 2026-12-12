#!/usr/bin/env bash
# Seeds an emulator's address book and call log for PhoneFeaturesTest (connectedDebugAndroidTest):
# Latin, Serbian Latin and Cyrillic names; one incoming, one missed and one outgoing call.
# Emulator only: it writes fake contacts and calls. Run once per fresh emulator.
set -euo pipefail
ADB="${ADB:-$LOCALAPPDATA/Android/Sdk/platform-tools/adb.exe}"

add_contact() { # name number
  "$ADB" shell content insert --uri content://com.android.contacts/raw_contacts \
    --bind account_type:n: --bind account_name:n: >/dev/null
  id=$("$ADB" shell content query --uri content://com.android.contacts/raw_contacts --projection _id \
    --sort "_id\ DESC" | head -1 | sed 's/.*_id=\([0-9]*\).*/\1/' | tr -d '\r')
  "$ADB" shell "content insert --uri content://com.android.contacts/data --bind raw_contact_id:i:$id \
    --bind mimetype:s:vnd.android.cursor.item/name --bind data1:s:'$1'"
  "$ADB" shell "content insert --uri content://com.android.contacts/data --bind raw_contact_id:i:$id \
    --bind mimetype:s:vnd.android.cursor.item/phone_v2 --bind data1:s:'$2' --bind data2:i:2"
}

add_contact "Gjorgji Petrovski" "070111001"
add_contact "Đorđe Nikolić" "070111002"
add_contact "Љупчо Трајков" "070111003"
add_contact "Maya Stojanovska" "070111004"

now=$(( $(date +%s) * 1000 ))
call() { # number type(1 in, 2 out, 3 missed) age_ms duration_s
  "$ADB" shell content insert --uri content://call_log/calls --bind number:s:"$1" --bind type:i:"$2" \
    --bind date:l:$((now - $3)) --bind duration:i:"$4" --bind new:i:0
}
call 070111003 1 7200000 60   # incoming, answered
call 070111001 3 3600000 0    # missed
call 070999888 2 60000 30     # outgoing to an unknown number (the newest call)
echo "seeded"
