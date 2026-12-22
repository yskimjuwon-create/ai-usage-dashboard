#!/bin/bash
# APK 빌드 (Gradle 없이 aapt2 → javac → d8 → apksigner)
set -euo pipefail
# 필요: JDK 11 이상, Android SDK(build-tools 35.0.0, platforms;android-35)
: "${ANDROID_HOME:=$HOME/Library/Android/sdk}"
export PATH="$ANDROID_HOME/build-tools/35.0.0:$PATH"
cd "$(dirname "$0")"
AJ="$ANDROID_HOME/platforms/android-35/android.jar"
OUT=build; rm -rf "$OUT"; mkdir -p "$OUT/gen" "$OUT/classes" "$OUT/dex"
aapt2 compile --dir res -o "$OUT/res.zip"
aapt2 link -I "$AJ" --manifest AndroidManifest.xml --min-sdk-version 28 --target-sdk-version 35 \
  --java "$OUT/gen" -o "$OUT/unsigned.apk" "$OUT/res.zip"
javac -source 11 -target 11 -encoding UTF-8 -Xlint:-options -classpath "$AJ" -d "$OUT/classes" \
  $(find src "$OUT/gen" -name '*.java')
d8 --min-api 28 --lib "$AJ" --output "$OUT/dex" $(find "$OUT/classes" -name '*.class')
(cd "$OUT/dex" && zip -q -j ../unsigned.apk classes.dex)
zipalign -f -p 4 "$OUT/unsigned.apk" "$OUT/aligned.apk"
KS="$HOME/.android/debug.keystore"
if [ ! -f "$KS" ]; then
  keytool -genkeypair -v -keystore "$KS" -storepass android -alias androiddebugkey -keypass android \
    -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Android Debug,O=Android,C=US" >/dev/null 2>&1
fi
apksigner sign --ks "$KS" --ks-pass pass:android --key-pass pass:android --out "$OUT/ai-usage-dashboard.apk" "$OUT/aligned.apk"
apksigner verify "$OUT/ai-usage-dashboard.apk" && echo "BUILD OK: $OUT/ai-usage-dashboard.apk"
cp "$OUT/ai-usage-dashboard.apk" ../dist/
