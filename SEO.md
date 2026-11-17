# Yumuş sitesi: SEO ve GEO

Zirve (`zirve-app`, `zirve/docs/aso-geo`) ve İçgör (`suzgec-app/SEO.md`) çalışmalarının Yumuş'a uyarlanmış hali.
Kısa kural: sitede yalnızca uygulamanın gerçekten yaptığı ve kaynağı gösterilebilen bilgi yazılır. Hiçbir çalışma
sıralama ya da yapay zekâ yanıtlarında anılma garantisi vermez.

## Hedeflenen aramalar ve sayfalar

| Arama niyeti | TR | EN | DE / FR / IT / ES |
|---|---|---|---|
| slime oyunu, slime yapma oyunu, slaym oyunu, reklamsız/internetsiz slime oyunu | `/` | `/en/` | `/de/`, `/fr/`, `/it/`, `/es/` |
| slime nasıl yapılır, slaym nasıl yapılır, boraksız slime, nişastalı slime | `/slime-nasil-yapilir/` | `/en/how-to-make-slime/` | `slime-selber-machen`, `faire-du-slime`, `come-fare-lo-slime`, `como-hacer-slime` |
| slime çeşitleri, bulut/tereyağı/şeffaf/çıtır slime | `/slime-cesitleri/` | `/en/types-of-slime/` | `slime-arten`, `types-de-slime`, `tipi-di-slime`, `tipos-de-slime` |
| slime videoları, tatmin edici slime videosu, sabun kesme videosu | `/slime-videolari/` + 5 video sayfası | `/en/slime-videos/` + 5 | her dilde dizin + 5 |
| basın, kısa bilgi (yapay zekâ yanıtları ve liste hazırlayanlar) | `/basin/` | `/en/press/` | `presse`, `presse`, `stampa`, `prensa` |

Sayfa başına tek konu; aynı metni farklı anahtar kelimeyle çoğaltan kapı sayfası (doorway) yok. Destek ve gizlilik
yalnızca TR ve EN; diğer dillerde alt bilgi İngilizce sayfaya "(İngilizce)" notuyla bağlanır.

**Arama niyeti notları** (araştırma: `side-session-notes/.../yumus-seo-research.md`, 17 Kasım 2026):
- "slime yap / slime nasıl yapılır" büyük ölçüde gerçek tarif arıyor (yemek ve çocuk etkinliği siteleri). Kullanıcı
  kararı: uygulama rehberi + yalnızca boraksız tarifler (nişasta–su, psyllium–su), yetişkin gözetimi, güvenlik ve
  sorumluluk notu, kaynaklarla. Tutkallı/aktivatörlü (boraks, borik asit, lens solüsyonu) tarif verilmez; nedeni sayfada.
- "slime oyunu" kafa sorgusunu tarayıcı oyun portalları tutuyor; gerçekçi fırsat uzun kuyruk: "reklamsız slime oyunu",
  "internetsiz slime oyunu", "slime çeşitleri", "bulut slime nedir".
- Rakip slime uygulamalarının sitelerinde içerik yok; içerik üretenler fiziksel slime markaları.

