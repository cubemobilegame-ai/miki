import 'dart:async';
import 'dart:convert';
import 'dart:io' show Platform;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_mobile_ads/google_mobile_ads.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:webview_flutter/webview_flutter.dart';
import 'package:webview_flutter_android/webview_flutter_android.dart';
import 'package:webview_flutter_wkwebview/webview_flutter_wkwebview.dart';
import 'package:app_tracking_transparency/app_tracking_transparency.dart';

const kBackground = Color(0xFF000000);

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  // gra tylko w pionie, na telefonach i tabletach
  SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]);
  // full screen: hide the status and navigation bars (they reappear with a swipe)
  SystemChrome.setEnabledSystemUIMode(SystemUiMode.immersiveSticky);
  SystemChrome.setSystemUIOverlayStyle(const SystemUiOverlayStyle(
    statusBarColor: Colors.transparent,
    statusBarIconBrightness: Brightness.light,
    systemNavigationBarColor: kBackground,
    systemNavigationBarIconBrightness: Brightness.light,
  ));
  runApp(const MikiApp());
}

class MikiApp extends StatelessWidget {
  const MikiApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const MaterialApp(
      title: 'Mr. Micky and the Wild West',
      debugShowCheckedModeBanner: false,
      home: GameScreen(),
    );
  }
}

/// Reklamy: zgoda RODO (UMP), stały baner na dole, pełnoekranowa w spokojnych momentach
/// (decyduje gra, najwyżej raz na 4 minuty) i reklamy z nagrodą.
class Ads {
  String bannerId = '';
  String interstitialId = '';
  String rewardedId = '';
  bool ready = false;
  InterstitialAd? _interstitial;
  RewardedAd? _rewarded;

  Future<void> init() async {
    final all = jsonDecode(await rootBundle.loadString('config/reklamy.json'));
    final side = Platform.isIOS ? 'ios' : 'android';
    // bez numeru aplikacji AdMob (z tyldą ~) gra używa testowych reklam Google
    final cfg = (all[side]['admob_app_id'] as String).contains('~') ? all[side] : all['test_$side'];
    bannerId = cfg['baner'] as String;
    interstitialId = cfg['pelnoekranowa'] as String;
    rewardedId = cfg['nagroda'] as String;

    // Zgoda na reklamy (wymagana w UE). Formularz pokazuje się tylko, gdy jest potrzebny.
    final done = Completer<void>();
    ConsentInformation.instance.requestConsentInfoUpdate(
      ConsentRequestParameters(),
      () {
        ConsentForm.loadAndShowConsentFormIfRequired((FormError? error) {
          if (!done.isCompleted) done.complete();
        });
      },
      (FormError error) {
        if (!done.isCompleted) done.complete();
      },
    );
    await done.future;

    // iPhone: systemowe pytanie o śledzenie (ATT) po zgodzie RODO – reklamy działają także po odmowie
    if (Platform.isIOS) {
      try {
        await Future.delayed(const Duration(milliseconds: 400));
        if (await AppTrackingTransparency.trackingAuthorizationStatus == TrackingStatus.notDetermined) {
          await AppTrackingTransparency.requestTrackingAuthorization();
        }
      } catch (_) {}
    }

    if (await ConsentInformation.instance.canRequestAds()) {
      await MobileAds.instance.initialize();
      ready = true;
      loadInterstitial();
      loadRewarded();
    }
  }

  void loadInterstitial() {
    if (!ready) return;
    InterstitialAd.load(
      adUnitId: interstitialId,
      request: const AdRequest(),
      adLoadCallback: InterstitialAdLoadCallback(
        onAdLoaded: (ad) => _interstitial = ad,
        onAdFailedToLoad: (error) => _interstitial = null,
      ),
    );
  }

  void loadRewarded() {
    if (!ready) return;
    RewardedAd.load(
      adUnitId: rewardedId,
      request: const AdRequest(),
      rewardedAdLoadCallback: RewardedAdLoadCallback(
        onAdLoaded: (ad) => _rewarded = ad,
        onAdFailedToLoad: (error) => _rewarded = null,
      ),
    );
  }

