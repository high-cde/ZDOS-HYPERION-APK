#!/data/data/com.termux/files/usr/bin/bash
set -e

APP_NAME="ZDOS-HYPERION"
PKG_NAME="it.xzdos.hyperion"
WORK_DIR="$PWD/apk_build"
OUT_APK="$PWD/ZDOS-HYPERION-release.apk"
WEB_SRC="$PWD/index.html"

if [ ! -f "$WEB_SRC" ] && [ -f "/data/data/com.termux/files/home/ZDOS-KIRA-local/site/index.html" ]; then
  WEB_SRC="/data/data/com.termux/files/home/ZDOS-KIRA-local/site/index.html"
fi

for bin in aapt2 d8 keytool apksigner; do
  if ! command -v "$bin" >/dev/null 2>&1; then
    echo "MANCA: $bin"
    MISSING=1
  fi
done

if [ "${MISSING:-0}" -eq 1 ]; then
  echo ""
  echo "Per compilare l'APK in Termux installa i pacchetti Android necessari (se disponibili nel tuo repo Termux), ad esempio:"
  echo "  pkg update && pkg install -y openjdk-17 android-tools apksigner"
  echo "oppure usa un ambiente Linux/GitHub Actions con Android SDK + Gradle."
  exit 1
fi

rm -rf "$WORK_DIR"
mkdir -p "$WORK_DIR/res/values" "$WORK_DIR/src/it/xzdos/hyperion" "$WORK_DIR/assets" "$WORK_DIR/gen" "$WORK_DIR/dex"

if [ -f "$WEB_SRC" ]; then
  cp -f "$WEB_SRC" "$WORK_DIR/assets/index.html"
else
  echo "<h1>ZDOS-HYPERION Web3</h1><p><a href='https://swap.x-zdos.it/'>Open Swap</a></p>" > "$WORK_DIR/assets/index.html"
fi

cat << 'STRINGS' > "$WORK_DIR/res/values/strings.xml"
<resources>
  <string name="app_name">ZDOS-HYPERION</string>
</resources>
STRINGS

cat << 'MANIFEST' > "$WORK_DIR/AndroidManifest.xml"
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    package="it.xzdos.hyperion"
    android:versionCode="9"
    android:versionName="9.0.0">

  <uses-permission android:name="android.permission.INTERNET" />

  <application
      android:label="@string/app_name"
      android:usesCleartextTraffic="true">
    <activity
        android:name=".MainActivity"
        android:exported="true"
        android:configChanges="orientation|screenSize|keyboardHidden">
      <intent-filter>
        <action android:name="android.intent.action.MAIN" />
        <category android:name="android.intent.category.LAUNCHER" />
      </intent-filter>
    </activity>
  </application>
</manifest>
MANIFEST

cat << 'JAVA' > "$WORK_DIR/src/it/xzdos/hyperion/MainActivity.java"
package it.xzdos.hyperion;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public class MainActivity extends Activity {
  private WebView webView;

  public class ZdosBridge {
    @JavascriptInterface
    public String getZdomSha256() {
      return "60502c15c370ab38548b4e81a1674cd8752bebb4ae7532340f292426b1f1d26c";
    }

    @JavascriptInterface
    public void openExternal(String url) {
      if (url != null && (url.startsWith("https://") || url.startsWith("http://"))) {
        Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
        startActivity(i);
      }
    }
  }

  @Override
  protected void onCreate(Bundle savedInstanceState) {
    super.onCreate(savedInstanceState);
    webView = new WebView(this);
    WebSettings s = webView.getSettings();
    s.setJavaScriptEnabled(true);
    s.setDomStorageEnabled(true);
    s.setAllowFileAccessFromFileURLs(true);
    s.setAllowUniversalAccessFromFileURLs(true);
    webView.setWebChromeClient(new WebChromeClient());
    webView.setWebViewClient(new WebViewClient());
    webView.addJavascriptInterface(new ZdosBridge(), "ZdosNative");
    setContentView(webView);
    webView.loadUrl("file:///android_asset/index.html");
  }

  @Override
  public void onBackPressed() {
    if (webView != null && webView.canGoBack()) {
      webView.goBack();
    } else {
      super.onBackPressed();
    }
  }
}
JAVA

ANDROID_JAR=$(find /data/data/com.termux/files/usr -name "android.jar" 2>/dev/null | head -n 1)
if [ -z "$ANDROID_JAR" ] && [ -d "$ANDROID_HOME/platforms" ]; then
  ANDROID_JAR=$(find "$ANDROID_HOME/platforms" -name "android.jar" 2>/dev/null | sort -V | tail -n 1)
fi

if [ -z "$ANDROID_JAR" ]; then
  echo "ERRORE: android.jar non trovato. Installa un pacchetto android platform / SDK o compila con Gradle."
  exit 1
fi

aapt2 compile --dir "$WORK_DIR/res" -o "$WORK_DIR/res.zip"
aapt2 link -o "$WORK_DIR/unsigned.apk" \
  -I "$ANDROID_JAR" \
  --manifest "$WORK_DIR/AndroidManifest.xml" \
  -R "$WORK_DIR/res.zip" \
  --java "$WORK_DIR/gen"

JAVASRC=$(find "$WORK_DIR/src" "$WORK_DIR/gen" -name "*.java")
javac -classpath "$ANDROID_JAR" -d "$WORK_DIR/gen" $JAVASRC
d8 --classpath "$ANDROID_JAR" --output "$WORK_DIR/dex" $(find "$WORK_DIR/gen" -name "*.class")
zip -j "$WORK_DIR/unsigned.apk" "$WORK_DIR/dex/classes.dex"
(cd "$WORK_DIR" && zip -r "$WORK_DIR/unsigned.apk" assets)

KS="$WORK_DIR/zdos-debug.keystore"
if [ ! -f "$KS" ]; then
  keytool -genkeypair -v -keystore "$KS" -storepass zdos1234 -alias zdoskey -keypass zdos1234 -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=ZDOS-HYPERION, OU=Nexus, O=x-zdos.it, C=IT" >/dev/null 2>&1
fi

apksigner sign --ks "$KS" --ks-key-alias zdoskey --ks-pass pass:zdos1234 --key-pass pass:zdos1234 --out "$OUT_APK" "$WORK_DIR/unsigned.apk"
apksigner verify "$OUT_APK"
echo "✅ APK generato e firmato: $OUT_APK"
