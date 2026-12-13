#!/usr/bin/env bash
set -euo pipefail

BUILD_DIR="$PWD/.android_apk_build"
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR/res/values" \
         "$BUILD_DIR/src/it/xzdos/hyperion" \
         "$BUILD_DIR/assets" \
         "$BUILD_DIR/gen" \
         "$BUILD_DIR/obj" \
         "$BUILD_DIR/dex"

if [ -f "$PWD/index.html" ]; then
  cp -f "$PWD/index.html" "$BUILD_DIR/assets/index.html"
elif [ -f "$PWD/ui/bridge_deck.html" ]; then
  cp -f "$PWD/ui/bridge_deck.html" "$BUILD_DIR/assets/index.html"
else
  cat << 'HTML' > "$BUILD_DIR/assets/index.html"
<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>ZDOS-HYPERION</title>
  <style>
    body { background: #070b12; color: #e2f1ff; font-family: monospace; padding: 24px; }
    a { color: #22d3ee; }
  </style>
</head>
<body>
  <h1>ZDOS-HYPERION • CONSOLE FARM</h1>
  <p><a href="https://swap.x-zdos.it/">Apri Swap DEX (https://swap.x-zdos.it/)</a></p>
  <p><a href="https://x-zdos.it/">Apri Portale x-zdos.it (https://x-zdos.it/)</a></p>
  <p><a href="https://x-zdos.it/znode/farm/">Apri Console Farm Web</a></p>
</body>
</html>
HTML
fi

if [ -f "$PWD/data/kira_portal_state.json" ]; then
  cp -f "$PWD/data/kira_portal_state.json" "$BUILD_DIR/assets/kira_portal_state.json"
fi

cat << 'STRINGS' > "$BUILD_DIR/res/values/strings.xml"
<resources>
  <string name="app_name">ZDOS-HYPERION</string>
</resources>
STRINGS

cat << 'MANIFEST' > "$BUILD_DIR/AndroidManifest.xml"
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

cat << 'JAVA' > "$BUILD_DIR/src/it/xzdos/hyperion/MainActivity.java"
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

  public class ZdosNativeBridge {
    @JavascriptInterface
    public String getZdomSha256() {
      return "60502c15c370ab38548b4e81a1674cd8752bebb4ae7532340f292426b1f1d26c";
    }

    @JavascriptInterface
    public String getSwapUrl() {
      return "https://swap.x-zdos.it/";
    }

    @JavascriptInterface
    public String getRootSiteUrl() {
      return "https://x-zdos.it/";
    }

    @JavascriptInterface
    public void openExternalUrl(String url) {
      if (url != null && (url.startsWith("https://") || url.startsWith("http://"))) {
        Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
        startActivity(intent);
      }
    }
  }

  @Override
  protected void onCreate(Bundle savedInstanceState) {
    super.onCreate(savedInstanceState);
    webView = new WebView(this);
    WebSettings settings = webView.getSettings();
    settings.setJavaScriptEnabled(true);
    settings.setDomStorageEnabled(true);
    settings.setAllowFileAccess(true);
    settings.setAllowFileAccessFromFileURLs(true);
    settings.setAllowUniversalAccessFromFileURLs(true);
    webView.setWebChromeClient(new WebChromeClient());
    webView.setWebViewClient(new WebViewClient() {
      @Override
      public boolean shouldOverrideUrlLoading(WebView view, String url) {
        if (url != null && url.startsWith("file://")) {
          return false;
        }
        if (url != null && (url.startsWith("https://") || url.startsWith("http://"))) {
          Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
          startActivity(intent);
          return true;
        }
        return false;
      }
    });
    webView.addJavascriptInterface(new ZdosNativeBridge(), "ZdosNative");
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

PLATFORM_JAR=$(find "$ANDROID_HOME/platforms" -name "android.jar" | sort -V | tail -n 1)
BUILD_TOOLS_DIR=$(find "$ANDROID_HOME/build-tools" -mindepth 1 -maxdepth 1 | sort -V | tail -n 1)

echo "PLATFORM_JAR=$PLATFORM_JAR"
echo "BUILD_TOOLS_DIR=$BUILD_TOOLS_DIR"
test -n "$PLATFORM_JAR" && test -f "$PLATFORM_JAR"
test -n "$BUILD_TOOLS_DIR" && test -d "$BUILD_TOOLS_DIR"

"$BUILD_TOOLS_DIR/aapt2" compile --dir "$BUILD_DIR/res" -o "$BUILD_DIR/res.zip"
"$BUILD_TOOLS_DIR/aapt2" link --auto-add-overlay -o "$BUILD_DIR/unsigned.apk" \
  -I "$PLATFORM_JAR" \
  --manifest "$BUILD_DIR/AndroidManifest.xml" \
  -R "$BUILD_DIR/res.zip" \
  --java "$BUILD_DIR/gen"

mapfile -t JAVA_FILES < <(find "$BUILD_DIR/src" "$BUILD_DIR/gen" -name "*.java")
javac -classpath "$PLATFORM_JAR" -d "$BUILD_DIR/obj" "${JAVA_FILES[@]}"

mapfile -t CLASS_FILES < <(find "$BUILD_DIR/obj" -name "*.class")
"$BUILD_TOOLS_DIR/d8" --classpath "$PLATFORM_JAR" --output "$BUILD_DIR/dex" "${CLASS_FILES[@]}"

zip -j "$BUILD_DIR/unsigned.apk" "$BUILD_DIR/dex/classes.dex"
(cd "$BUILD_DIR" && zip -r "$BUILD_DIR/unsigned.apk" assets)

"$BUILD_TOOLS_DIR/zipalign" -f -p 4 "$BUILD_DIR/unsigned.apk" "$BUILD_DIR/aligned.apk"

keytool -genkeypair -v \
  -keystore "$BUILD_DIR/zdos-release.keystore" \
  -storepass zdos_hyperion_2026 \
  -alias zdos_hyperion \
  -keypass zdos_hyperion_2026 \
  -keyalg RSA -keysize 2048 -validity 10000 \
  -dname "CN=ZDOS-HYPERION, OU=Nexus, O=x-zdos.it, C=IT"

"$BUILD_TOOLS_DIR/apksigner" sign \
  --ks "$BUILD_DIR/zdos-release.keystore" \
  --ks-key-alias zdos_hyperion \
  --ks-pass pass:zdos_hyperion_2026 \
  --key-pass pass:zdos_hyperion_2026 \
  --out "$BUILD_DIR/ZDOS-HYPERION-release.apk" \
  "$BUILD_DIR/aligned.apk"

"$BUILD_TOOLS_DIR/apksigner" verify --verbose "$BUILD_DIR/ZDOS-HYPERION-release.apk"