  /// Reklama z nagrodą. [onDone] dostaje true, gdy gracz obejrzał ją do końca.
  void showRewarded(void Function(String wynik) onDone) {
    final ad = _rewarded;
    if (ad == null) {
      onDone("'brak'");
      loadRewarded();
      return;
    }
    _rewarded = null;
    var earned = false;
    ad.fullScreenContentCallback = FullScreenContentCallback(
      onAdDismissedFullScreenContent: (ad) {
        ad.dispose();
        onDone('$earned');
        loadRewarded();
      },
      onAdFailedToShowFullScreenContent: (ad, error) {
        ad.dispose();
        onDone("'brak'");
        loadRewarded();
      },
    );
    ad.show(onUserEarnedReward: (ad, reward) => earned = true);
  }

  /// Reklama pełnoekranowa. [onDone] wywołuje się zawsze – także gdy reklamy nie ma.
  void showInterstitial(VoidCallback onDone) {
    final ad = _interstitial;
    if (ad == null) {
      onDone();
      loadInterstitial();
      return;
    }
    _interstitial = null;
    ad.fullScreenContentCallback = FullScreenContentCallback(
      onAdDismissedFullScreenContent: (ad) {
        ad.dispose();
        onDone();
        loadInterstitial();
      },
      onAdFailedToShowFullScreenContent: (ad, error) {
        ad.dispose();
        onDone();
        loadInterstitial();
      },
    );
    ad.show();
  }
}

class GameScreen extends StatefulWidget {
  const GameScreen({super.key});

  @override
  State<GameScreen> createState() => _GameScreenState();
}

class _GameScreenState extends State<GameScreen> with WidgetsBindingObserver {
  final Ads _ads = Ads();
  late final WebViewController _web;
  BannerAd? _banner;
  bool _bannerLoaded = false;
  bool _pageReady = false;

  /// Gra wypełnia cały ekran (także pod wycięciem aparatu). Przekazujemy jej marginesy
  /// bezpieczeństwa i wysokość banera, żeby przyciski nie chowały się pod nimi.
  void _sendLayout() {
    if (!_pageReady || !mounted) return;
    final pad = MediaQuery.of(context).viewPadding;
    final banner = _banner;
    final bh = (banner != null && _bannerLoaded) ? banner.size.height.toDouble() : 0.0;
    _js('window.MikiApp && MikiApp.setInsets(${pad.top}, ${pad.bottom}); '
        'window.MikiApp && MikiApp.setBannerHeight($bh);');
  }

  @override
  void didChangeMetrics() {
    Future.delayed(const Duration(milliseconds: 300), _sendLayout);
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);

    // iPhone: intro (wideo) gra samo, w miejscu, bez pełnego ekranu odtwarzacza
    final PlatformWebViewControllerCreationParams params = WebViewPlatform.instance is WebKitWebViewPlatform
        ? WebKitWebViewControllerCreationParams(
            allowsInlineMediaPlayback: true,
            mediaTypesRequiringUserAction: const <PlaybackMediaTypes>{},
          )
        : const PlatformWebViewControllerCreationParams();
    _web = WebViewController.fromPlatformCreationParams(params)
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setBackgroundColor(Colors.black)
      ..addJavaScriptChannel('AdBridge', onMessageReceived: (m) => _onMessage(m.message))
      ..setNavigationDelegate(NavigationDelegate(
        onPageFinished: (_) {
          _pageReady = true;
          _restore().then((_) => _language());
          _sendLayout();
        },
        onNavigationRequest: (request) {
          final uri = Uri.parse(request.url);
          if (uri.scheme == 'file' || uri.scheme == 'about' || uri.scheme == 'data') {
            return NavigationDecision.navigate;
          }
          return NavigationDecision.prevent;
        },
      ));