## Teknik
- Her sayfa: canonical, açıklama (≤ 160), başlık (≤ 70), Open Graph (+ `og:locale`), Twitter kartı,
  `apple-itunes-app` (Safari'de Smart App Banner), grup tabanlı karşılıklı hreflang + `x-default` (TR).
- JSON-LD tek `@graph`: Organization (mm-apps), WebSite, WebPage, BreadcrumbList (görünür breadcrumb ile aynı);
  ana sayfa ve basında `MobileApplication` (puan/yorum yok, uydurulmaz); rehberlerde `Article`; video dizininde
  `CollectionPage` + `ItemList`; video sayfasında `VideoObject` (contentUrl, thumbnailUrl, uploadDate, duration);
  destekte `FAQPage` (Google FAQ zengin sonucunu 7 Mayıs 2026'da kaldırdı; işaretleme zararsız, AI yanıtlarına yardımcı).
- Videolar kendi sunucumuzda (`assets/video/*.mp4`, H.264, 960×960, sessiz, `preload` yok/meta). Her video kendi
  "izleme sayfasında" ana içerik; Google video dizini için gereken bu. Video site haritası gerekmiyor.
- `sitemap.xml`: sayfa başına `lastmod` (`src/i18n/*.json` → `updated`, yoksa grup ya da `site.json`).
- `robots.txt`: bütün tarayıcılara açık (arama ve yapay zekâ botları; Zirve/İçgör ile aynı karar).
- `llms.txt`: olgular + bütün sayfalar (deneysel; Google kullanmadığını söylüyor, zararı yok).
- IndexNow anahtarı derlemede `/<anahtar>.txt` olarak yazılır; `scripts/indexnow.sh` yayından **sonra** çalıştırılır.
- 404: `noindex`, canonical ve JSON-LD yok.
- Çerez, analitik, izleme pikseli, üçüncü taraf istek yok (CSP `default-src 'self'`).

## Derleme denetimleri (`python3 -I tools/build.py`)
- İç bağlantılar, çapalar, görsel/video kaynakları; `<img>` için alt + width + height; tek H1.
- Başlık ≤ 70, açıklama ≤ 160 karakter.
- JSON-LD ayrıştırılır; WebPage adı = `<title>`, açıklama = meta açıklama.
- Yasak ifadeler (`site.json` → `banned`, gizlilik sayfaları hariç): Pop It, Kinetic Sand, Bubble Wrap, Pluriball
  (mağaza metinleriyle aynı marka kararı), "en iyi/best/#1" türü üstünlük, sağlık iddiaları (kaygı, terapi, otizm…).
- `--lint <dil>`: tek dili yazmadan denetler (paralel çeviri için).

## Olgular
Sayılar uygulama kodundan (17 Kasım 2026, sürüm 1.2): 41 renk (27 ücretsiz; `Palette.swift`), 12 doku (5 ücretsiz;
`SlimeTexture.swift`), 19 katkı (5 ücretsiz; `AddIn.swift`), 36 + 36 sipariş (`SlimeOrder.swift`), iOS 26
(`project.yml`), 6 dil (`Localizable.xcstrings`). Uygulama değişince ana sayfa "Kısaca", basın, `llms.txt` ve
`site.json → facts` birlikte güncellenir. 1.2 içeriği (14 Plus renk, holo şeffaf ve ışıltılı doku, vitrin videosu,
günün sürprizi) kullanıcı kararıyla onaydan önce yazıldı; 1.2 reddedilirse bu satırlar geri alınmalı.

## Videolar
`tools/web-videos.swift` + `tools/videos.json`: uygulamanın iPad simülatörü kayıtlarından (relax/app
`store/output/creative`, depoda değil) kare kırpma, hız ve geçişlerle MP4 + JPEG poster üretir. Poster WebP'leri
`cwebp -q 78`, doku kareleri `assets/img/textures/` (480 px). Hızlandırılan/yavaşlatılan bölümler video sayfasında
yazılıdır. Yeni video: kaynağı `videos.json`'a, kimliği `site.json → videos`'a, metni her `src/i18n/*.json → videos`'a ekle.

## Senin yapacakların
1. **Yayın:** commit + push (onayınla). GitHub Pages → "Enforce HTTPS" açık mı kontrol et.
2. **Search Console:** `yumus.mm-apps.com` (ya da `mm-apps.com` alan adı mülkü) → `https://yumus.mm-apps.com/sitemap.xml`
   gönder; ana sayfa, `/slime-nasil-yapilir/`, `/slime-videolari/` için dizine ekleme iste. Video raporunu 1–2 hafta sonra kontrol et.
3. **Bing Webmaster:** Search Console'dan içe aktar (ChatGPT ve Copilot aramaları Bing dizinini kullanır); "AI Performance" raporu.
4. **Yayından sonra:** `./scripts/indexnow.sh <önceki-commit>..HEAD`.
5. **App Store açıklaması:** ilk cümle sitedeki "Kısaca" cümlesiyle aynı çizgide kalsın (yapay zekâ yanıtları en çok
   apps.apple.com'u kaynak gösteriyor).

## Ölçüm (ayda bir; Zirve `AI_VISIBILITY.md` şablonu)
Oturum kapalı, her soru yeni sohbette: ChatGPT, Perplexity, Google AI Modu, Gemini, Copilot. Sorular: "reklamsız slime
oyunu", "internetsiz slime oyunu", "çocuklar için slime uygulaması iPhone", "boraksız slime nasıl yapılır", "bulut slime
nedir", "Yumuş slime uygulaması nedir"; EN: "slime game without ads for iPhone", "how to make slime without borax".
Yumuş anılıyor mu, bilgi doğru mu, hangi kaynak gösteriliyor; yanlışsa kaynağı düzelt. Ek veri: Search Console sorguları,
Bing Webmaster, App Analytics web yönlendirmeleri.
