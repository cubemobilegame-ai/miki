# Mr. Micky and the Wild West (Cube Mobile Games)

- Pakiet Android i iOS: `com.cubemobilegames.miki`
- Gra: `assets/web/index.html`, reklamy: `config/reklamy.json`, ikona: `assets/icon/`
- **Android:** po każdej zmianie GitHub sam buduje AAB i APK (zakładka Releases) i uruchamia grę na wirtualnym telefonie.
  Sekrety: `KEYSTORE_BASE64`, `KEYSTORE_PASSWORD`, `KEY_ALIAS`, `KEY_PASSWORD`
- **iOS:** akcja „iOS – App Store” wysyła build do TestFlight.
  Sekrety: `ASC_ISSUER_ID`, `ASC_KEY_ID`, `ASC_KEY_P8` (te same co w Squad)