    final platform = _web.platform;
    if (platform is AndroidWebViewController) {
      // intro CUBE MOBILE GAMES (wideo) musi ruszyć bez dotknięcia ekranu
      platform.setMediaPlaybackRequiresUserGesture(false);
      // powiększona czcionka w telefonie nie może rozsuwać przycisków
      platform.setTextZoom(100);
    }
    if (platform is WebKitWebViewController) {
      // bez „gumowego” przewijania i gestu cofania – gra ma stać nieruchomo jak natywna
      platform.setAllowsBackForwardNavigationGestures(false);
      platform.setInspectable(false);
    }
    _web.loadFlutterAsset('assets/web/index.html');

    _ads.init().then((_) {
      if (mounted && _ads.ready) _loadBanner();
    });
  }

  /// Oddaje grze zapisy z pamięci aplikacji (gra bierze tylko te, których sama nie ma).
  Future<void> _restore() async {
    final p = await SharedPreferences.getInstance();
    final m = <String, String>{};
    for (final k in p.getKeys()) {
      if (k.startsWith('gra_')) m[k.substring(4)] = p.getString(k) ?? 'null';
    }
    if (m.isNotEmpty) _js('window.MikiApp && MikiApp.restore(${jsonEncode(m)});');
  }

  /// Gra jest po polsku i po angielsku. Mówimy jej, jaki język ma telefon; wybór gracza w opcjach jest ważniejszy.
  void _language() {
    final code = WidgetsBinding.instance.platformDispatcher.locale.languageCode;
    _js("window.MikiApp && MikiApp.lang && MikiApp.lang('${code == 'pl' ? 'pl' : 'en'}');");
  }

  Future<void> _loadBanner() async {
    final width = MediaQuery.of(context).size.width.truncate();
    final AdSize size =
        await AdSize.getCurrentOrientationAnchoredAdaptiveBannerAdSize(width) ?? AdSize.banner;
    final banner = BannerAd(
      adUnitId: _ads.bannerId,
      size: size,
      request: const AdRequest(),
      listener: BannerAdListener(
        onAdLoaded: (_) {
          if (mounted) setState(() => _bannerLoaded = true);
          _sendLayout();
        },
        onAdFailedToLoad: (ad, error) => ad.dispose(),
      ),
    );
    _banner = banner;
    await banner.load();
  }

  void _js(String code) => _web.runJavaScript(code);

  void _onMessage(String raw) {
    final Map<String, dynamic> msg;
    try {
      msg = jsonDecode(raw) as Map<String, dynamic>;
    } catch (_) {
      return;
    }
    final id = msg['id'];
    switch (msg['type']) {
      case 'save':
        // zapisy gry trzymamy też w pamięci aplikacji, żeby przetrwały czyszczenie danych przeglądarki
        SharedPreferences.getInstance().then((p) => p.setString('gra_${msg['k']}', msg['v'] as String));
        break;
      case 'interstitial':
        _js('window.appPause && window.appPause()');
        _ads.showInterstitial(() {
          _js('window.appResume && window.appResume(); window.MikiApp && MikiApp.result($id, true);');
        });
        break;
      case 'rewarded':
        _js('window.appPause && window.appPause()');
        _ads.showRewarded((wynik) {
          _js('window.appResume && window.appResume(); window.MikiApp && MikiApp.result($id, $wynik);');
        });
        break;
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused) {
      _js('window.appPause && window.appPause()');
    } else if (state == AppLifecycleState.resumed) {
      _js('window.appResume && window.appResume()');
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _banner?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final banner = _banner;
    final pad = MediaQuery.of(context).viewPadding;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) => _js('window.MikiApp && MikiApp.back()'),
      child: Scaffold(
      backgroundColor: kBackground,
      resizeToAvoidBottomInset: false,
      body: Stack(
        children: [
          // gra na całym ekranie – bez czarnych pasów u góry i u dołu
          Positioned.fill(child: WebViewWidget(controller: _web)),
          if (banner != null && _bannerLoaded)
            Positioned(
              left: 0,
              right: 0,
              bottom: pad.bottom,
              child: SizedBox(
                  height: banner.size.height.toDouble(),
                  child: Center(
                    child: SizedBox(
                      width: banner.size.width.toDouble(),
                      height: banner.size.height.toDouble(),
                      child: AdWidget(ad: banner),
                    ),
                  ),
                ),
            ),
        ],
      ),
      ),
    );
  }
}
